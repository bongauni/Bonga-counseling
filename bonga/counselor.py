"""Counselor side: onboarding, settings, counselees, accept and reject."""
from telegram.error import TelegramError

from . import common, config, ui
from .common import db
from .texts import COUNSELOR_MENU, SEXES, sex_of, t
from .user import valid_nickname

HELP = ("Accept or Reject new requests.\nMy Counselees: your open chats.\n"
        "Reply to a user's message to answer that user. Edit messages as usual.\n"
        "To delete for both sides, reply /del to your own message.\n"
        "Settings: topics, spots, availability, nickname.\nEnd Chat ends only the chat you have open.")


def threads_on(context):
    """Threaded mode is switched on for the whole bot in @BotFather."""
    return bool(getattr(context.bot.bot, "has_topics_enabled", False))


async def reply(update, text, **kw):
    await update.effective_message.reply_text(text, **kw)


async def ask(update, context, c, state):
    uid = c["user_id"]
    if state == "nickname":
        await reply(update, "Choose a nickname that users will see (2 to 20 letters or numbers).",
                    reply_markup=ui.ReplyKeyboardRemove())
    elif state == "sex":
        await reply(update, "What is your sex?", reply_markup=ui.choices(["Male", "Female"]))
    elif state in ("topics", "edit_topics"):
        chosen = await common.topic_ids(context, "counselor_topics", uid)
        await reply(update, "Select the topics you can help with, then tap Done.",
                    reply_markup=ui.topic_picker(await common.topics(context), chosen, "English"))
    else:
        nums = [(str(n), f"spots:{n}") for n in range(1, config.MAX_SPOTS + 1)]
        await reply(update, "How many users can you counsel at the same time?",
                    reply_markup=ui.inline(nums[:5], nums[5:]))


async def go(update, context, c, state):
    await db(context).update("counselors", {"state": state}, user_id=c["user_id"])
    if state:
        await ask(update, context, c, state)


async def finish_setup(update, context, c):
    await db(context).update("counselors", {"state": None}, user_id=c["user_id"])
    await reply(update, "You're set and available.", reply_markup=ui.menu(COUNSELOR_MENU))
    await common.notify_waitlist(context)


def needs_setup(c):
    return c.get("state") in ("nickname", "sex", "topics", "spots") or not c.get("nickname")


async def onboarding(update, context, c):
    text = (update.effective_message.text or "").strip()
    state = c.get("state")
    if state in ("nickname", "edit_nickname"):
        if not valid_nickname(text):
            return await reply(update, "That nickname can't be used. Try another.")
        if not await common.claim_nickname(context, "counselors", c["user_id"], " ".join(text.split())):
            return await reply(update, "That nickname is taken. Try another.")
        if state == "edit_nickname":
            await go(update, context, c, None)
            return await reply(update, "Nickname saved.", reply_markup=ui.menu(COUNSELOR_MENU))
        await go(update, context, c, "topics" if c.get("sex") else "sex")
    elif state == "sex":
        if not sex_of(text):
            return await ask(update, context, c, "sex")
        await db(context).update("counselors", {"sex": sex_of(text)}, user_id=c["user_id"])
        await go(update, context, c, "topics")
    elif state in ("topics", "spots"):
        await ask(update, context, c, state)
    else:
        await go(update, context, c, "nickname")


async def settings(update, context, c):
    away = c["status"] == "away"
    await reply(update, f"Nickname: {c['nickname']}\nSex: {SEXES.get(c['sex'], ('Not set',))[0]}\n"
                        f"Spots: {c['spot_limit']}\nStatus: {'Away' if away else 'Available'}",
                reply_markup=ui.inline(
                    [("Topics", "set:topics"), ("Spots", "set:spots")],
                    [("Nickname", "set:nickname")],
                    [("Set Available", "avail:available", "success") if away else ("Set Away", "avail:away")]))


async def current_session(msg, context, c):
    """The chat this message belongs to: the thread it is in, else the selected chat."""
    if threads_on(context):
        thread = msg.message_thread_id
        return await db(context).one("sessions", counselor_id=c["user_id"], thread_id=thread) if thread else None
    sid = c.get("active_session_id")
    return await db(context).one("sessions", id=sid, status="active") if sid else None


async def counselees(update, context, c):
    rows = await db(context).select("sessions", {"counselor_id": c["user_id"], "status": "active"}, order="id")
    pending = await db(context).select("sessions", {"counselor_id": c["user_id"], "status": "pending"})
    head = f"Open chats: {len(rows)} of {c['spot_limit']}. Waiting requests: {len(pending)}."
    if not rows:
        return await reply(update, head)
    if threads_on(context):
        names = "\n".join([await common.chat_name(context, r) for r in rows])
        return await reply(update, f"{head}\nOpen a user's thread to chat:\n{names}")
    buttons = []
    for r in rows:
        name = await common.chat_name(context, r)
        on = r["id"] == c.get("active_session_id")
        buttons.append([(f"✓ {name}" if on else name, f"switch:{r['id']}", "success" if on else None)])
    await reply(update, head + "\nChoose who to chat with, or just reply to their message.", reply_markup=ui.inline(*buttons))


async def handle(update, context, c, action):
    session = await current_session(update.effective_message, context, c)
    name = await common.chat_name(context, session) if session else None
    no_chat = "Open a user's thread first." if threads_on(context) else "Choose a chat in My Counselees first."
    if action == "counselees":
        await counselees(update, context, c)
    elif action == "settings":
        await settings(update, context, c)
    elif action == "help":
        await reply(update, HELP, reply_markup=ui.menu(COUNSELOR_MENU))
    elif action in ("history", "end", "report"):
        if not session or (action != "history" and session["status"] != "active"):
            return await reply(update, no_chat)
        if action == "history":
            await reply(update, await common.history_text(
                context, user_id=session["user_id"], counselor_id=c["user_id"]) or t("no_history"))
        elif action == "end":
            await reply(update, f"End your chat with {name}?", reply_markup=ui.inline(
                [("End Chat", f"end:{session['id']}", "danger"), ("Keep Chatting", "keep")]))
        else:
            await reply(update, f"Report your chat with {name}?", reply_markup=ui.inline(
                [("Send Report", f"report:{session['id']}", "danger")]))
    else:
        await reply(update, "Choose an option.", reply_markup=ui.menu(COUNSELOR_MENU))


async def accept(update, context, c, sid):
    query = update.callback_query
    res = await db(context).rpc("accept_request", p_session=sid, p_counselor=c["user_id"])
    if res["result"] == "full":
        return await query.message.reply_text("Your spots are full. End a chat or raise your spots, then accept.")
    if res["result"] != "accepted":
        mine = await db(context).one("sessions", id=sid)
        if mine and mine["status"] == "active" and mine["counselor_id"] == c["user_id"]:
            return  # a second tap on the same Accept button
        context.bot.screens.drop(context.bot, c["user_id"], [query.message.message_id])
        return await ui.send(context.bot, c["user_id"], t("gone"))

    uid = res["user_id"]
    user_name = await common.nickname(context, "users", uid)
    context.bot.screens.drop(context.bot, c["user_id"], [query.message.message_id])
    thread = None
    if threads_on(context):
        try:
            topic = await context.bot.create_forum_topic(int(c["user_id"]), user_name)
            thread = topic.message_thread_id
            await db(context).update("sessions", {"thread_id": thread}, id=sid)
        except TelegramError as e:
            ui.log.error("Could not create thread: %s", e)
            await common.alert_admins(context, "Creating a chat thread failed. Turn off Threaded Mode in "
                                               "@BotFather and restart the bot.")
    fresh = await db(context).one("counselors", user_id=c["user_id"])
    note = f"Chat started with {user_name}."
    if not threads_on(context) and fresh.get("active_session_id") != sid:
        note += " You are still in your previous chat. Switch in My Counselees."
    await ui.send(context.bot, c["user_id"], note, message_thread_id=thread)

    lang = await common.lang_of(context, uid)
    await ui.send(context.bot, uid, t("accepted", lang, name=c["nickname"]))
    for other in res["taken"]:
        await common.retire_card(context, other, f"{user_name}'s request is no longer available.")
    for other in res["full"]:
        other_name = await common.nickname(context, "users", other["user_id"])
        await common.retire_card(context, other, f"{other_name}'s request closed because your spots are full.")
        await ui.send(context.bot, other["user_id"],
                      t("request_full", await common.lang_of(context, other["user_id"]), name=c["nickname"]))


async def reject(update, context, c, sid):
    res = await db(context).rpc("close_request", p_session=sid, p_actor=c["user_id"], p_status="rejected")
    context.bot.screens.drop(context.bot, c["user_id"], [update.callback_query.message.message_id])
    if res["result"] != "ok":
        return await ui.send(context.bot, c["user_id"], t("gone"))
    uid = res["session"]["user_id"]
    await ui.send(context.bot, c["user_id"], "Request declined.")
    await ui.send(context.bot, uid, t("rejected", await common.lang_of(context, uid), name=c["nickname"]))
