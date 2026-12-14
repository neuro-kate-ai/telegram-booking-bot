"""Telegram bot for booking appointments: service -> day -> time -> confirmation.

Bookings are stored in SQLite; a time slot cannot be booked twice.
The owner (ADMIN_ID) gets a notification about every new booking.
"""
import logging
import os
import sqlite3
from datetime import date, timedelta

from dotenv import load_dotenv
from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup, Update
from telegram.error import BadRequest
from telegram.ext import (ApplicationBuilder, CallbackQueryHandler,
                          CommandHandler, ContextTypes)

load_dotenv()
TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ.get("ADMIN_ID") or "0")
DB_PATH = os.environ.get("DB_PATH", "bookings.db")

SERVICES = ["Consultation (30 min)", "Standard session (60 min)", "Extended session (90 min)"]
SLOTS = ["10:00", "11:00", "12:00", "14:00", "15:00", "16:00", "17:00"]
DAYS_AHEAD = 7

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)  # keep the bot token out of logs


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS bookings (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               user_id INTEGER NOT NULL,
               name TEXT,
               service TEXT NOT NULL,
               day TEXT NOT NULL,
               slot TEXT NOT NULL,
               UNIQUE (day, slot))"""
    )
    return conn


def taken(day: str) -> set:
    with db() as conn:
        rows = conn.execute("SELECT slot FROM bookings WHERE day = ?", (day,)).fetchall()
    return {r[0] for r in rows}


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.clear()
    kb = [[Btn(s, callback_data=f"svc:{i}")] for i, s in enumerate(SERVICES)]
    kb.append([Btn("✖ Cancel", callback_data="stop")])
    await update.effective_message.reply_text("Hi! Choose a service:", reply_markup=Markup(kb))


async def my_bookings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    with db() as conn:
        rows = conn.execute(
            "SELECT id, service, day, slot FROM bookings WHERE user_id = ? AND day >= ? ORDER BY day, slot",
            (update.effective_user.id, date.today().isoformat()),
        ).fetchall()
    if not rows:
        await update.message.reply_text("You have no upcoming bookings. Press /start to book.")
        return
    for bid, service, day, slot in rows:
        kb = Markup([[Btn("Cancel", callback_data=f"del:{bid}")]])
        await update.message.reply_text(f"{service}\n{day} at {slot}", reply_markup=kb)


def back(target: str) -> list:
    """Bottom row of every step: go one step back, or cancel the whole booking."""
    return [Btn("« Back", callback_data=f"back:{target}"), Btn("✖ Cancel", callback_data="stop")]


async def show_services(q) -> None:
    kb = [[Btn(s, callback_data=f"svc:{i}")] for i, s in enumerate(SERVICES)]
    kb.append([Btn("✖ Cancel", callback_data="stop")])
    await q.edit_message_text("Choose a service:", reply_markup=Markup(kb))


async def show_days(q) -> None:
    today = date.today()
    kb = [[Btn((today + timedelta(d)).strftime("%a %d.%m"),
               callback_data=f"day:{(today + timedelta(d)).isoformat()}")]
          for d in range(1, DAYS_AHEAD + 1)]
    kb.append(back("svc"))
    await q.edit_message_text("Choose a day:", reply_markup=Markup(kb))


async def show_slots(q, day: str) -> None:
    free = [s for s in SLOTS if s not in taken(day)]
    kb = [[Btn(s, callback_data=f"slot:{s}")] for s in free]
    kb.append(back("day"))
    text = f"Free times on {day}:" if free else "No free slots that day. Pick another day."
    await q.edit_message_text(text, reply_markup=Markup(kb))


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    try:
        await q.answer()
    except BadRequest:
        pass  # the query is too old (slow network / double tap); carry on anyway
    kind, _, value = q.data.partition(":")
    ud = context.user_data

    if kind == "svc":
        ud["service"] = SERVICES[int(value)]
        await show_days(q)

    elif kind == "day":
        ud["day"] = value
        await show_slots(q, value)

    elif kind == "slot":
        ud["slot"] = value
        kb = [[Btn("Confirm", callback_data="ok")], back("slot")]
        text = f"{ud['service']}\n{ud['day']} at {value}\n\nConfirm the booking?"
        await q.edit_message_text(text, reply_markup=Markup(kb))

    elif kind == "back":  # one step back; value = the screen to return to
        if value == "svc":
            ud.clear()
            await show_services(q)
        elif value == "day" and "service" in ud:
            await show_days(q)
        elif value == "slot" and "day" in ud:
            await show_slots(q, ud["day"])
        else:
            await q.edit_message_text("Session expired. Press /start to begin again.")

    elif kind == "stop":  # the customer changed their mind: drop everything
        ud.clear()
        await q.edit_message_text("Cancelled. Press /start whenever you want to book.")

    elif kind == "ok":
        if not {"service", "day", "slot"} <= ud.keys():
            await q.edit_message_text("Session expired. Press /start to begin again.")
            return
        try:
            with db() as conn:
                conn.execute(
                    "INSERT INTO bookings (user_id, name, service, day, slot) VALUES (?, ?, ?, ?, ?)",
                    (q.from_user.id, q.from_user.full_name, ud["service"], ud["day"], ud["slot"]),
                )
        except sqlite3.IntegrityError:
            await q.edit_message_text("Sorry, this time was just taken. Press /start to choose another.")
            return
        await q.edit_message_text(f"Booked: {ud['service']}, {ud['day']} at {ud['slot']}. See you!")
        if ADMIN_ID:
            await context.bot.send_message(
                ADMIN_ID, f"New booking: {q.from_user.full_name}\n{ud['service']}\n{ud['day']} at {ud['slot']}")
        ud.clear()

    elif kind == "del":
        with db() as conn:
            conn.execute("DELETE FROM bookings WHERE id = ? AND user_id = ?", (int(value), q.from_user.id))
        await q.edit_message_text("Booking cancelled.")


def main() -> None:
    app = (ApplicationBuilder().token(TOKEN)
           .connect_timeout(30).read_timeout(30).write_timeout(30).pool_timeout(30).build())
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("my", my_bookings))
    app.add_handler(CallbackQueryHandler(on_button))
    app.run_polling()


if __name__ == "__main__":
    main()
