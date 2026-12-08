"""Hard risk gate. Sits between signals and execution. Can veto any order.

Checks, in order:
  - kill switch (daily loss limit hit) -> block all new buys
  - max open positions
  - max position size as % of equity
  - shorting disabled -> never sell what you don't own
Returns (allowed: bool, reason: str).
"""
from __future__ import annotations

from .broker import market_today
from .store import get_state, set_state


class RiskManager:
    def __init__(self, cfg: dict):
        r = cfg["risk"]
        self.max_position_pct = r["max_position_pct"]
        self.max_open_positions = r["max_open_positions"]
        self.max_daily_loss_pct = r["max_daily_loss_pct"]
        self.order_notional_pct = r["order_notional_pct"]
        self.allow_shorting = r["allow_shorting"]

    # ---- daily loss / kill switch ----
    def _start_equity_today(self, equity: float) -> float:
        # Exchange date (America/New_York), not server time: containers run
        # in UTC, where 'today' rolls over at 7-8 PM Eastern.
        today = market_today().isoformat()
        rec = get_state("equity_anchor")
        if not rec or rec.get("date") != today:
            set_state("equity_anchor", {"date": today, "equity": equity})
            return equity
        return rec["equity"]

    def kill_switch_tripped(self, account: dict) -> bool:
        start = self._start_equity_today(account["equity"])
        if start <= 0:
            return False
        dd = (account["equity"] - start) / start
        return dd <= -self.max_daily_loss_pct

    # ---- order checks ----
    def check_buy(self, symbol, account, positions) -> tuple[bool, str]:
        if self.kill_switch_tripped(account):
            return False, "kill switch: daily loss limit reached"
        if symbol not in positions and len(positions) >= self.max_open_positions:
            return False, f"max open positions ({self.max_open_positions}) reached"
        held = positions.get(symbol, {}).get("market_value", 0.0)
        order_value = account["equity"] * self.order_notional_pct
        if (held + order_value) > account["equity"] * self.max_position_pct:
            return False, f"would exceed max position size ({self.max_position_pct:.0%})"
        if account["cash"] < order_value:
            return False, "insufficient cash"
        return True, "ok"

    def check_sell(self, symbol, positions) -> tuple[bool, str]:
        if symbol not in positions or positions[symbol]["qty"] <= 0:
            if not self.allow_shorting:
                return False, "no long position to sell (shorting disabled)"
        return True, "ok"

    def buy_notional(self, account) -> float:
        return round(account["equity"] * self.order_notional_pct, 2)