import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pandas as pd
import pytest

from cryptobot.telegram_bot import TelegramUI, _in_quiet
from tests.test_engine import run_engine


def test_quiet_hours():
    s = {"quiet_enabled": True, "quiet_start": "23:00", "quiet_end": "07:00"}
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Europe/Rome")
    at = lambda h, m=0: pd.Timestamp(2026, 12, 19, h, m, tz=tz).tz_convert("UTC")
    assert _in_quiet(at(23, 30), s, tz) and _in_quiet(at(3), s, tz) and _in_quiet(at(6, 59), s, tz)
    assert not _in_quiet(at(7), s, tz) and not _in_quiet(at(12), s, tz) and not _in_quiet(at(22, 59), s, tz)
    s2 = {"quiet_enabled": True, "quiet_start": "13:00", "quiet_end": "15:00"}
    assert _in_quiet(at(14), s2, tz) and not _in_quiet(at(16), s2, tz)
    assert not _in_quiet(at(3), {**s, "quiet_enabled": False}, tz)


@pytest.fixture
def ui(cfg, market_data):
    cfg.telegram_token = "123456:TEST_TOKEN_NOT_REAL"
    eng, _ = run_engine(cfg, market_data, n=60)
    u = TelegramUI(cfg, eng)
    u.owner_id = 42
    eng.store.set("owner_chat", 42)
    u.sent = []

    async def fake_deliver(chat, m):
        u.sent.append(m)
        eng.store.mark_sent([m["id"]])
        return True
    u._deliver = fake_deliver
    return u


def test_outbox_normal_mode_drops_details(ui, monkeypatch):
    ui.engine.update_setting("notify_mode", "normale")
    ui.engine.update_setting("quiet_enabled", False)
    asyncio.run(ui.job_outbox(None))
    assert ui.sent and all(m["category"] != "detail" for m in ui.sent)
    assert ui.engine.store.pending() == []


def test_outbox_detailed_collapses_old_analyses(ui):
    ui.engine.update_setting("notify_mode", "dettagliata")
    ui.engine.update_setting("quiet_enabled", False)
    asyncio.run(ui.job_outbox(None))
    details = [m for m in ui.sent if m["category"] == "detail"]
    assert len(details) == 1           # 60 analisi accumulate -> solo la più recente


def test_quiet_holds_non_alerts(ui, monkeypatch):
    import cryptobot.telegram_bot as tb
    monkeypatch.setattr(tb, "_in_quiet", lambda *a: True)
    ui.engine.store.queue("alert", "allarme di prova")
    asyncio.run(ui.job_outbox(None))
    assert ui.sent and all(m["category"] == "alert" for m in ui.sent)
    assert any(m["category"] != "alert" for m in ui.engine.store.pending())


def _update(uid=42, text=None, data=None):
    msg = SimpleNamespace(reply_text=AsyncMock(), reply_photo=AsyncMock(), reply_document=AsyncMock(), text=text)
    q = SimpleNamespace(answer=AsyncMock(), edit_message_text=AsyncMock(), data=data, message=msg) if data else None
    return SimpleNamespace(effective_user=SimpleNamespace(id=uid), effective_message=msg, message=msg,
                           effective_chat=SimpleNamespace(id=uid), callback_query=q)


def test_stranger_is_rejected(ui):
    up = _update(uid=999, text="📊 Situazione")
    asyncio.run(ui._guard(ui.on_text)(up, SimpleNamespace(args=[])))
    assert "privato" in up.effective_message.reply_text.call_args[0][0]


def test_all_buttons_and_commands_work(ui):
    ctx = SimpleNamespace(args=[])
    for text in ["📊 Situazione", "💼 Portafoglio", "📈 Grafico", "🧾 Operazioni", "🧠 Perché?", "🎓 Impara",
                 "⚙️ Impostazioni", "🛑 Emergenza", "ciao"]:
        up = _update(text=text)
        asyncio.run(ui._guard(ui.on_text)(up, ctx))
        assert up.effective_message.reply_text.called, text
    for fn in [ui.cmd_report, ui.cmd_ready, ui.cmd_info, ui.cmd_help, ui.cmd_export, ui.cmd_stop]:
        up = _update()
        asyncio.run(fn(up, ctx))
    for data in ["status", "why", "chart:7", "chart:all", "chart:alloc", "learn:momentum", "set:risk",
                 "set:risk=prudente", "set:notify", "set:eur", "set:quiet", "set:q=22:00-07:00", "set:q=off",
                 "set:report", "set:r=20:30", "emg:pause", "emg:resume", "stop:cancel"]:
        up = _update(data=data)
        asyncio.run(ui.on_button(up, ctx))
    s = ui.engine.settings()
    assert s["risk_level"] == "prudente" and s["report_time"] == "20:30" and s["quiet_enabled"] is False


def test_emergency_confirm(ui):
    up = _update(data="stop:confirm")
    asyncio.run(ui.on_button(up, SimpleNamespace(args=[])))
    assert ui.engine.state()["stopped"]
    assert ui.engine.broker.balances()[1] == {}


def test_pairing(cfg, market_data):
    cfg.telegram_token = "123456:TEST_TOKEN_NOT_REAL"
    eng, _ = run_engine(cfg, market_data, n=5)
    u = TelegramUI(cfg, eng)
    code = u.pairing_code
    bad = _update(uid=7); bad_ctx = SimpleNamespace(args=["000000"])
    asyncio.run(u.cmd_start(bad, bad_ctx))
    assert not u.owner_id
    good = _update(uid=7)
    asyncio.run(u.cmd_start(good, SimpleNamespace(args=[code])))
    assert u.owner_id == 7 and eng.store.get("owner_id") == 7
