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


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    kind, _, value = q.data.partition(":")
    ud = context.user_data

    if kind == "svc":
        ud["service"] = SERVICES[int(value)]
        today = date.today()
        kb = [[Btn((today + timedelta(d)).strftime("%a %d.%m"),
                   callback_data=f"day:{(today + timedelta(d)).isoformat()}")]
              for d in range(1, DAYS_AHEAD + 1)]
        await q.edit_message_text("Choose a day:", reply_markup=Markup(kb))

    elif kind == "day":
        ud["day"] = value
        free = [s for s in SLOTS if s not in taken(value)]
        if not free:
            await q.edit_message_text("No free slots that day. Press /start and pick another day.")
            return
        kb = [[Btn(s, callback_data=f"slot:{s}")] for s in free]
        await q.edit_message_text(f"Free times on {value}:", reply_markup=Markup(kb))

    elif kind == "slot":
        ud["slot"] = value
        kb = [[Btn("Confirm", callback_data="ok"), Btn("Start over", callback_data="again")]]
        text = f"{ud['service']}\n{ud['day']} at {value}\n\nConfirm the booking?"
        await q.edit_message_text(text, reply_markup=Markup(kb))

    elif kind == "ok":
        try:
            with db() as conn:
                conn.execute(
                    "INSERT INTO bookings (user_id, name, service, day, slot) VALUES (?, ?, ?, ?, ?)",
                    (q.from_user.id, q.from_user.full_name, ud["service"], ud["day"], ud["slot"]),
                )
        except (sqlite3.IntegrityError, KeyError):
            await q.edit_message_text("Sorry, this time was just taken. Press /start to choose another.")
            return
        await q.edit_message_text(f"Booked: {ud['service']}, {ud['day']} at {ud['slot']}. See you!")
        if ADMIN_ID:
            await context.bot.send_message(
                ADMIN_ID, f"New booking: {q.from_user.full_name}\n{ud['service']}\n{ud['day']} at {ud['slot']}")
        ud.clear()

    elif kind == "again":
        ud.clear()
        kb = [[Btn(s, callback_data=f"svc:{i}")] for i, s in enumerate(SERVICES)]
        await q.edit_message_text("Choose a service:", reply_markup=Markup(kb))

    elif kind == "del":
        with db() as conn:
            conn.execute("DELETE FROM bookings WHERE id = ? AND user_id = ?", (int(value), q.from_user.id))
        await q.edit_message_text("Booking cancelled.")


def main() -> None:
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("my", my_bookings))
    app.add_handler(CallbackQueryHandler(on_button))
    app.run_polling()


if __name__ == "__main__":
    main()
