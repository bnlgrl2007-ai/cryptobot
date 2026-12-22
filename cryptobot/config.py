"""Configurazione del bot.

Valori di base qui sotto; si possono cambiare nel file `config.yaml` (opzionale) e i segreti
(token Telegram, chiavi dell'exchange) vanno SOLO nel file `.env`, che non va mai condiviso.
Le impostazioni che cambi da Telegram (rischio, notifiche, silenzio...) sono salvate nel database
e hanno la precedenza.
"""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DEFAULT_POOL = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "AVAX", "LINK", "LTC", "DOT",
                "ATOM", "UNI", "FIL", "ETC", "TRX", "NEAR", "SUI", "PEPE", "SHIB", "APT", "ARB",
                "OP", "POL", "BCH", "XLM", "HBAR", "AAVE", "ICP"]


@dataclass
class Config:
    # --- mercato
    exchange: str = "okx"
    exchange_hostname: str = ""         # per i conti OKX europei: "eea.okx.com"
    quote: str = "USDT"                 # valuta di conto (in live per l'UE: USDC o EUR)
    pool: list = field(default_factory=lambda: list(DEFAULT_POOL))
    history_days: int = 200             # storico scaricato per i calcoli

    # --- simulazione / esecuzione
    mode: str = "paper"                 # "paper" (soldi finti) oppure "live" (soldi veri)
    initial_capital: float = 100.0      # capitale iniziale della simulazione, in `quote`
    fee: float = 0.001                  # commissione per operazione (OKX livello base: 0,10%)
    slippage: float = 0.0005            # scostamento prudenziale oltre allo spread
    rebalance_band: float = 0.02        # ignora aggiustamenti sotto il 2% del capitale (come nei test)
    min_order: float = 2.0              # ordine minimo in `quote`

    # --- strategia e rischio
    risk_level: str = "equilibrato"     # prudente | equilibrato | aggressivo

    # --- notifiche (Telegram)
    timezone: str = "Europe/Rome"
    notify_mode: str = "dettagliata"    # normale | dettagliata
    quiet_enabled: bool = True
    quiet_start: str = "23:00"
    quiet_end: str = "07:00"
    report_time: str = "21:30"
    show_eur: bool = True

    # --- percorsi
    data_dir: str = str(ROOT / "data")
    db_path: str = str(ROOT / "data" / "bot.db")
    log_path: str = str(ROOT / "data" / "bot.log")

    # --- segreti (dal file .env / variabili d'ambiente)
    telegram_token: str = ""
    telegram_owner_id: int = 0
    exchange_api_key: str = ""
    exchange_api_secret: str = ""
    exchange_api_password: str = ""
    exchange_demo: bool = False          # usa il conto demo ufficiale di OKX (soldi finti, ordini veri)

    @property
    def tz(self):
        from zoneinfo import ZoneInfo
        return ZoneInfo(self.timezone)

    @property
    def mode_name(self) -> str:
        """paper (soldi finti) | demo (conto demo di OKX) | live (soldi veri)"""
        return "demo" if self.mode == "live" and self.exchange_demo else self.mode

    def public(self) -> dict:
        d = asdict(self)
        for k in ("telegram_token", "exchange_api_key", "exchange_api_secret", "exchange_api_password"):
            d[k] = "***" if d[k] else ""
        return d


# impostazioni modificabili da Telegram (salvate nel database)
USER_SETTINGS = ("risk_level", "notify_mode", "quiet_enabled", "quiet_start", "quiet_end",
                 "report_time", "show_eur")


def _read_env_file(path: Path) -> dict:
    out = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def _coerce(value, current):
    if isinstance(current, bool):
        return str(value).lower() in ("1", "true", "yes", "si", "sì", "on")
    if isinstance(current, int) and not isinstance(current, bool):
        return int(value)
    if isinstance(current, float):
        return float(value)
    if isinstance(current, list):
        return [x.strip() for x in value.split(",")] if isinstance(value, str) else list(value)
    return value


def load(config_file: str | None = None, env_file: str | None = None) -> Config:
    cfg = Config()
    path = Path(config_file) if config_file else ROOT / "config.yaml"
    if path.exists():
        import yaml
        data = yaml.safe_load(path.read_text()) or {}
        for k, v in data.items():
            if hasattr(cfg, k):
                setattr(cfg, k, _coerce(v, getattr(cfg, k)))
    env = {**_read_env_file(Path(env_file) if env_file else ROOT / ".env"), **os.environ}
    mapping = {
        "TELEGRAM_TOKEN": "telegram_token", "TELEGRAM_OWNER_ID": "telegram_owner_id",
        "EXCHANGE_API_KEY": "exchange_api_key", "EXCHANGE_API_SECRET": "exchange_api_secret",
        "EXCHANGE_API_PASSWORD": "exchange_api_password", "EXCHANGE_DEMO": "exchange_demo",
        "BOT_MODE": "mode", "EXCHANGE_HOSTNAME": "exchange_hostname",
    }
    for env_key, attr in mapping.items():
        if env.get(env_key):
            setattr(cfg, attr, _coerce(env[env_key], getattr(cfg, attr)))
    names = {f.name for f in fields(cfg)}
    assert names  # sanity
    Path(cfg.data_dir).mkdir(parents=True, exist_ok=True)
    return cfg
