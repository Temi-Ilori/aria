"""ARIA must never trade real money. These tests fail loudly if that changes."""
from __future__ import annotations

import pytest
import yaml

from trader.broker import Broker
from trader.config import LiveTradingRefused, load_config

pytestmark = pytest.mark.risk


@pytest.mark.parametrize("value", [True, "true", 1, "yes"])
def test_config_with_live_enabled_refuses_to_load(tmp_path, value):
    cfg = yaml.safe_load(open("config.yaml"))
    cfg["live"] = value
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(cfg))
    with pytest.raises(LiveTradingRefused):
        load_config(str(path))


def test_shipped_config_is_paper():
    assert load_config()["live"] is False


def test_broker_always_uses_paper_endpoint(cfg):
    cfg["_keys"] = {"alpaca_key": "PKTEST", "alpaca_secret": "secret", "anthropic_key": ""}
    cfg["live"] = True  # even if something sneaks past load_config...
    b = Broker(cfg)
    assert b.live is False
    assert "paper" in b.trading._base_url  # ...the client still points at paper
