# Telegram booking bot

A ready-to-use Telegram bot that lets clients book an appointment in four taps:
**service → day → time → confirm**.

- Free time slots only: a slot can't be booked twice (enforced by SQLite)
- Clients can list and cancel their bookings with `/my`
- The owner gets a message about every new booking
- ~130 lines of Python, one file, no server setup besides running the script

## Quick start

1. Create a bot in [@BotFather](https://t.me/BotFather) and copy the token.
2. Install and configure:

```bash
pip install -r requirements.txt
cp .env.example .env      # then put your BOT_TOKEN (and ADMIN_ID) into .env
python bot.py
```

3. Open your bot in Telegram and press `/start`.

## Customize

Edit the top of `bot.py`:

| What | Where |
|------|-------|
| Services | `SERVICES` |
| Working hours | `SLOTS` |
| How many days ahead | `DAYS_AHEAD` |

`ADMIN_ID` is your Telegram user id (ask [@userinfobot](https://t.me/userinfobot)); leave it empty to disable notifications.

## Want it adapted to your business?

I build custom Telegram bots and AI assistants for small business: payments, reminders, Google Calendar, CRM, an AI assistant that answers clients.
Write to me via the links in my GitHub profile.

