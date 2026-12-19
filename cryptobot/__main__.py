"""Punto di avvio del bot.

  python -m cryptobot run        avvia bot Telegram + motore (uso normale, sul server)
  python -m cryptobot console    avvia solo il motore e stampa i messaggi a schermo (prova senza Telegram)
  python -m cryptobot check      controlla configurazione, connessione all'exchange e a Telegram
  python -m cryptobot status     mostra la situazione attuale
  python -m cryptobot pair       mostra il codice per collegare il bot al tuo Telegram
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
        _live_guard(cfg, store)
        broker = LiveBroker(cfg, store, market)
    else:
        broker = PaperBroker(store, cfg.fee, cfg.slippage, cfg.initial_capital, market=market)
    store.set("mode", cfg.mode)
    return Engine(cfg, store, market, broker)


def _live_guard(cfg, store):
    """Protezione: niente soldi veri se il bot non ha superato la prova, salvo conferma esplicita."""
    if store.get("live_confirmed"):
        return
    print("\n⚠️  MODALITÀ SOLDI VERI richiesta.")
    print("Per confermare scrivi esattamente: HO CAPITO I RISCHI")
    if input("> ").strip().upper() != "HO CAPITO I RISCHI":
        sys.exit("Annullato: il bot resta in simulazione. Imposta BOT_MODE=paper nel file .env.")
    store.set("live_confirmed", True)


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
    ap.add_argument("command", choices=["run", "console", "check", "status", "pair", "reset"])
    ap.add_argument("--config", default=None)
    ap.add_argument("--env", default=None)
    ap.add_argument("--once", action="store_true", help="(console) un solo ciclo")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    cfg = config_mod.load(a.config, a.env)
    setup_logging(cfg, a.verbose)
    {"run": cmd_run, "console": cmd_console, "check": cmd_check, "status": cmd_status,
     "pair": cmd_pair, "reset": cmd_reset}[a.command](cfg, a)


if __name__ == "__main__":
    main()
