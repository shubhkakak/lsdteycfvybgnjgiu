"""
Ads Logs Bot — real-time advertisement delivery feed.

Activate by setting ADS_LOGS_BOT_TOKEN as an environment variable
(required at startup — see config.py).

Users subscribe by sending /start.  Live log lines are pushed by
userbot.py via live_log.emit_instant().

Every event is delivered as its own individual Telegram message:
  ✅  <name>          — ad delivered successfully
  ❌  <name> — reason — delivery failed
  💬 Ad reply        — someone replied to an ad
  📣 Ad mention      — someone mentioned the account
  🔄 Cycle started   — beginning of a send round
  📋 Cycle complete  — end-of-round summary
"""
import asyncio
import json
import logging

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

import database as db
import live_log

logger = logging.getLogger(__name__)

_app: Application | None = None
_consumer_task: asyncio.Task | None = None


# ── Subscription ──────────────────────────────────────────────────────────────

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Subscribe this user to live log lines."""
    user_id = update.effective_user.id
    live_log.add_subscriber(user_id)

    # Persist updated subscriber list to DB
    subs = list(live_log.get_subscribers())
    await db.set_setting("logs_bot_subscribers", json.dumps(subs))

    await update.message.reply_text(
        "📊 *Ads Logs — Live Feed*\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "✅ *Subscribed!*  Live updates will appear here automatically.\n\n"
        "📡 *What you'll see:*\n"
        "  • `🔄 Cycle started` — total targets for this round\n"
        "  • `✅ Name` — message delivered successfully\n"
        "  • `❌ Name — reason` — delivery failure\n"
        "  • `💬 Ad reply` — someone replied to your ad\n"
        "  • `📣 Ad mention` — someone mentioned your account\n"
        "  • `📋 Cycle complete` — summary at end of each round\n\n"
        "Each event arrives as its own separate message.\n\n"
        "🔁 Logs continue cycle after cycle with no action required from you.\n\n"
        "_Keep this chat open.  No further interaction needed._",
        parse_mode="Markdown",
    )


# ── Broadcast ─────────────────────────────────────────────────────────────────

async def _send_to_all(app: Application, text: str) -> None:
    """Broadcast a message to every subscriber."""
    subs = live_log.get_subscribers()
    for uid in subs:
        try:
            await app.bot.send_message(uid, text, parse_mode="Markdown")
        except Exception as e:
            logger.debug("LogsBot → %s send error: %s", uid, e)


# ── Consumer ──────────────────────────────────────────────────────────────────

async def _consumer(app: Application) -> None:
    """
    Drain the shared live-log queue and broadcast each event to all subscribers
    as its own individual Telegram message.  No batching — every item is sent
    immediately so the user sees one message per event.
    """
    queue = live_log._queue
    if queue is None:
        return

    while True:
        try:
            _kind, text = await queue.get()
            queue.task_done()
            # Send every event — regardless of kind — as its own message.
            await _send_to_all(app, text)

        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.warning("LogsBot consumer error: %s", e)
            await asyncio.sleep(1)


# ── Lifecycle ─────────────────────────────────────────────────────────────────

def build_app(token: str) -> Application:
    global _app
    _app = (
        Application.builder()
        .token(token)
        .concurrent_updates(True)
        .build()
    )
    _app.add_handler(CommandHandler("start", cmd_start))
    return _app


async def start_consumer(app: Application) -> None:
    global _consumer_task
    _consumer_task = asyncio.create_task(
        _consumer(app), name="logs_bot_consumer"
    )


async def stop_consumer() -> None:
    global _consumer_task
    if _consumer_task and not _consumer_task.done():
        _consumer_task.cancel()
        try:
            await _consumer_task
        except asyncio.CancelledError:
            pass
        _consumer_task = None
