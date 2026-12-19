"""Grafici inviati su Telegram (immagini PNG)."""
from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

BG = "#ffffff"
INK = "#1f2933"
MUTED = "#7b8794"
GRID = "#e4e7eb"
BOT = "#2f6fed"
BTC = "#f59f00"
NEG = "#e03131"
PALETTE = ["#2f6fed", "#f59f00", "#12b886", "#ae3ec9", "#e8590c", "#1098ad", "#5c940d", "#d6336c", "#495057"]


def _style(ax):
    ax.set_facecolor(BG)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def equity_chart(engine, days: int | None = None, tz=None) -> bytes:
    s = engine.stats()
    eq = s.get("series")
    if eq is None or len(eq) < 2:
        return _placeholder("Il grafico apparirà dopo le prime ore di attività")
    btc = s.get("btc")
    if days:
        cut = eq.index[-1] - pd.Timedelta(days=days)
        eq, btc = eq[eq.index >= cut], btc[btc.index >= cut] if btc is not None else None
    tz = tz or engine.cfg.tz
    eq = eq.tz_convert(tz)
    base = eq.iloc[0]
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(8, 5.2), dpi=150, sharex=True,
                                  gridspec_kw={"height_ratios": [3, 1], "hspace": 0.08})
    fig.patch.set_facecolor(BG)
    for a in (ax, ax2):
        _style(a)
    ax.plot(eq.index, eq.values, color=BOT, linewidth=2, label="Il tuo bot")
    if btc is not None and len(btc) > 1:
        b = btc.tz_convert(tz)
        b = b[b.index >= eq.index[0]]
        if len(b) > 1:
            ax.plot(b.index, base * b / b.iloc[0], color=BTC, linewidth=1.4, alpha=0.9,
                    label="Se avessi comprato solo Bitcoin")
    ax.axhline(engine.state().get("initial_capital") or base, color=MUTED, linewidth=0.8, linestyle="--")
    ret = eq.iloc[-1] / base - 1
    ax.set_title(f"Andamento del portafoglio  ({ret * 100:+.1f}%)".replace(".", ","), loc="left", color=INK, fontsize=12,
                 fontweight="bold")
    ax.set_ylabel(engine.cfg.quote, color=MUTED, fontsize=9)
    ax.legend(frameon=False, fontsize=9, loc="upper left", labelcolor=INK)
    ax.annotate(f"{eq.iloc[-1]:.2f}".replace(".", ","), (eq.index[-1], eq.iloc[-1]), xytext=(6, 0), textcoords="offset points",
                color=BOT, fontsize=9, fontweight="bold", va="center")
    dd = eq / eq.cummax() - 1
    ax2.fill_between(dd.index, dd.values * 100, 0, color=NEG, alpha=0.25, linewidth=0)
    ax2.plot(dd.index, dd.values * 100, color=NEG, linewidth=1)
    ax2.set_ylabel("Calo %", color=MUTED, fontsize=9)
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m", tz=tz))
    fig.autofmt_xdate()
    return _png(fig)


def allocation_chart(engine) -> bytes:
    val = engine.valuation()
    items = sorted(val["values"].items(), key=lambda kv: -kv[1])
    labels = [k for k, _ in items] + ["Liquidità"]
    vals = [v for _, v in items] + [max(val["cash"], 0)]
    if sum(vals) <= 0:
        return _placeholder("Portafoglio vuoto")
    fig, ax = plt.subplots(figsize=(6, 4.2), dpi=150)
    fig.patch.set_facecolor(BG)
    colors = PALETTE[:len(items)] + ["#ced4da"]
    wedges, _ = ax.pie(vals, colors=colors, startangle=90, counterclock=False,
                       wedgeprops={"width": 0.38, "edgecolor": BG, "linewidth": 2})
    tot = sum(vals)
    ax.text(0, 0.06, f"{tot:.2f}".replace(".", ","), ha="center", va="center", fontsize=16, fontweight="bold", color=INK)
    ax.text(0, -0.14, engine.cfg.quote, ha="center", va="center", fontsize=9, color=MUTED)
    ax.legend(wedges, [f"{l}  {v / tot * 100:.0f}%" for l, v in zip(labels, vals)], frameon=False,
              loc="center left", bbox_to_anchor=(1.0, 0.5), fontsize=10, labelcolor=INK)
    ax.set_title("Com'è diviso il portafoglio", loc="left", color=INK, fontsize=12, fontweight="bold")
    ax.set_aspect("equal")
    return _png(fig)


def _placeholder(text: str) -> bytes:
    fig, ax = plt.subplots(figsize=(6, 2), dpi=150)
    fig.patch.set_facecolor(BG)
    ax.axis("off")
    ax.text(0.5, 0.5, text, ha="center", va="center", color=MUTED, fontsize=12)
    return _png(fig)


def _png(fig) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", facecolor=BG)
    plt.close(fig)
    return buf.getvalue()
