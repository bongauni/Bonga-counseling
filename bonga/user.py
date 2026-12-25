"""Counselee side: onboarding, finding a counselor, requests."""
import re

from . import clean, common, config, settings, ui
from .common import db
from .texts import LANGUAGES, SEXES, USER_MENU, action_of, idx, label, sex_of, t


def valid_nickname(name):
    return bool(re.fullmatch(r"[\w ]{2,20}", name)) and not action_of(name) and not name.isdigit()


async def start(update, context, user):
    uid = str(update.effective_user.id)
    if user and user.get("nickname") and not user.get("state"):
        lang = user.get("language") or "English"
        await update.effective_message.reply_text(t("menu", lang), reply_markup=ui.menu(USER_MENU, lang))
        return
    await db(context).upsert("users", {"user_id": uid, "state": "language"})
    await update.effective_message.reply_text(t("welcome"), reply_markup=ui.choices(LANGUAGES))


async def ask_topics(update, context, uid, lang):
    markup = ui.topic_picker(await common.topics(context), await common.topic_ids(context, "user_topics", uid), lang)
    await update.effective_message.reply_text(t("ask_topics", lang), reply_markup=markup)


async def onboarding(update, context, user):
    uid, msg = user["user_id"], update.effective_message
    text, state, lang = (msg.text or "").strip(), user["state"], user.get("language") or "English"
    if state == "language":
        if text not in LANGUAGES:
            return await msg.reply_text(t("welcome"), reply_markup=ui.choices(LANGUAGES))
        await db(context).update("users", {"language": text, "state": "nickname"}, user_id=uid)
        await msg.reply_text(t("ask_nickname", text), reply_markup=ui.ReplyKeyboardRemove())
    elif state == "nickname":
        if not valid_nickname(text):
            return await msg.reply_text(t("bad_nickname", lang))
        # Existing users already have a sex on file
        next_state = "topics" if user.get("sex") else "sex"
        if not await common.claim_nickname(context, "users", uid, " ".join(text.split()), state=next_state):
            return await msg.reply_text(t("nickname_taken", lang))
        if next_state == "topics":
            return await ask_topics(update, context, uid, lang)
        await msg.reply_text(t("ask_sex", lang), reply_markup=ui.choices([v[idx(lang)] for v in SEXES.values()]))
    elif state == "sex":
        sex = sex_of(text)
        if not sex:
            return await msg.reply_text(t("ask_sex", lang),
                                        reply_markup=ui.choices([v[idx(lang)] for v in SEXES.values()]))
        await db(context).update("users", {"sex": sex, "state": "topics"}, user_id=uid)
        await ask_topics(update, context, uid, lang)
    else:
        await ask_topics(update, context, uid, lang)


async def show_counselors(update, context, uid, lang):
    found = await db(context).rpc("list_counselors", p_user=uid)
    if not found:
        await update.effective_message.reply_text(
            t("none", lang), reply_markup=ui.inline([(t("notify_me", lang), "wait", "primary")]))
        return
    labels = [ui.spot_text(c["nickname"], c["free"], lang) for c in found]
    await update.effective_message.reply_text(t("pick", lang), reply_markup=ui.choices(labels + [label("back", lang)]))


async def request_counselor(update, context, user, name):
    uid, lang = user["user_id"], user.get("language") or "English"
    reply = update.effective_message.reply_text
    found = await db(context).rpc("list_counselors", p_user=uid)
    target = next((c for c in found if c["nickname"] == name), None)
    if not target:
        await reply(t("unavailable_counselor", lang))
        return await show_counselors(update, context, uid, lang)
    res = await db(context).rpc("create_request", p_user=uid, p_counselor=target["id"],
                                p_hours=config.REQUEST_HOURS, p_max=config.MAX_PENDING)
    result = res["result"]
    if result != "sent":
        key = {"duplicate": "duplicate", "limit": "limit"}.get(result, "unavailable_counselor")
        return await reply(t(key, lang, max=config.MAX_PENDING), reply_markup=ui.menu(USER_MENU, lang))

    chosen = await common.topic_ids(context, "user_topics", uid)
    c = await db(context).one("counselors", user_id=target["id"])
    clg = common.clang(c)
    names = ", ".join(tp["am" if clg == "Amharic" else "en"] for tp in await common.topics(context) if tp["id"] in chosen)
    sid = res["session_id"]
    card = await ui.send(
        context.bot, target["id"],
        t("c_card", clg, name=user["nickname"], sex=SEXES[user["sex"]][idx(clg)], language=lang, topics=names),
        reply_markup=ui.inline([(t("c_accept", clg), f"acc:{sid}", "success"),
                                (t("c_reject", clg), f"rej:{sid}", "danger")]),
        disable_notification=c.get("notify_requests") is False)
    if not card:
        await db(context).rpc("close_request", p_session=sid, p_actor=uid, p_status="cancelled")
        return await reply(t("unavailable_counselor", lang), reply_markup=ui.menu(USER_MENU, lang))
    await db(context).update("sessions", {"request_msg_id": card.message_id}, id=sid)
    # Another counselor may have accepted while the card was being sent: take its buttons away
    if (await db(context).one("sessions", id=sid))["status"] != "pending":
        context.bot.screens.drop(context.bot, target["id"], [card.message_id])
    await reply(t("sent", lang, name=name), reply_markup=ui.menu(USER_MENU, lang))


async def handle(update, context, user, action):
    """A menu button pressed by a registered user."""
    uid, lang, msg = user["user_id"], user.get("language") or "English", update.effective_message
    store = db(context)
    session = await common.active_session(context, uid)
    partner = await common.nickname(context, "counselors", session["counselor_id"]) if session else None

    if action == "find":
        if session:
            await msg.reply_text(t("in_chat", lang, name=partner), reply_markup=ui.inline(
                [(t("yes_end", lang), f"endfind:{session['id']}", "danger")], [(t("keep", lang), "keep")]))
        else:
            await show_counselors(update, context, uid, lang)
    elif action == "requests":
        pending = await store.select("sessions", {"user_id": uid, "status": "pending"}, order="id")
        if not pending:
            return await msg.reply_text(t("no_requests", lang))
        rows = [[(t("cancel", lang, name=await common.nickname(context, "counselors", p["counselor_id"])),
                  f"cancel:{p['id']}", "danger")] for p in pending]
        await msg.reply_text(label("requests", lang), reply_markup=ui.inline(*rows))
    elif action == "end":
        if not session:
            return await msg.reply_text(t("not_connected", lang))
        await msg.reply_text(t("confirm_end", lang, name=partner), reply_markup=ui.inline(
            [(t("yes_end", lang), f"end:{session['id']}", "danger"), (t("keep", lang), "keep")]))
    elif action == "history":
        await msg.reply_text(await common.history_text(context, user_id=uid) or t("no_history", lang))
    elif action == "settings":
        await settings.show(update, context, user, False)
    elif action == "topics":
        await ask_topics(update, context, uid, lang)
        await store.update("users", {"state": "topics"}, user_id=uid)
    elif action == "report":
        if not session:
            return await msg.reply_text(t("not_connected", lang))
        await msg.reply_text(t("confirm_report", lang), reply_markup=ui.inline(
            [(t("yes_report", lang), f"report:{session['id']}", "danger")]))
    elif action == "urgent":
        with clean.permanent():
            await msg.reply_text(t("urgent", lang))
        await common.alert_admins(context, f"URGENT: {user['nickname']} (ID {uid}) asked for urgent help.")
    elif action == "help":
        await msg.reply_text(t("help", lang), reply_markup=ui.menu(USER_MENU, lang))
    else:
        await msg.reply_text(t("menu", lang), reply_markup=ui.menu(USER_MENU, lang))
