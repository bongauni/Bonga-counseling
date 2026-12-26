"""Decides who sent an update and where it goes. All lasting state is in the database."""
import asyncio

from . import admin, common, config, counselor, relay, reports, settings, ui, user
from .common import db
from .texts import ADMIN_MENU, USER_MENU, action_of, t

ADMIN_ACTIONS = {"stats", "list", "add", "remove", "reset", "broadcast", "reports", "mode", "close"}
REVIEW = ("rres", "rrm", "rblk", "unblk")


async def is_blocked(context, uid):
    return uid not in config.admin_ids() and bool(await db(context).one("blocked", user_id=uid))


async def toggle_counselor_mode(update, context, uid):
    """Lets an admin act as a counselor, for testing or to help out."""
    store = db(context)
    context.user_data.pop("admin", None)
    row = await store.one("counselors", user_id=uid)
    say = update.effective_message.reply_text

    if row and row.get("state") != "off":  # turn off
        if await store.one("sessions", counselor_id=uid, status="active"):
            return await say("End your open chats first, then turn Counselor Mode off.")
        for p in await store.select("sessions", {"counselor_id": uid, "status": "pending"}):
            await store.rpc("close_request", p_session=p["id"], p_actor=uid, p_status="rejected")
            lang = await common.lang_of(context, p["user_id"])
            await ui.send(context.bot, p["user_id"], t("rejected", lang, name=row.get("nickname") or "Counselor"))
        await store.update("counselors", {"state": "off", "status": "away"}, user_id=uid)
        return await say("Counselor Mode is off.", reply_markup=ui.menu(ADMIN_MENU))

    if row:
        await store.update("counselors", {"state": None, "status": "available"}, user_id=uid)
    else:
        await store.insert("counselors", {"user_id": uid, "state": "nickname"})
    await say("Counselor Mode is on. Send /admin, then Counselor Mode, to turn it off.")
    c = await store.one("counselors", user_id=uid)
    if not c.get("nickname"):
        return await counselor.go(update, context, c, "nickname")
    if not c.get("sex"):
        return await counselor.go(update, context, c, "sex")
    if not await common.topic_ids(context, "counselor_topics", uid):
        return await counselor.go(update, context, c, "topics")
    await say(t("c_ready", common.clang(c)), reply_markup=counselor.menu(c))
    await common.notify_waitlist(context)


async def claim_invite(context, tg_user):
    if not tg_user.username:
        return
    store, uid = db(context), str(tg_user.id)
    invite = await store.one("counselor_invites", username=tg_user.username.lower())
    if not invite:
        return
    if uid != config.super_admin_id() and not await store.one("counselors", user_id=uid):
        await store.insert("counselors", {"user_id": uid, "sex": invite["sex"], "state": "nickname"})
    await store.delete("counselor_invites", username=invite["username"])


def tidy_input(update, context):
    """Remove the command or button press that was just handled."""
    context.bot.screens.tidy(context.bot, update.effective_user.id, [update.message.message_id])


async def start(update, context):
    context.bot.screens.sweep(context.bot, update.effective_user.id)
    await show_start(update, context)
    tidy_input(update, context)


async def show_start(update, context):
    uid = str(update.effective_user.id)
    if await is_blocked(context, uid):
        return await update.message.reply_text(t("blocked", await common.lang_of(context, uid)))
    context.user_data.pop("admin", None)
    await claim_invite(context, update.effective_user)
    c = await common.counselor(context, uid)
    if c:
        if counselor.needs_setup(c):
            return await counselor.go(update, context, c, c.get("state") or "nickname")
        return await update.message.reply_text(t("c_menu", common.clang(c)), reply_markup=counselor.menu(c))
    if uid in config.admin_ids():
        return await update.message.reply_text("Admin panel.", reply_markup=ui.menu(ADMIN_MENU))
    await user.start(update, context, await db(context).one("users", user_id=uid))


async def admin_command(update, context):
    context.bot.screens.sweep(context.bot, update.effective_user.id)
    if str(update.effective_user.id) in config.admin_ids():
        await update.message.reply_text("Admin panel.", reply_markup=ui.menu(ADMIN_MENU))
    tidy_input(update, context)


async def cancel(update, context):
    context.user_data.pop("admin", None)
    await start(update, context)


async def message(update, context):
    context.bot.screens.sweep(context.bot, update.effective_user.id)
    if await route(update, context) != relay.CHAT:  # chat messages stay, even ones that failed to send
        tidy_input(update, context)


async def route(update, context):
    uid = str(update.effective_user.id)
    action = action_of((update.message.text or "").strip())
    is_admin = uid in config.admin_ids()
    if await is_blocked(context, uid):
        return await update.message.reply_text(t("blocked", await common.lang_of(context, uid)))

    if is_admin and action == "mode":
        return await toggle_counselor_mode(update, context, uid)
    if is_admin and action in ADMIN_ACTIONS:
        if action != "close":
            if action == "reports":
                context.user_data.pop("admin", None)
                return await reports.show(update, context, uid)
            return await admin.handle(update, context, action)
        context.user_data.pop("admin", None)
        return await show_start(update, context)
    if is_admin and context.user_data.get("admin"):
        return await admin.text_input(update, context)

    c = await common.counselor(context, uid)
    if c:
        if counselor.needs_setup(c) or (c.get("state") == "edit_nickname" and not action):
            return await counselor.onboarding(update, context, c)
        if c.get("state"):  # a menu button abandons an unfinished edit
            await db(context).update("counselors", {"state": None}, user_id=uid)
        if action:
            return await counselor.handle(update, context, c, action)
        return await relay.from_counselor(update, context, c)
    if is_admin:
        return await update.message.reply_text("Use /admin.", reply_markup=ui.menu(ADMIN_MENU))

    u = await db(context).one("users", user_id=uid)
    if not u or not u.get("nickname") or (u.get("state") and u["state"] not in ("topics", "edit_nickname")):
        if not u or not u.get("state"):
            return await user.start(update, context, u)
        return await user.onboarding(update, context, u)
    lang = u.get("language") or "English"
    if u.get("state") == "edit_nickname":
        name = " ".join((update.message.text or "").split())
        if not action:
            if not user.valid_nickname(name):
                return await update.message.reply_text(t("bad_nickname", lang))
            return await settings.rename_user(update, context, u, name)
        await db(context).update("users", {"state": None}, user_id=uid)
    if u.get("state") == "topics":
        if not action:
            return await user.onboarding(update, context, u)
        await db(context).update("users", {"state": None}, user_id=uid)
    if action == "back":
        return await update.message.reply_text(t("menu", lang), reply_markup=ui.menu(USER_MENU, lang))
    if action:
        return await user.handle(update, context, u, action)
    text = update.message.text or ""
    if " · " in text and not await common.active_session(context, uid):
        return await user.request_counselor(update, context, u, text.rsplit(" · ", 1)[0])
    return await relay.from_user(update, context, u)


async def toggle_topic(update, context, table, uid, topic_id, lang):
    chosen, topics = await asyncio.gather(common.topic_ids(context, table, uid), common.topics(context))
    # Show the tick first, then save. This person's next tap waits for the save.
    await update.callback_query.edit_message_reply_markup(ui.topic_picker(topics, chosen ^ {topic_id}, lang))
    if topic_id in chosen:
        await db(context).delete(table, user_id=uid, topic_id=topic_id)
    else:
        await db(context).insert(table, {"user_id": uid, "topic_id": topic_id})


async def callback(update, context):
    query = update.callback_query
    answered = asyncio.ensure_future(query.answer())  # stops the button's spinner while we work
    try:
        await handle_callback(update, context)
    finally:
        await answered


async def handle_callback(update, context):
    query = update.callback_query
    uid = str(update.effective_user.id)
    verb, _, arg = query.data.partition(":")
    tapped = query.message.message_id
    if verb in REVIEW:  # keep the other reports on screen
        if uid in config.admin_ids():
            await reports.decide(update, context, uid, verb, arg)
        return
    context.bot.screens.sweep(context.bot, uid, keep=tapped)
    if await is_blocked(context, uid):
        return

    def close():
        context.bot.screens.tidy(context.bot, uid, [tapped])
    if verb in ("rm", "rminv"):
        if uid in config.admin_ids():
            await admin.callback(update, context, verb, arg)
        return
    if verb == "keep":
        return close()

    c = await common.counselor(context, uid)
    u = None if c else await db(context).one("users", user_id=uid)
    if not c and not u:
        return
    row = c or u
    lang = row.get("language") or "English"

    if verb == "wipe":
        if c:
            return
        close()
        if arg == "yes":
            return await settings.delete_data(context, u)
        return await settings.ask_delete(update, context, u)

    if verb in ("tog", "lang", "set"):
        if c and counselor.needs_setup(c):
            return
        if verb == "tog":
            return await settings.toggle(update, context, row, bool(c), arg)
        close()
        if verb == "lang":
            return await settings.set_language(update, context, row, bool(c), arg)
        if arg == "language":
            return await settings.choose_language(update, context, row)
        if c:
            return await counselor.go(update, context, c, f"edit_{arg}")
        if arg == "topics":
            await user.ask_topics(update, context, uid, lang)
            await db(context).update("users", {"state": "topics"}, user_id=uid)
        elif arg == "nickname":
            await query.message.reply_text(t("ask_nickname", lang))
            await db(context).update("users", {"state": "edit_nickname"}, user_id=uid)
        return

    if verb in ("tp", "tpdone"):
        table = "counselor_topics" if c else "user_topics"
        state = (c or u).get("state")
        if state not in ("topics", "edit_topics"):
            return close()
        if verb == "tp":
            return await toggle_topic(update, context, table, uid, int(arg), lang)
        if not await common.topic_ids(context, table, uid):
            return await query.message.reply_text(t("need_topic", lang))
        close()
        if not c:
            await db(context).update("users", {"state": None, "registered": True}, user_id=uid)
            return await query.message.reply_text(t("ready", lang), reply_markup=ui.menu(USER_MENU, lang))
        if state == "topics":
            return await counselor.go(update, context, c, "spots")
        await db(context).update("counselors", {"state": None}, user_id=uid)
        await query.message.reply_text(t("c_topics_saved", lang), reply_markup=counselor.menu(c))
        return await common.notify_waitlist(context)

    if verb in ("end", "endfind"):
        s = await common.finish_chat(context, int(arg), uid)
        close()
        if s and verb == "endfind" and u:
            await user.show_counselors(update, context, uid, lang)
        return
    if verb in ("report", "rpick"):  # "report" is the button from the previous version
        close()
        return await reports.ask_reason(update, context, int(arg), lang)
    if verb == "rsn":
        return await reports.submit(update, context, uid, lang, arg)

    if c:
        if verb == "acc":
            await counselor.accept(update, context, c, int(arg))
        elif verb == "rej":
            await counselor.reject(update, context, c, int(arg))
        elif verb == "switch":
            s = await db(context).one("sessions", id=int(arg), counselor_id=uid, status="active")
            if not s:
                close()
                return await query.message.reply_text(t("c_ended_already", lang))
            await db(context).update("counselors", {"active_session_id": s["id"]}, user_id=uid)
            name = await common.chat_name(context, s)
            close()
            await query.message.reply_text(t("c_now", lang, name=name))
        elif verb == "avail" and arg in ("available", "away"):
            await db(context).update("counselors", {"status": arg}, user_id=uid)
            text, markup = settings.panel({**c, "status": arg}, True)
            await query.edit_message_text(text, reply_markup=markup)
            if arg == "available":
                await common.notify_waitlist(context)
        elif verb == "spots" and c.get("state") in ("spots", "edit_spots"):
            await db(context).update("counselors", {"spot_limit": int(arg)}, user_id=uid)
            await query.edit_message_text(f"{t('s_spots', lang)}: {arg}")
            if c["state"] == "spots":
                await counselor.finish_setup(update, context, c)
            else:
                await db(context).update("counselors", {"state": None}, user_id=uid)
                await common.notify_waitlist(context)
    else:
        if verb == "cancel":
            res = await db(context).rpc("close_request", p_session=int(arg), p_actor=uid, p_status="cancelled")
            if res["result"] != "ok":
                return await query.edit_message_text(t("gone", lang))
            await query.edit_message_text(t("cancelled", lang))
            await common.retire_card(context, res["session"], "c_taken", name=u["nickname"])
        elif verb == "wait":
            await db(context).upsert("waitlist", {"user_id": uid})
            if u.get("notify_alerts") is False:  # asking to be told turns alerts back on
                await db(context).update("users", {"notify_alerts": True}, user_id=uid)
            await query.edit_message_text(t("will_notify", lang))
            chosen = await common.topic_ids(context, "user_topics", uid)
            names = ", ".join(tp["en"] for tp in await common.topics(context) if tp["id"] in chosen)
            await common.alert_admins(context, f"A {u['sex']} user found no free counselor. Topics: {names}")
