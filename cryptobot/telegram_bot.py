"""Interfaccia Telegram: menu a pulsanti, notifiche, grafici, impostazioni e comandi di emergenza.

Il bot risponde SOLO al suo proprietario. Al primo avvio, se nel file .env non c'è
TELEGRAM_OWNER_ID, nel registro (log) compare un codice di abbinamento: basta scrivere al bot
`/start CODICE` e da quel momento il bot riconosce solo te.
"""
from __future__ import annotations

import asyncio
import csv
import io
import logging
import secrets
from datetime import time as dtime

import pandas as pd
from telegram import (BotCommand, InlineKeyboardButton as IB, InlineKeyboardMarkup as IKM, KeyboardButton,
                      ReplyKeyboardMarkup, Update)
from telegram.constants import ParseMode
from telegram.error import Forbidden, NetworkError, RetryAfter, TimedOut
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler,
                          filters)

from . import charts, explain

log = logging.getLogger("cryptobot.telegram")

MAIN_BUTTONS = [["📊 Situazione", "💼 Portafoglio"], ["📈 Grafico", "🧾 Operazioni"],
                ["🧠 Perché?", "🎓 Impara"], ["⚙️ Impostazioni", "🛑 Emergenza"]]
KEYBOARD = ReplyKeyboardMarkup([[KeyboardButton(t) for t in row] for row in MAIN_BUTTONS],
                               resize_keyboard=True, is_persistent=True)

COMMANDS = [
    ("menu", "Mostra il menu principale"), ("stato", "Situazione attuale"), ("portafoglio", "Cosa possiedi ora"),
    ("grafico", "Grafico dell'andamento"), ("operazioni", "Ultime operazioni"), ("perche", "Perché il bot ha queste posizioni"),
    ("report", "Riepilogo adesso"), ("pronto", "Pronto per i soldi veri?"), ("impara", "Lezioni per principianti"),
    ("impostazioni", "Rischio, notifiche, silenzio"), ("pausa", "Metti in pausa le operazioni"),
    ("riprendi", "Riprendi le operazioni"), ("stop", "Emergenza: vendi tutto e fermati"),
    ("esporta", "File delle operazioni (per le tasse)"), ("info", "Stato tecnico del bot"), ("aiuto", "Guida rapida"),
]


def _in_quiet(now: pd.Timestamp, s: dict, tz) -> bool:
    if not s["quiet_enabled"]:
        return False
    local = now.tz_convert(tz)
    cur = local.hour * 60 + local.minute
    h1, m1 = map(int, s["quiet_start"].split(":"))
    h2, m2 = map(int, s["quiet_end"].split(":"))
    a, b = h1 * 60 + m1, h2 * 60 + m2
    return a <= cur < b if a < b else (cur >= a or cur < b)


class TelegramUI:
    def __init__(self, cfg, engine):
        self.cfg, self.engine, self.store = cfg, engine, engine.store
        self._tick_lock = asyncio.Lock()
        self.app = Application.builder().token(cfg.telegram_token).concurrent_updates(False).build()
        owner = cfg.telegram_owner_id or self.store.get("owner_id", 0)
        self.owner_id = int(owner or 0)
        if not self.owner_id:
            code = self.store.get("pairing_code")
            if not code:
                code = f"{secrets.randbelow(900000) + 100000}"
                self.store.set("pairing_code", code)
            self.pairing_code = code
            log.warning("=" * 60)
            log.warning("CODICE DI ABBINAMENTO TELEGRAM: %s", code)
            log.warning("Apri il tuo bot su Telegram e scrivi:  /start %s", code)
            log.warning("=" * 60)
            print(f"\n>>> Apri il tuo bot su Telegram e scrivi:  /start {code}\n", flush=True)
        self._register()

    # ---------------------------------------------------------------- avvio
    def _register(self):
        a = self.app
        a.add_handler(CommandHandler("start", self.cmd_start))
        cmds = {
            "menu": self.cmd_menu, "stato": self.cmd_status, "portafoglio": self.cmd_portfolio,
            "grafico": self.cmd_chart, "operazioni": self.cmd_trades, "perche": self.cmd_why,
            "report": self.cmd_report, "pronto": self.cmd_ready, "impara": self.cmd_learn,
            "impostazioni": self.cmd_settings, "pausa": self.cmd_pause, "riprendi": self.cmd_resume,
            "stop": self.cmd_stop, "esporta": self.cmd_export, "info": self.cmd_info, "aiuto": self.cmd_help,
            "help": self.cmd_help,
        }
        for name, fn in cmds.items():
            a.add_handler(CommandHandler(name, self._guard(fn)))
        a.add_handler(CallbackQueryHandler(self._guard(self.on_button)))
        a.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self._guard(self.on_text)))
        a.add_error_handler(self.on_error)
        jq = a.job_queue
        jq.run_repeating(self.job_tick, interval=30, first=3, name="tick")
        jq.run_repeating(self.job_outbox, interval=5, first=5, name="outbox")
        jq.run_daily(self.job_prune, time=dtime(3, 17), name="prune")
        a.post_init = self.post_init

    async def post_init(self, app: Application):
        await app.bot.set_my_commands([BotCommand(c, d) for c, d in COMMANDS])
        me = await app.bot.get_me()
        log.info("bot Telegram collegato: @%s", me.username)
        if self.owner_id:
            self.store.queue("alert", "🔄 <b>Bot (ri)avviato</b> e operativo. Scrivi /menu per i comandi.")

    def run(self):
        self.app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=False)

    # ---------------------------------------------------------------- sicurezza
    def _guard(self, fn):
        async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
            uid = update.effective_user.id if update.effective_user else None
            if not self.owner_id or uid != self.owner_id:
                if update.effective_message:
                    await update.effective_message.reply_text("🔒 Questo è un bot privato.")
                log.warning("accesso negato all'utente %s", uid)
                return
            return await fn(update, context)
        return wrapper

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        uid = update.effective_user.id
        if not self.owner_id:
            code = context.args[0] if context.args else ""
            if code and code == getattr(self, "pairing_code", None):
                self.owner_id = uid
                self.store.set("owner_id", uid)
                self.store.set("owner_chat", update.effective_chat.id)
                self.store.set("pairing_code", None)
                self.store.event("info", "pairing", f"proprietario registrato: {uid}")
                await update.message.reply_text(
                    "✅ <b>Abbinamento riuscito!</b> Da ora questo bot risponde solo a te.\n\n"
                    + explain.LESSONS["come"][1], parse_mode=ParseMode.HTML, reply_markup=KEYBOARD)
                return
            await update.message.reply_text("🔒 Bot privato. Per abbinarlo scrivi /start seguito dal codice "
                                            "che trovi nel registro del server.")
            return
        if uid != self.owner_id:
            await update.message.reply_text("🔒 Questo è un bot privato.")
            return
        self.store.set("owner_chat", update.effective_chat.id)
        await update.message.reply_text("👋 Ciao! Sono il tuo bot di trading. Usa i pulsanti qui sotto.",
                                        reply_markup=KEYBOARD)

    # ---------------------------------------------------------------- utilità di invio
    async def _reply(self, update: Update, text: str, kb=None):
        msg = update.effective_message
        await msg.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb or KEYBOARD,
                             disable_web_page_preview=True)

    async def _edit_or_reply(self, update: Update, text: str, kb=None):
        q = update.callback_query
        if q:
            try:
                await q.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb,
                                          disable_web_page_preview=True)
                return
            except Exception:
                pass
        await self._reply(update, text, kb)

    async def _bg(self, fn, *args):
        return await asyncio.to_thread(fn, *args)

    # ---------------------------------------------------------------- comandi
    async def cmd_menu(self, update, context):
        await self._reply(update, "📋 <b>Menu</b>\nUsa i pulsanti qui sotto, oppure i comandi con / (es. /stato).")

    async def cmd_status(self, update, context):
        now = pd.Timestamp.now(tz="UTC")
        text = await self._bg(explain.status_card, self.engine, now)
        kb = IKM([[IB("🔄 Aggiorna", callback_data="status"), IB("📈 Grafico", callback_data="chart:30")]])
        await self._reply(update, text, kb)

    async def cmd_portfolio(self, update, context):
        text = await self._bg(explain.portfolio_card, self.engine)
        kb = IKM([[IB("🍩 Grafico a torta", callback_data="chart:alloc"), IB("🧠 Perché?", callback_data="why")]])
        await self._reply(update, text, kb)

    async def cmd_chart(self, update, context):
        kb = IKM([[IB("7 giorni", callback_data="chart:7"), IB("30 giorni", callback_data="chart:30"),
                   IB("Tutto", callback_data="chart:all")], [IB("🍩 Composizione", callback_data="chart:alloc")]])
        await self._reply(update, "📈 Quale grafico vuoi vedere?", kb)

    async def cmd_trades(self, update, context):
        await self._reply(update, await self._bg(explain.trades_card, self.engine))

    async def cmd_why(self, update, context):
        await self._reply(update, await self._bg(explain.why_card, self.engine))

    async def cmd_report(self, update, context):
        now = pd.Timestamp.now(tz="UTC")
        await self._reply(update, await self._bg(explain.daily_report, self.engine, now))

    async def cmd_ready(self, update, context):
        rd = await self._bg(self.engine.readiness)
        await self._reply(update, explain.readiness_card(rd))

    async def cmd_learn(self, update, context):
        rows, row = [], []
        for k, (title, _) in explain.LESSONS.items():
            row.append(IB(title, callback_data=f"learn:{k}"))
            if len(row) == 2:
                rows.append(row); row = []
        if row:
            rows.append(row)
        await self._reply(update, "🎓 <b>Impara</b> — scegli un argomento:", IKM(rows))

    async def cmd_settings(self, update, context):
        await self._edit_or_reply(update, *self._settings_view())

    def _settings_view(self):
        s = self.engine.settings()
        icon, name, desc = explain.RISK_TEXT[s["risk_level"]]
        quiet = f"{s['quiet_start']}–{s['quiet_end']}" if s["quiet_enabled"] else "disattivato"
        text = ("⚙️ <b>Impostazioni</b>\n\n"
                f"• Rischio: {icon} <b>{name}</b> — {desc}\n"
                f"• Notifiche: <b>{'Dettagliate' if s['notify_mode'] == 'dettagliata' else 'Normali'}</b>\n"
                f"• Silenzio notturno: <b>{quiet}</b> (gli allarmi arrivano sempre)\n"
                f"• Report serale: <b>{s['report_time']}</b>\n"
                f"• Mostra valori in euro: <b>{'sì' if s['show_eur'] else 'no'}</b>")
        kb = IKM([
            [IB(f"{icon} Rischio", callback_data="set:risk")],
            [IB("🔔 Notifiche: " + ("Dettagliate" if s["notify_mode"] == "dettagliata" else "Normali"),
                callback_data="set:notify")],
            [IB("🌙 Silenzio notturno", callback_data="set:quiet"), IB("🕘 Ora report", callback_data="set:report")],
            [IB("💶 Euro: " + ("sì" if s["show_eur"] else "no"), callback_data="set:eur")],
        ])
        return text, kb

    async def cmd_pause(self, update, context):
        await self._bg(self.engine.pause, True)
        await self._reply(update, "⏸ <b>Bot in pausa.</b> Non farà nuove operazioni, ma continua a "
                                  "controllare il mercato e a mandarti i report. Le posizioni aperte restano.\n"
                                  "Scrivi /riprendi per ripartire.")

    async def cmd_resume(self, update, context):
        await self._bg(self.engine.pause, False)
        await self._reply(update, "▶️ <b>Bot ripartito.</b> Alla prossima analisi (entro 4 ore) "
                                  "riallineerà il portafoglio alla strategia.")

    async def cmd_stop(self, update, context):
        kb = IKM([[IB("🔴 Sì, vendi tutto e fermati", callback_data="stop:confirm")],
                  [IB("⏸ No, metti solo in pausa", callback_data="stop:pause")],
                  [IB("↩️ Annulla", callback_data="stop:cancel")]])
        await self._reply(update, "🛑 <b>Emergenza</b>\nVuoi vendere tutte le cripto e fermare il bot?\n"
                                  "<i>Le vendite avvengono subito al prezzo di mercato.</i>", kb)

    async def cmd_export(self, update, context):
        rows = self.store.trades(limit=10**7, mode=self.engine.broker.mode)
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(["data_utc", "cripto", "operazione", "quantita", "prezzo", "controvalore", "commissione",
                    "valuta", "modalita", "motivo"])
        for r in reversed(rows):
            w.writerow([r["time"], r["symbol"], "acquisto" if r["side"] == "buy" else "vendita", r["qty"],
                        r["price"], round(r["value"], 6), round(r["fee"], 6), self.cfg.quote, r["mode"], r["reason"]])
        data = io.BytesIO(buf.getvalue().encode("utf-8-sig"))
        data.name = "operazioni.csv"
        await update.effective_message.reply_document(data, caption=f"🧾 {len(rows)} operazioni. Apribile con Excel.")

    async def cmd_info(self, update, context):
        st = self.engine.state()
        errs = self.store.events(limit=5, level="error")
        lines = ["🔧 <b>Stato tecnico</b>",
                 f"Exchange: {self.cfg.exchange.upper()} · valuta {self.cfg.quote} · modalità {self.cfg.mode_name}",
                 f"Avviato: {explain.local_time(st['start_time'], self.cfg) if st.get('start_time') else 'n.d.'}",
                 f"Ultima candela analizzata: {explain.local_time(pd.Timestamp(st['last_bar']) + pd.Timedelta(hours=4), self.cfg) if st.get('last_bar') else 'nessuna'}",
                 f"Operazioni totali: {self.store.trade_count(self.engine.broker.mode)}"]
        if errs:
            lines.append("\nUltimi errori:")
            lines += [f"• {explain.local_time(e['time'], self.cfg)} {explain.esc(e['message'][:120])}" for e in errs]
        else:
            lines.append("✅ Nessun errore registrato.")
        await self._reply(update, "\n".join(lines))

    async def cmd_help(self, update, context):
        await self._reply(update, "❓ <b>Guida rapida</b>\n" + "\n".join(f"/{c} — {d}" for c, d in COMMANDS)
                          + "\n\nI pulsanti in basso fanno le cose più comuni. 🛑 Emergenza ferma tutto.")

    # ---------------------------------------------------------------- testo e pulsanti
    async def on_text(self, update, context):
        t = (update.message.text or "").strip()
        routes = {"📊 Situazione": self.cmd_status, "💼 Portafoglio": self.cmd_portfolio,
                  "📈 Grafico": self.cmd_chart, "🧾 Operazioni": self.cmd_trades, "🧠 Perché?": self.cmd_why,
                  "🎓 Impara": self.cmd_learn, "⚙️ Impostazioni": self.cmd_settings, "🛑 Emergenza": self.cmd_emergency}
        fn = routes.get(t)
        if fn:
            return await fn(update, context)
        await self._reply(update, "Non ho capito 🙂 Usa i pulsanti qui sotto o scrivi /aiuto.")

    async def cmd_emergency(self, update, context):
        st = self.engine.state()
        rows = [[IB("▶️ Riprendi" if st.get("paused") else "⏸ Pausa",
                    callback_data="emg:resume" if st.get("paused") else "emg:pause")],
                [IB("🔴 Vendi tutto e fermati", callback_data="emg:stop")]]
        await self._reply(update, "🛑 <b>Comandi di emergenza</b>\n"
                                  "• <b>Pausa</b>: nessuna nuova operazione, le posizioni restano.\n"
                                  "• <b>Vendi tutto</b>: vende ogni cripto e ferma il bot.", IKM(rows))

    async def on_button(self, update: Update, context):
        q = update.callback_query
        await q.answer()
        data = q.data or ""
        if data == "status":
            text = await self._bg(explain.status_card, self.engine, pd.Timestamp.now(tz="UTC"))
            return await self._edit_or_reply(update, text, IKM([[IB("🔄 Aggiorna", callback_data="status"),
                                                                 IB("📈 Grafico", callback_data="chart:30")]]))
        if data == "why":
            return await self._reply(update, await self._bg(explain.why_card, self.engine))
        if data.startswith("chart:"):
            kind = data.split(":")[1]
            if kind == "alloc":
                png = await self._bg(charts.allocation_chart, self.engine)
            else:
                png = await self._bg(charts.equity_chart, self.engine, None if kind == "all" else int(kind))
            return await q.message.reply_photo(png)
        if data.startswith("learn:"):
            title, body = explain.LESSONS[data.split(":")[1]]
            return await self._reply(update, f"<b>{title}</b>\n\n{body}")
        if data.startswith("set:"):
            return await self._settings_action(update, data[4:])
        if data.startswith("emg:") or data.startswith("stop:"):
            action = data.split(":")[1]
            if action == "pause":
                await self._bg(self.engine.pause, True)
                return await self._edit_or_reply(update, "⏸ <b>Bot in pausa.</b> Scrivi /riprendi per ripartire.")
            if action == "resume":
                await self._bg(self.engine.pause, False)
                return await self._edit_or_reply(update, "▶️ <b>Bot ripartito.</b>")
            if action == "stop":
                return await self.cmd_stop(update, context)
            if action == "confirm":
                await self._edit_or_reply(update, "⏳ Vendo tutto...")
                await self._bg(self.engine.emergency_stop, "fermato da te con il comando di emergenza")
                return
            if action == "cancel":
                return await self._edit_or_reply(update, "↩️ Annullato. Il bot continua normalmente.")

    async def _settings_action(self, update, action: str):
        s = self.engine.settings()
        if action == "risk":
            rows = []
            for k, (icon, name, desc) in explain.RISK_TEXT.items():
                e = explain.EXPECTED[k]
                mark = " ✅" if s["risk_level"] == k else ""
                rows.append([IB(f"{icon} {name}{mark}", callback_data=f"set:risk={k}")])
            rows.append([IB("↩️ Indietro", callback_data="set:back")])
            text = "📊 <b>Livello di rischio</b>\nRisultati nei test (lug 2022 – dic 2026, periodo mai visto dal bot):\n\n"
            for k, (icon, name, desc) in explain.RISK_TEXT.items():
                e = explain.EXPECTED[k]
                text += f"{icon} <b>{name}</b>: circa {explain.pct(e['cagr'], d=0)}/anno, calo massimo {explain.pct(e['dd'], d=0)}\n<i>{desc}</i>\n\n"
            text += "⚠️ Sono risultati passati: il futuro può essere peggiore."
            return await self._edit_or_reply(update, text, IKM(rows))
        if action.startswith("risk="):
            self.engine.update_setting("risk_level", action.split("=")[1])
        elif action == "notify":
            self.engine.update_setting("notify_mode", "normale" if s["notify_mode"] == "dettagliata" else "dettagliata")
        elif action == "eur":
            self.engine.update_setting("show_eur", not s["show_eur"])
        elif action == "quiet":
            rows = [[IB("Disattiva", callback_data="set:q=off")],
                    [IB("22:00–07:00", callback_data="set:q=22:00-07:00"), IB("23:00–07:00", callback_data="set:q=23:00-07:00")],
                    [IB("00:00–08:00", callback_data="set:q=00:00-08:00"), IB("23:00–06:00", callback_data="set:q=23:00-06:00")],
                    [IB("↩️ Indietro", callback_data="set:back")]]
            return await self._edit_or_reply(update, "🌙 <b>Silenzio notturno</b>\nI messaggi non urgenti arrivano "
                                                     "al risveglio tutti insieme. Gli allarmi arrivano sempre.", IKM(rows))
        elif action.startswith("q="):
            v = action[2:]
            if v == "off":
                self.engine.update_setting("quiet_enabled", False)
            else:
                a, b = v.split("-")
                self.engine.update_setting("quiet_enabled", True)
                self.engine.update_setting("quiet_start", a)
                self.engine.update_setting("quiet_end", b)
        elif action == "report":
            rows = [[IB(t, callback_data=f"set:r={t}") for t in ("19:00", "20:30", "21:30", "22:30")],
                    [IB("↩️ Indietro", callback_data="set:back")]]
            return await self._edit_or_reply(update, "🕘 A che ora vuoi il riepilogo serale?", IKM(rows))
        elif action.startswith("r="):
            self.engine.update_setting("report_time", action[2:])
        await self._edit_or_reply(update, *self._settings_view())

    # ---------------------------------------------------------------- lavori periodici
    async def job_tick(self, context):
        if self._tick_lock.locked():
            return
        async with self._tick_lock:
            await asyncio.to_thread(self.engine.tick)

    async def job_prune(self, context):
        await asyncio.to_thread(self.store.prune)

    async def job_outbox(self, context):
        chat = self.store.get("owner_chat") or self.owner_id
        if not chat:
            return
        pending = self.store.pending()
        if not pending:
            return
        now = pd.Timestamp.now(tz="UTC")
        s = self.engine.settings()
        quiet = _in_quiet(now, s, self.cfg.tz)
        held_details = []
        for m in pending:
            cat = m["category"]
            if cat == "detail" and s["notify_mode"] != "dettagliata":
                self.store.mark_sent([m["id"]], status=2)       # non richiesto: scartato
                continue
            if quiet and cat != "alert":
                continue                                         # aspetta la fine del silenzio
            if cat == "detail":
                held_details.append(m)
                continue
            if not await self._deliver(chat, m):
                return
        # delle analisi accumulate (es. durante la notte) si invia solo la più recente
        if held_details:
            if len(held_details) > 1:
                self.store.mark_sent([m["id"] for m in held_details[:-1]], status=2)
            await self._deliver(chat, held_details[-1])

    async def _deliver(self, chat, m) -> bool:
        try:
            if m["photo"] and m["photo"].startswith("chart:"):
                parts = m["photo"].split(":")
                days = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else None
                png = await asyncio.to_thread(charts.equity_chart, self.engine, days)
                await self.app.bot.send_photo(chat, png, caption=m["text"][:1024], parse_mode=ParseMode.HTML)
            else:
                await self.app.bot.send_message(chat, m["text"][:4096], parse_mode=ParseMode.HTML,
                                                disable_web_page_preview=True)
            self.store.mark_sent([m["id"]])
            await asyncio.sleep(0.4)
            return True
        except RetryAfter as e:
            await asyncio.sleep(float(e.retry_after) + 1)
            return False
        except (TimedOut, NetworkError) as e:
            log.warning("invio Telegram rimandato: %s", e)
            return False
        except Forbidden:
            log.error("l'utente ha bloccato il bot: messaggio scartato")
            self.store.mark_sent([m["id"]], status=3)
            return True
        except Exception as e:
            log.error("messaggio non inviabile (%s): %s", e, m["text"][:200])
            self.store.mark_sent([m["id"]], status=3)
            return True

    async def on_error(self, update, context: ContextTypes.DEFAULT_TYPE):
        log.error("errore Telegram: %s", context.error)
