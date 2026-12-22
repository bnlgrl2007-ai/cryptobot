"""Memoria del bot (database SQLite): stato del portafoglio, operazioni, andamento, messaggi.

Tutto è salvato su disco a ogni passaggio: se il server si riavvia, il bot riparte esattamente
da dove era rimasto.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT NOT NULL, symbol TEXT NOT NULL, side TEXT NOT NULL,
    qty REAL NOT NULL, price REAL NOT NULL, value REAL NOT NULL, fee REAL NOT NULL,
    reason TEXT, mode TEXT NOT NULL DEFAULT 'paper', order_id TEXT);
CREATE TABLE IF NOT EXISTS equity (
    time TEXT PRIMARY KEY, equity REAL NOT NULL, cash REAL NOT NULL, invested REAL NOT NULL,
    btc REAL, eurusd REAL);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT NOT NULL, level TEXT NOT NULL,
    kind TEXT NOT NULL, message TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, category TEXT NOT NULL,
    text TEXT NOT NULL, photo TEXT, sent INTEGER NOT NULL DEFAULT 0, sent_at TEXT);
CREATE TABLE IF NOT EXISTS decisions (time TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_outbox_sent ON outbox(sent);
CREATE INDEX IF NOT EXISTS idx_trades_time ON trades(time);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)

    # ---------------------------------------------------------------- chiave/valore
    def get(self, key: str, default=None):
        with self._lock:
            row = self.db.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def set(self, key: str, value) -> None:
        with self._lock:
            self.db.execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                            (key, json.dumps(value, default=str)))

    # ---------------------------------------------------------------- operazioni
    def add_trade(self, time, symbol, side, qty, price, value, fee, reason="", mode="paper", order_id=None):
        with self._lock:
            self.db.execute("INSERT INTO trades(time,symbol,side,qty,price,value,fee,reason,mode,order_id) "
                            "VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (str(time), symbol, side, qty, price, value, fee, reason, mode, order_id))

    # Con `mode` si contano solo le operazioni di quella modalità: quelle simulate non devono mai
    # mescolarsi con quelle vere (statistiche e file per le tasse).
    def trades(self, limit: int = 50, since: str | None = None, mode: str | None = None) -> list[dict]:
        q, args = "SELECT * FROM trades WHERE 1=1", []
        if since:
            q += " AND time >= ?"; args.append(since)
        if mode:
            q += " AND mode = ?"; args.append(mode)
        with self._lock:
            return [dict(r) for r in self.db.execute(q + " ORDER BY id DESC LIMIT ?", args + [limit])]

    def trade_count(self, mode: str | None = None) -> int:
        with self._lock:
            return self.db.execute("SELECT COUNT(*) FROM trades WHERE ? IS NULL OR mode = ?",
                                   (mode, mode)).fetchone()[0]

    def fees_total(self, mode: str | None = None) -> float:
        with self._lock:
            return self.db.execute("SELECT COALESCE(SUM(fee),0) FROM trades WHERE ? IS NULL OR mode = ?",
                                   (mode, mode)).fetchone()[0]

    # ---------------------------------------------------------------- andamento
    def add_equity(self, time, equity, cash, invested, btc=None, eurusd=None):
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO equity(time,equity,cash,invested,btc,eurusd) VALUES(?,?,?,?,?,?)",
                            (str(time), equity, cash, invested, btc, eurusd))

    def equity_rows(self, since: str | None = None) -> list[dict]:
        q, args = "SELECT * FROM equity", ()
        if since:
            q, args = q + " WHERE time >= ?", (since,)
        with self._lock:
            return [dict(r) for r in self.db.execute(q + " ORDER BY time", args)]

    # ---------------------------------------------------------------- eventi
    def event(self, level: str, kind: str, message: str):
        with self._lock:
            self.db.execute("INSERT INTO events(time,level,kind,message) VALUES(?,?,?,?)",
                            (now_iso(), level, kind, message))

    def events(self, limit=20, level: str | None = None, since: str | None = None) -> list[dict]:
        q, args = "SELECT * FROM events WHERE 1=1", []
        if level:
            q += " AND level=?"; args.append(level)
        if since:
            q += " AND time>=?"; args.append(since)
        q += " ORDER BY id DESC LIMIT ?"; args.append(limit)
        with self._lock:
            return [dict(r) for r in self.db.execute(q, args)]

    # ---------------------------------------------------------------- messaggi in uscita
    def queue(self, category: str, text: str, photo: str | None = None):
        with self._lock:
            self.db.execute("INSERT INTO outbox(created,category,text,photo) VALUES(?,?,?,?)",
                            (now_iso(), category, text, photo))

    def pending(self) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self.db.execute("SELECT * FROM outbox WHERE sent=0 ORDER BY id")]

    def mark_sent(self, ids: list[int], status: int = 1):
        with self._lock:
            self.db.executemany("UPDATE outbox SET sent=?, sent_at=? WHERE id=?",
                                [(status, now_iso(), i) for i in ids])

    # ---------------------------------------------------------------- decisioni
    def save_decision(self, time, data: dict):
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO decisions(time,data) VALUES(?,?)",
                            (str(time), json.dumps(data, default=str)))

    def last_decision(self) -> dict | None:
        with self._lock:
            row = self.db.execute("SELECT data FROM decisions ORDER BY time DESC LIMIT 1").fetchone()
        return json.loads(row["data"]) if row else None

    def backup(self, path: str):
        """Copia completa e coerente del database, anche mentre il bot lavora."""
        with self._lock:
            dst = sqlite3.connect(path)
            self.db.backup(dst)
            dst.close()

    def begin_mode(self, mode: str):
        """Cambio di modalità (simulazione, demo, soldi veri): si riparte da zero.

        Il massimo raggiunto con i soldi finti non deve valere per quelli veri: farebbe scattare
        subito il freno di emergenza. Il periodo precedente resta in una copia d'archivio.
        """
        prev = self.get("mode")
        if prev and prev != mode:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            self.backup(str(Path(self.path).parent / f"archivio-{prev}-{stamp}.db"))
            with self._lock:
                self.db.execute("DELETE FROM equity")
                self.db.execute("DELETE FROM decisions")
                self.db.execute("DELETE FROM kv WHERE key IN ('state', 'portfolio')")
            if mode == "paper":
                self.set("live_confirmed", False)
            self.event("info", "mode", f"cambio modalità: {prev} -> {mode}")
        self.set("mode", mode)

    def prune(self, keep_days: int = 400):
        """Tiene il database leggero: oltre i 60 giorni resta un valore del portafoglio all'ora."""
        with self._lock:
            self.db.execute("DELETE FROM equity WHERE time < datetime('now', '-60 days') "
                            "AND CAST(substr(time, 15, 2) AS INTEGER) >= 5")
            self.db.execute("DELETE FROM outbox WHERE sent!=0 AND created < datetime('now', '-30 days')")
            self.db.execute("DELETE FROM decisions WHERE time < datetime('now', ?)", (f"-{keep_days} days",))
