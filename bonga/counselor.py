"""Counselor side: onboarding, settings, counselees, accept and reject."""
from telegram.error import TelegramError

from . import common, config, settings, ui
from .common import db
from .texts import COUNSELOR_MENU, SEXES, idx, sex_of, t
from .user import valid_nickname

def threads_on(context):
    """Threaded mode is switched on for the whole bot in @BotFather."""
    return bool(getattr(context.bot.bot, "has_topics_enabled", False))


async def reply(update, text, **kw):
    await update.effective_message.reply_text(text, **kw)


async def ask(update, context, c, state):
    uid, lang = c["user_id"], common.clang(c)
    if state in ("nickname", "edit_nickname"):
        await reply(update, t("c_nickname", lang), reply_markup=ui.ReplyKeyboardRemove())
    elif state == "sex":
        await reply(update, t("c_sex", lang), reply_markup=ui.choices([v[idx(lang)] for v in SEXES.values()]))
    elif state in ("topics", "edit_topics"):
        chosen = await common.topic_ids(context, "counselor_topics", uid)
        await reply(update, t("c_topics", lang),
                    reply_markup=ui.topic_picker(await common.topics(context), chosen, lang))
    else:
        nums = [(str(n), f"spots:{n}") for n in range(1, config.MAX_SPOTS + 1)]
        await reply(update, t("c_spots", lang), reply_markup=ui.inline(nums[:5], nums[5:]))


async def go(update, context, c, state):
    await db(context).update("counselors", {"state": state}, user_id=c["user_id"])
    if state:
        await ask(update, context, c, state)


def menu(c):
    return ui.menu(COUNSELOR_MENU, common.clang(c))


async def finish_setup(update, context, c):
    await db(context).update("counselors", {"state": None}, user_id=c["user_id"])
    await reply(update, t("c_ready", common.clang(c)), reply_markup=menu(c))
    await common.notify_waitlist(context)


def needs_setup(c):
    return c.get("state") in ("nickname", "sex", "topics", "spots") or not c.get("nickname")


async def onboarding(update, context, c):
    text, lang = (update.effective_message.text or "").strip(), common.clang(c)
    state = c.get("state")
    if state in ("nickname", "edit_nickname"):
        if not valid_nickname(text):
            return await reply(update, t("c_bad_nickname", lang))
        if not await common.claim_nickname(context, "counselors", c["user_id"], " ".join(text.split())):
            return await reply(update, t("nickname_taken", lang))
        if state == "edit_nickname":
            await go(update, context, c, None)
            return await reply(update, t("s_saved", lang), reply_markup=menu(c))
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
    lang = common.clang(c)
    head = t("c_counts", lang, open=len(rows), limit=c["spot_limit"], waiting=len(pending))
    if not rows:
        return await reply(update, head)
    if threads_on(context):
        names = "\n".join([await common.chat_name(context, r) for r in rows])
        return await reply(update, f"{head}\n{t('c_open_thread', lang)}\n{names}")
    buttons = []
    for r in rows:
        name = await common.chat_name(context, r)
        on = r["id"] == c.get("active_session_id")
        buttons.append([(f"✓ {name}" if on else name, f"switch:{r['id']}", "success" if on else None)])
    await reply(update, f"{head}\n{t('c_choose', lang)}", reply_markup=ui.inline(*buttons))


async def handle(update, context, c, action):
    session = await current_session(update.effective_message, context, c)
    name = await common.chat_name(context, session) if session else None
    lang = common.clang(c)
    no_chat = t("c_no_thread" if threads_on(context) else "c_no_chat", lang)
    if action == "counselees":
        await counselees(update, context, c)
    elif action in ("settings", "topics"):
        await settings.show(update, context, c, True)
    elif action == "help":
        await reply(update, t("c_help", lang), reply_markup=menu(c))
    elif action in ("history", "end", "report"):
        if not session or (action != "history" and session["status"] != "active"):
            return await reply(update, no_chat)
        if action == "history":
            await reply(update, await common.history_text(
                context, user_id=session["user_id"], counselor_id=c["user_id"]) or t("no_history", lang))
        elif action == "end":
            await reply(update, t("confirm_end", lang, name=name), reply_markup=ui.inline(
                [(t("yes_end", lang), f"end:{session['id']}", "danger"), (t("keep", lang), "keep")]))
        else:
            await reply(update, t("c_confirm_report", lang, name=name), reply_markup=ui.inline(
                [(t("yes_report", lang), f"report:{session['id']}", "danger")]))
    else:
        await reply(update, t("c_menu", lang), reply_markup=menu(c))


async def accept(update, context, c, sid):
    query = update.callback_query
    res = await db(context).rpc("accept_request", p_session=sid, p_counselor=c["user_id"])
    if res["result"] == "full":
        return await query.message.reply_text(t("c_full", common.clang(c)))
    if res["result"] != "accepted":
        mine = await db(context).one("sessions", id=sid)
        if mine and mine["status"] == "active" and mine["counselor_id"] == c["user_id"]:
            return  # a second tap on the same Accept button
        context.bot.screens.drop(context.bot, c["user_id"], [query.message.message_id])
        return await ui.send(context.bot, c["user_id"], t("gone", common.clang(c)))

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
    clg = common.clang(c)
    note = t("c_started", clg, name=user_name)
    if not threads_on(context) and fresh.get("active_session_id") != sid:
        note += " " + t("c_previous", clg)
    await ui.send(context.bot, c["user_id"], note, message_thread_id=thread)

    lang = await common.lang_of(context, uid)
    await ui.send(context.bot, uid, t("accepted", lang, name=c["nickname"]))
    for other in res["taken"]:
        await common.retire_card(context, other, "c_taken", name=user_name)
    for other in res["full"]:
        other_name = await common.nickname(context, "users", other["user_id"])
        await common.retire_card(context, other, "c_closed_full", name=other_name)
        await ui.send(context.bot, other["user_id"],
                      t("request_full", await common.lang_of(context, other["user_id"]), name=c["nickname"]))


async def reject(update, context, c, sid):
    res = await db(context).rpc("close_request", p_session=sid, p_actor=c["user_id"], p_status="rejected")
    context.bot.screens.drop(context.bot, c["user_id"], [update.callback_query.message.message_id])
    if res["result"] != "ok":
        return await ui.send(context.bot, c["user_id"], t("gone", common.clang(c)))
    uid = res["session"]["user_id"]
    await ui.send(context.bot, c["user_id"], t("c_declined", common.clang(c)))
    await ui.send(context.bot, uid, t("rejected", await common.lang_of(context, uid), name=c["nickname"]))
