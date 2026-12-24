"""Passes messages between the two sides without revealing who sent them."""
from datetime import datetime, timezone

from telegram.error import TelegramError

from . import common, counselor, ui
from .common import db
from .texts import t

KINDS = ("voice", "photo", "video", "video_note", "audio", "document", "sticker", "animation")


def content_of(msg):
    """Text to store, or None for types that are not relayed."""
    if msg.text:
        return msg.text
    for kind in KINDS:
        if getattr(msg, kind, None):
            return f"[{kind.replace('_', ' ')}] {msg.caption or ''}".strip()
    return None


async def record(context, s, role, text, stamp):
    await db(context).insert("messages", {"user_id": s["user_id"], "counselor_id": s["counselor_id"],
                                          "session_id": s["id"], "role": role, "text": text})
    values = {stamp: datetime.now(timezone.utc).isoformat()}
    if role == "User":
        values["reminded"] = False
    await db(context).update("sessions", values, id=s["id"])


async def from_user(update, context, user):
    msg, lang = update.effective_message, user.get("language") or "English"
    s = await common.active_session(context, user["user_id"])
    if not s:
        return await msg.reply_text(t("not_connected", lang))
    text = content_of(msg)
    if text is None:
        return await msg.reply_text(t("blocked_type", lang))
    c = await db(context).one("counselors", user_id=s["counselor_id"])
    cid, thread = int(c["user_id"]), s.get("thread_id")
    try:
        if thread and counselor.threads_on(context):
            await context.bot.copy_message(cid, msg.chat_id, msg.message_id, message_thread_id=thread)
        else:
            open_chats = await db(context).select("sessions", {"counselor_id": c["user_id"], "status": "active"})
            selected = c.get("active_session_id") == s["id"]
            if len(open_chats) > 1 or not selected:
                markup = None if selected else ui.inline([("Switch to this chat", f"switch:{s['id']}", "primary")])
                head = f"{user['nickname']}:" + (f" {msg.text}" if msg.text else "")
                await context.bot.send_message(cid, head[:4096], reply_markup=markup)
                if not msg.text:
                    await context.bot.copy_message(cid, msg.chat_id, msg.message_id)
            else:
                await context.bot.copy_message(cid, msg.chat_id, msg.message_id)
    except TelegramError as e:
        ui.log.error("Relay to counselor failed: %s", e)
        return await msg.reply_text(t("failed", lang))
    await record(context, s, "User", text, "last_user_msg_at")


async def from_counselor(update, context, c):
    msg = update.effective_message
    s = await counselor.current_session(update, context, c)
    if not s or s["status"] != "active":
        hint = ("Not sent. Open an active user's thread." if counselor.threads_on(context)
                else "Not sent. Choose a chat in My Counselees.")
        return await msg.reply_text(hint)
    text = content_of(msg)
    if text is None:
        return await msg.reply_text(t("blocked_type"))
    try:
        await context.bot.copy_message(int(s["user_id"]), msg.chat_id, msg.message_id)
    except TelegramError as e:
        ui.log.error("Relay to user failed: %s", e)
        return await msg.reply_text(t("failed"))
    await record(context, s, "Counselor", text, "last_counselor_msg_at")
