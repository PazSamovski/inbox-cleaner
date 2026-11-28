"""Telegram stock-trend bot.

Run:  python bot.py   (needs TELEGRAM_BOT_TOKEN in the environment or in .env)
"""
from __future__ import annotations

import asyncio
import datetime as dt
import html
import logging
import os
import re
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from analysis import analyze, detect_signals, add_indicators, format_analysis, format_summary_row
from charts import make_chart
from data import fetch_history, normalize_ticker
from storage import Store

load_dotenv()
logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("stockbot")

TZ = ZoneInfo(os.getenv("TZ_NAME", "Asia/Jerusalem"))
ALLOWED = {int(x) for x in os.getenv("ALLOWED_CHAT_IDS", "").replace(" ", "").split(",") if x}
DISCLAIMER = "<i>מידע טכני בלבד, לא ייעוץ השקעות.</i>"
AFFILIATE_URL = os.getenv("AFFILIATE_URL", "").strip()
PROMO = (f'\n\n📊 לגרפים מתקדמים והתראות: <a href="{html.escape(AFFILIATE_URL)}">TradingView</a> (קישור שותפים)'
         if AFFILIATE_URL else "")
store = Store()

HELP = f"""<b>📈 בוט מגמות מניות</b>

<b>ניתוח</b>
/a TICKER – ניתוח מגמה + גרף (אפשר גם פשוט לשלוח את הסימול)
  דוגמאות: <code>AAPL</code>, <code>NVDA</code>, <code>TEVA.TA</code> (ת"א עם ‎.TA), <code>^GSPC</code> (S&amp;P 500)

<b>רשימת מעקב</b>
/add AAPL MSFT – הוספה
/remove AAPL – הסרה
/list – הצגת הרשימה
/report – סיכום מגמות לכל הרשימה + אותות חדשים

<b>דוח יומי אוטומטי</b>
/daily 23:30 – דוח כל יום בשעה זו (שעון {TZ.key})
/daily off – ביטול

/myid – מזהה הצ'אט שלך

{DISCLAIMER}"""


# ---------------------------------------------------------------- helpers

def allowed(update: Update) -> bool:
    return not ALLOWED or (update.effective_chat and update.effective_chat.id in ALLOWED)


def parse_tickers(args: list[str]) -> tuple[list[str], list[str]]:
    good, bad = [], []
    for raw in " ".join(args).replace(",", " ").split():
        t = normalize_ticker(raw)
        (good if t else bad).append(t or raw)
    return good, bad


async def load(ticker: str):
    return await asyncio.to_thread(fetch_history, ticker)


async def send(update: Update, text: str):
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML, disable_web_page_preview=True)


async def build_report(chat_id: int, only_signals: bool = False) -> str | None:
    tickers = store.tickers(chat_id)
    if not tickers:
        return None
    rows, alerts, failed = [], [], []
    for t in tickers:
        try:
            df = await load(t)
            a = await asyncio.to_thread(analyze, t, df)
            rows.append(format_summary_row(a))
            sigs = await asyncio.to_thread(lambda: detect_signals(add_indicators(df), lookback=1))
            if sigs:
                alerts.append(f"<b>{t}</b>\n" + "\n".join(sigs))
        except Exception as e:  # noqa: BLE001
            log.warning("report %s failed: %s", t, e)
            failed.append(t)
    if only_signals and not alerts:
        return None
    parts = ["<b>📊 סיכום מגמות</b>", *rows]
    parts += ["", "<b>🔔 אותות חדשים היום</b>", *(alerts or ["אין אותות חדשים."])]
    if failed:
        parts += ["", "לא הצלחתי למשוך נתונים עבור: " + ", ".join(failed)]
    parts += ["", DISCLAIMER]
    return "\n".join(parts)


# ---------------------------------------------------------------- commands

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return await send(update, f"אין הרשאה. מזהה הצ'אט שלך: <code>{update.effective_chat.id}</code>")
    await send(update, HELP)


async def cmd_myid(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await send(update, f"מזהה הצ'אט שלך: <code>{update.effective_chat.id}</code>")


async def analyze_and_reply(update: Update, ticker: str):
    msg = await update.effective_message.reply_text(f"מנתח את {ticker}…")
    try:
        df = await load(ticker)
        a = await asyncio.to_thread(analyze, ticker, df)
        png = await asyncio.to_thread(make_chart, ticker, df)
    except LookupError:
        return await msg.edit_text(f"לא נמצאו נתונים עבור {ticker}. בדוק את הסימול (מניות ת\"א עם ‎.TA).")
    except ValueError:
        return await msg.edit_text(f"אין מספיק היסטוריה עבור {ticker} לניתוח.")
    except Exception as e:  # noqa: BLE001
        log.exception("analyze %s", ticker)
        return await msg.edit_text(f"שגיאה במשיכת נתונים: {html.escape(str(e))[:200]}")
    await msg.delete()
    await update.effective_message.reply_photo(png)
    await send(update, format_analysis(a) + "\n\n" + DISCLAIMER + PROMO)


async def cmd_analyze(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    good, bad = parse_tickers(ctx.args)
    if not good:
        return await send(update, "שימוש: /a AAPL")
    for t in good[:5]:
        await analyze_and_reply(update, t)


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    text = update.effective_message.text.strip()
    if re.fullmatch(r"[A-Za-z0-9.\-^=]{1,15}", text):
        await analyze_and_reply(update, text.upper())
    else:
        await send(update, "שלח סימול מניה (למשל <code>AAPL</code>) או /help")


async def cmd_add(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    good, bad = parse_tickers(ctx.args)
    if not good:
        return await send(update, "שימוש: /add AAPL MSFT TEVA.TA")
    added = store.add(update.effective_chat.id, good)
    txt = "נוספו: " + (", ".join(added) if added else "כלום (כבר ברשימה)")
    if bad:
        txt += "\nסימולים לא תקינים: " + html.escape(", ".join(bad))
    await send(update, txt)


async def cmd_remove(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    good, _ = parse_tickers(ctx.args)
    removed = store.remove(update.effective_chat.id, good)
    await send(update, "הוסרו: " + (", ".join(removed) if removed else "כלום"))


async def cmd_list(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    ts = store.tickers(update.effective_chat.id)
    daily = store.daily_schedules().get(update.effective_chat.id)
    txt = "רשימת מעקב: " + (", ".join(ts) if ts else "ריקה – הוסף עם /add")
    txt += f"\nדוח יומי: {daily if daily else 'כבוי'}"
    await send(update, txt)


async def cmd_report(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    msg = await update.effective_message.reply_text("מכין דוח…")
    rep = await build_report(update.effective_chat.id)
    await msg.delete()
    await send(update, rep or "רשימת המעקב ריקה – הוסף מניות עם /add")


# ---------------------------------------------------------------- daily job

async def daily_job(ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = ctx.job.chat_id
    rep = await build_report(chat_id)
    if rep:
        await ctx.bot.send_message(chat_id, rep, parse_mode=ParseMode.HTML)


def schedule_daily(app: Application, chat_id: int, hhmm: str | None):
    for job in app.job_queue.get_jobs_by_name(f"daily-{chat_id}"):
        job.schedule_removal()
    if hhmm:
        h, m = map(int, hhmm.split(":"))
        app.job_queue.run_daily(
            daily_job, time=dt.time(h, m, tzinfo=TZ), days=(0, 1, 2, 3, 4, 5, 6),
            chat_id=chat_id, name=f"daily-{chat_id}",
        )


async def cmd_daily(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    arg = (ctx.args[0] if ctx.args else "").lower()
    chat_id = update.effective_chat.id
    if arg == "off":
        store.set_daily(chat_id, None)
        schedule_daily(ctx.application, chat_id, None)
        return await send(update, "הדוח היומי בוטל.")
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", arg)
    if not m:
        return await send(update, "שימוש: /daily 23:30  או  /daily off")
    hhmm = f"{int(m[1]):02d}:{m[2]}"
    store.set_daily(chat_id, hhmm)
    schedule_daily(ctx.application, chat_id, hhmm)
    await send(update, f"✅ דוח יומי ישלח כל יום ב-{hhmm} ({TZ.key}).")


async def post_init(app: Application):
    for chat_id, hhmm in store.daily_schedules().items():
        schedule_daily(app, chat_id, hhmm)
    log.info("restored %d daily schedules", len(store.daily_schedules()))


def main():
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token or token == "put-your-token-here":
        raise SystemExit("Set TELEGRAM_BOT_TOKEN in .env (get one from @BotFather)")
    app = Application.builder().token(token).post_init(post_init).build()
    app.add_handler(CommandHandler(["start", "help"], cmd_start))
    app.add_handler(CommandHandler("myid", cmd_myid))
    app.add_handler(CommandHandler(["a", "analyze"], cmd_analyze))
    app.add_handler(CommandHandler("add", cmd_add))
    app.add_handler(CommandHandler("remove", cmd_remove))
    app.add_handler(CommandHandler("list", cmd_list))
    app.add_handler(CommandHandler("report", cmd_report))
    app.add_handler(CommandHandler("daily", cmd_daily))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    log.info("bot running")
    app.run_polling()


if __name__ == "__main__":
    main()
