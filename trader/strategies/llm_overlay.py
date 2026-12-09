"""Optional LLM overlay. Returns a sentiment score in [-1, 1] per symbol.

IMPORTANT: this NEVER generates a trade. The engine only uses it to veto or
dampen BUY signals that the technical layer already produced. If the Anthropic
key is missing or the call fails, sentiment is treated as neutral (0.0).
"""
from __future__ import annotations

import json

try:
    from anthropic import Anthropic
except ImportError:
    Anthropic = None


class LLMOverlay:
    def __init__(self, cfg: dict):
        self.enabled = bool(cfg.get("llm", {}).get("enabled", False))
        self.model = cfg.get("llm", {}).get("model", "claude-sonnet-4-6")
        key = cfg["_keys"].get("anthropic_key", "")
        if not key or Anthropic is None:
            self.enabled = False
            self.client = None
        else:
            self.client = Anthropic(api_key=key)

    def sentiment(self, symbol: str, headlines: list[str]) -> float:
        """Return sentiment in [-1, 1]. Neutral on any failure."""
        if not self.enabled or not headlines:
            return 0.0
        prompt = (
            f"You are scoring short-term market sentiment for {symbol} from "
            f"recent headlines. Respond with ONLY a JSON object "
            f'{{"score": <float -1 to 1>}} where -1 is very bearish, 0 neutral, '
            f"1 very bullish. No other text.\n\nHeadlines:\n"
            + "\n".join(f"- {h}" for h in headlines[:20])
        )
        try:
            resp = self.client.messages.create(
                model=self.model,
                max_tokens=100,
                timeout=10.0,
                messages=[{"role": "user", "content": prompt}],
            )
            text = "".join(
                b.text for b in resp.content if getattr(b, "type", "") == "text"
            )
            text = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
            score = float(json.loads(text)["score"])
            return max(-1.0, min(1.0, score))
        except Exception:
            return 0.0