"""The engine. One decision per symbol per trading day:

  1. pull completed daily bars -> compute indicators -> technical signal
  2. if BUY, ask LLM overlay for sentiment; veto if too bearish
  3. run the signal through the risk manager
  4. execute (paper or live) and log everything

Timing mirrors the backtest: the strategy runs on daily bars, so it decides on
yesterday's close and acts once, at the start of the session (the backtest
fills at the next bar's open). The loop still wakes every poll_seconds to keep
the dashboard's account/positions fresh, but it only evaluates symbols while
the market is open and only once per symbol per day.

Position handling also mirrors the backtest: one entry per symbol (no adding
to an existing or pending position), and SELL only closes an existing one.

Run modes:
  - tick(): one pass over all symbols (used by the loop and the dashboard)
  - run_forever(): loop with poll_seconds sleep, in a background thread
"""
from __future__ import annotations

import threading

from .broker import Broker, DuplicateOrder, client_order_id, market_today
from .config import load_config
from .news import News
from .risk import RiskManager
from .store import get_state, init_db, log_event, set_state
from .strategies.llm_overlay import LLMOverlay
from .strategies.technical import compute_indicators, technical_signal, technical_signal_v2


class Engine:
    def __init__(self, cfg: dict | None = None):
        self.cfg = cfg or load_config()
        init_db()
        self.broker = Broker(self.cfg)
        self.risk = RiskManager(self.cfg)
        self.news = News(self.cfg)
        self.llm = LLMOverlay(self.cfg)
        self.symbols = self.cfg["symbols"]
        self.sp = self.cfg["strategy"]
        self.signal_func = self._signal_function(self.sp.get("version", "v1"))
        self._stop = threading.Event()
        self._thread = None
        self._tick_lock = threading.Lock()
        set_state("mode", "paper")  # ARIA is paper-only (see config.py)
        set_state("strategy_version", self.sp.get("version", "v1"))

    def _signal_function(self, version: str):
        if version == "v2":
            return technical_signal_v2
        if version != "v1":
            log_event("error", None, f"unknown strategy version {version}; using v1")
        return technical_signal

    def _evaluate(self, symbol, account, positions, pending):
        df = self.broker.daily_bars(symbol, self.sp["bars_lookback"])
        if df.empty or len(df) < self.sp["slow_ma"] + 2:
            log_event("info", symbol, "not enough bars")
            return
        ind = compute_indicators(df, self.sp)
        sig = self.signal_func(ind, self.sp)
        held = symbol in positions and positions[symbol]["qty"] > 0

        # Decide what to actually do with the signal.
        if symbol in pending:
            action = "WAIT (order pending)"
        elif sig == "BUY" and held:
            action = "HOLD (already in position)"
        elif sig == "SELL" and not held:
            action = "HOLD (nothing to sell)"
        else:
            action = sig

        sentiment = None
        if action == "BUY" and self.llm.enabled:
            heads = self.news.headlines(symbol)
            if not heads:
                log_event("info", symbol, "no headlines; LLM overlay skipped (neutral)")
            sentiment = self.llm.sentiment(symbol, heads)

        log_event("signal", symbol,
                  {"signal": sig, "action": action, "price": ind["price"],
                   "rsi": round(ind["rsi"], 1),
                   "fast_ma": round(ind["fast_ma"], 2), "slow_ma": round(ind["slow_ma"], 2),
                   "strategy": self.sp.get("version", "v1"), "sentiment": sentiment})

        if action == "BUY":
            floor = self.cfg["llm"]["min_sentiment_to_buy"]
            if sentiment is not None and sentiment < floor:
                log_event("veto", symbol,
                          {"reason": "LLM sentiment too bearish",
                           "sentiment": sentiment, "rsi": ind["rsi"]})
                return
            ok, reason = self.risk.check_buy(symbol, account, positions)
            if not ok:
                log_event("veto", symbol, {"reason": reason})
                return
            notional = self.risk.buy_notional(account)
            cid = client_order_id(symbol, "BUY")
            try:
                self.broker.market_buy(symbol, notional, client_order_id=cid)
            except DuplicateOrder:
                # A previous (crashed) run already sent today's order.
                pending.add(symbol)
                log_event("info", symbol, f"order {cid} already submitted; not resent")
                return
            pending.add(symbol)
            log_event("order", symbol,
                      {"side": "BUY", "notional": notional, "client_order_id": cid})

        elif action == "SELL":
            ok, reason = self.risk.check_sell(symbol, positions)
            if not ok:
                log_event("veto", symbol, {"reason": reason})
                return
            qty = positions[symbol]["qty"]
            cid = client_order_id(symbol, "SELL")
            try:
                self.broker.market_sell_all(symbol, qty=qty, client_order_id=cid)
            except DuplicateOrder:
                pending.add(symbol)
                log_event("info", symbol, f"order {cid} already submitted; not resent")
                return
            pending.add(symbol)
            log_event("order", symbol,
                      {"side": "SELL", "qty": qty, "client_order_id": cid})

    def tick(self, force: bool = False):
        """One pass. `force=True` (the dashboard's "Run tick" button)
        re-evaluates symbols already decided today; it still won't trade
        while the market is closed."""
        # The background loop and the dashboard button can both call tick();
        # never let two passes place orders at the same time.
        with self._tick_lock:
            self._tick(force)

    def _tick(self, force: bool):
        try:
            account = self.broker.account()
            positions = self.broker.positions()
            set_state("last_account", account)
            set_state("last_positions", positions)

            is_open = self.broker.market_open()
            set_state("market_open", is_open)
            if not is_open:
                # Orders sent now would sit unfilled until the next open.
                set_state("last_tick_ok", True)
                return

            today = market_today().isoformat()
            kill = self.risk.kill_switch_tripped(account)
            if kill and get_state("kill_logged") != today:
                log_event("info", None, "kill switch active; no new buys until EOD")
                set_state("kill_logged", today)

            pending = self.broker.open_order_symbols()
            for sym in self.symbols:
                done_key = f"evaluated:{sym}"
                if not force and get_state(done_key) == today:
                    continue
                if kill and sym not in positions:
                    # Kill switch: nothing to manage for symbols we don't hold
                    continue
                try:
                    self._evaluate(sym, account, positions, pending)
                    set_state(done_key, today)
                except Exception as e:
                    # Not marked done, so it is retried on the next tick.
                    log_event("error", sym, str(e))
            set_state("last_tick_ok", True)
        except Exception as e:
            log_event("error", None, f"tick failed: {e}")
            set_state("last_tick_ok", False)

    def run_forever(self):
        log_event("info", None, f"engine started ({get_state('mode')})")
        while not self._stop.is_set():
            self.tick()
            self._stop.wait(self.cfg["poll_seconds"])

    def start_background(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self.run_forever, daemon=True)
        self._thread.start()

    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def stop(self):
        self._stop.set()
        log_event("info", None, "engine stopped")


if __name__ == "__main__":
    Engine().run_forever()
