"""Punto di avvio del bot.

  python -m cryptobot run        avvia bot Telegram + motore (uso normale, sul server)
  python -m cryptobot console    avvia solo il motore e stampa i messaggi a schermo (prova senza Telegram)
  python -m cryptobot check      controlla configurazione, connessione all'exchange e a Telegram
  python -m cryptobot status     mostra la situazione attuale
  python -m cryptobot pair       mostra il codice per collegare il bot al tuo Telegram
  python -m cryptobot live       controlla la prova e abilita i soldi veri (chiede conferma)
  python -m cryptobot reset      azzera la simulazione (chiede conferma)
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
import time
from logging.handlers import RotatingFileHandler

import pandas as pd

from . import config as config_mod


def setup_logging(cfg, verbose=False):
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    fh = RotatingFileHandler(cfg.log_path, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    root.handlers = [fh, sh]
    for noisy in ("httpx", "httpcore", "apscheduler", "urllib3", "ccxt"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def build(cfg):
    from .broker import LiveBroker, PaperBroker
    from .engine import Engine
    from .market import ExchangeMarket
    from .store import Store

    store = Store(cfg.db_path)
    market = ExchangeMarket(cfg).connect()
    if cfg.mode == "live":
        if cfg.mode_name == "live" and not store.get("live_confirmed"):
            logging.getLogger("cryptobot").error(
                "SOLDI VERI non abilitati: il bot non parte. Abilitali con  .venv/bin/python -m cryptobot live  "
                "oppure torna in simulazione con BOT_MODE=paper nel file .env")
            time.sleep(300)   # evita riavvii a raffica
            sys.exit(2)
        broker = LiveBroker(cfg, store, market)      # prima il collegamento: se fallisce non si azzera nulla
        store.begin_mode(cfg.mode_name)
    else:
        store.begin_mode("paper")
        broker = PaperBroker(store, cfg.fee, cfg.slippage, cfg.initial_capital, market=market)
    return Engine(cfg, store, market, broker)


def cmd_live(cfg, args):
    """Protezione: niente soldi veri finché il bot non ha superato la prova. Da lanciare a mano una volta."""
    from types import SimpleNamespace
    from . import explain
    from .engine import Engine
    from .store import Store
    store = Store(cfg.db_path)
    if not store.get("ready_passed"):
        rd = Engine(cfg, store, None, SimpleNamespace(mode=store.get("mode") or "paper")).readiness()
        print(_strip_html(explain.readiness_card(rd)))
        if not rd["ready"]:
            sys.exit("\n⛔ La prova non è ancora superata: niente soldi veri. Il bot continua in simulazione.")
    print("\n⚠️  Stai per abilitare i SOLDI VERI: puoi perdere tutto quello che depositi.")
    print("Per confermare scrivi esattamente: HO CAPITO I RISCHI")
    if input("> ").strip().upper() != "HO CAPITO I RISCHI":
        sys.exit("Annullato: non è cambiato niente.")
    store.set("live_confirmed", True)
    print("✅ Abilitato. Ora imposta BOT_MODE=live nel file .env e riavvia: sudo systemctl restart cryptobot")


def cmd_run(cfg, args):
    if not cfg.telegram_token:
        sys.exit("Manca TELEGRAM_TOKEN nel file .env (vedi GUIDA.md, passo 'Crea il bot Telegram').")
    from telegram.error import InvalidToken
    from .telegram_bot import TelegramUI
    engine = build(cfg)
    try:
        TelegramUI(cfg, engine).run()
    except InvalidToken:
        logging.getLogger("cryptobot").error(
            "Telegram ha RIFIUTATO il token. Controlla TELEGRAM_TOKEN nel file .env "
            "(copialo di nuovo da @BotFather) e riavvia con: sudo systemctl restart cryptobot")
        time.sleep(300)   # evita riavvii a raffica
        sys.exit(2)


def _strip_html(t: str) -> str:
    return re.sub(r"<[^>]+>", "", t).replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")


def cmd_console(cfg, args):
    engine = build(cfg)
    print("Motore avviato in modalità console (Ctrl+C per uscire).")
    try:
        while True:
            engine.tick()
            for m in engine.store.pending():
                print(f"\n----- [{m['category']}] -----\n{_strip_html(m['text'])}")
                engine.store.mark_sent([m["id"]])
            if args.once:
                break
            time.sleep(30)
    except KeyboardInterrupt:
        print("\nFermato.")


def cmd_check(cfg, args):
    ok = True
    print("Configurazione:", {k: v for k, v in cfg.public().items() if k not in ("pool",)})
    try:
        from .market import ExchangeMarket
        m = ExchangeMarket(cfg).connect()
        q = m.quotes(["BTC"])
        print(f"✅ Exchange {cfg.exchange}: {len(m.symbols)} cripto, BTC = {q['BTC'].last}")
    except Exception as e:
        ok = False
        print(f"❌ Exchange non raggiungibile: {e}")
    if cfg.telegram_token:
        import asyncio
        from telegram import Bot
        try:
            me = asyncio.run(Bot(cfg.telegram_token).get_me())
            print(f"✅ Telegram: bot @{me.username}")
        except Exception as e:
            ok = False
            print(f"❌ Telegram: token non valido o rete assente ({e})")
    else:
        print("⚠️  TELEGRAM_TOKEN non impostato")
    sys.exit(0 if ok else 1)


def cmd_status(cfg, args):
    from . import explain
    engine = build(cfg)
    print(_strip_html(explain.status_card(engine, pd.Timestamp.now(tz="UTC"))))
    print()
    print(_strip_html(explain.portfolio_card(engine)))


def cmd_pair(cfg, args):
    import secrets
    from .store import Store
    store = Store(cfg.db_path)
    owner = cfg.telegram_owner_id or store.get("owner_id")
    if owner:
        print(f"✅ Il bot è già collegato al tuo Telegram (utente {owner}).")
        return
    code = store.get("pairing_code")
    if not code:
        code = f"{secrets.randbelow(900000) + 100000}"
        store.set("pairing_code", code)
    print("\n" + "=" * 56)
    print("  Apri il TUO bot su Telegram e invia questo messaggio:")
    print(f"\n        /start {code}\n")
    print("=" * 56 + "\n")


def cmd_reset(cfg, args):
    import os
    if input("Azzerare la simulazione e cancellare lo storico? Scrivi SI: ").strip().upper() != "SI":
        return print("Annullato.")
    for suffix in ("", "-wal", "-shm"):
        try:
            os.remove(cfg.db_path + suffix)
        except FileNotFoundError:
            pass
    print("Fatto. Al prossimo avvio la simulazione riparte da zero.")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cryptobot")
    ap.add_argument("command", choices=["run", "console", "check", "status", "pair", "live", "reset"])
    ap.add_argument("--config", default=None)
    ap.add_argument("--env", default=None)
    ap.add_argument("--once", action="store_true", help="(console) un solo ciclo")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    cfg = config_mod.load(a.config, a.env)
    setup_logging(cfg, a.verbose)
    {"run": cmd_run, "console": cmd_console, "check": cmd_check, "status": cmd_status,
     "pair": cmd_pair, "live": cmd_live, "reset": cmd_reset}[a.command](cfg, a)


if __name__ == "__main__":
    main()
