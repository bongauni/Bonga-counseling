"""Lookups and notifications shared by the handlers."""
import asyncio

from telegram.error import TelegramError

from . import clean, config, ui
from .texts import t


def db(context):
    return context.application.bot_data["db"]


async def counselor(context, uid):
    row = await db(context).one("counselors", user_id=uid)
    return None if row and row.get("state") == "off" else row  # "off": an admin's mode is switched off


async def active_session(context, user_id):
    return await db(context).one("sessions", user_id=user_id, status="active")


async def nickname(context, table, uid):
    row = await db(context).one(table, user_id=uid)
    return (row or {}).get("nickname") or ("Counselor" if table == "counselors" else "User")


async def chat_name(context, session):
    return await nickname(context, "users", session["user_id"])


async def claim_nickname(context, table, uid, name, **values):
    """Save a nickname. False if someone else has it; the database decides, so two can't both win."""
    try:
        await db(context).update(table, {"nickname": name, **values}, user_id=uid)
    except Exception as e:
        if "nickname_taken" in str(e) or "counselor_nickname_unique" in str(e):
            return False
        raise
    return True


def clang(c):
    """A counselor's language."""
    return (c or {}).get("language") or "English"


async def lang_of(context, uid):
    return (await db(context).one("users", user_id=uid) or {}).get("language") or "English"


async def topic_ids(context, table, uid):
    return {r["topic_id"] for r in await db(context).select(table, {"user_id": uid})}


async def topics(context):
    return await db(context).select("topics", order="id")


async def keep_notice(context, chat_id, text, **kw):
    """A notice that explains the conversation (start, end, new name). It is never cleaned up."""
    with clean.permanent():
        return await ui.send(context.bot, chat_id, text, **kw)


async def alert_admins(context, text):
    with clean.permanent():
        for admin in config.admin_ids():
            await ui.send(context.bot, admin, text)


async def retire_card(context, session, key, **kw):
    """Remove the request card and tell the counselor why."""
    if session.get("request_msg_id"):
        context.bot.screens.drop(context.bot, session["counselor_id"], [session["request_msg_id"]])
    c = await db(context).one("counselors", user_id=session["counselor_id"])
    await ui.send(context.bot, session["counselor_id"], t(key, clang(c), **kw))


async def notify_waitlist(context):
    store = db(context)
    lock = context.application.bot_data.setdefault("waitlist_lock", asyncio.Lock())
    async with lock:  # two chats ending together must not notify twice
        await _notify_waiting(context, store)


async def _notify_waiting(context, store):
    for row in await store.select("waitlist", order="created_at"):
        uid = row["user_id"]
        user = await store.one("users", user_id=uid)
        if user and user.get("notify_alerts") is False:
            continue  # they stay on the list until alerts are back on
        if await store.rpc("list_counselors", p_user=uid):
            await ui.send(context.bot, uid, t("spot_open", await lang_of(context, uid)))
            await store.delete("waitlist", user_id=uid)


async def finish_chat(context, session_id, actor):
    """End a chat and tell both sides. Returns the session, or None if it was already over."""
    res = await db(context).rpc("end_session", p_session=session_id, p_actor=actor)
    if res["result"] != "ok":
        return None
    s = res["session"]
    lang = await lang_of(context, s["user_id"])
    user_name = await chat_name(context, s)
    await keep_notice(context, s["user_id"],
                  t("ended", lang, name=await nickname(context, "counselors", s["counselor_id"])))
    thread = s.get("thread_id")
    c = await db(context).one("counselors", user_id=s["counselor_id"])
    await keep_notice(context, s["counselor_id"], t("ended", clang(c), name=user_name), message_thread_id=thread)
    if thread:
        try:
            await context.bot.edit_forum_topic(int(s["counselor_id"]), thread, name=f"{user_name} (ended)")
        except TelegramError as e:
            ui.log.warning("Could not rename thread: %s", e)
    await notify_waitlist(context)
    return s


async def history_text(context, **where):
    rows = await db(context).select("messages", where, order="ts", desc=True, limit=config.HISTORY_LIMIT)
    lines = [f"[{str(r['ts'])[:16].replace('T', ' ')}] {r['role']}: {r['text']}" for r in reversed(rows)]
    return "\n".join(lines)[-4000:]
