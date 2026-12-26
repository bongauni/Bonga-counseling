"""One Settings screen for users and counselors: language, sound, alerts and profile."""
from telegram.error import TelegramError

from . import common, ui
from .common import db
from .texts import COUNSELOR_MENU, LANGUAGES, SEXES, USER_MENU, idx, label, t

TOGGLES = {"sound": "notify_sound", "requests": "notify_requests", "alerts": "notify_alerts"}


def panel(row, is_counselor):
    """(text, buttons) for this person, in their language."""
    lang = row.get("language") or "English"

    def switch(key, name):
        on = row.get(TOGGLES[key]) is not False
        return [(f"{t(name, lang)}: {t('on' if on else 'off', lang)}", f"tog:{key}", "success" if on else None)]

    text = t("s_title", lang, nickname=row.get("nickname") or "-")
    rows = [[(t("s_language", lang), "set:language")],
            [(t("s_nickname", lang), "set:nickname"), (label("topics", lang), "set:topics")],
            switch("sound", "s_sound")]
    if is_counselor:
        away = row.get("status") == "away"
        sex = SEXES.get(row.get("sex"), ("-", "-"))[idx(lang)]
        text += "\n" + t("s_counselor", lang, sex=sex, spots=row.get("spot_limit", 1),
                         status=t("away" if away else "available", lang))
        rows += [switch("requests", "s_requests"), switch("alerts", "s_reminders"),
                 [(t("s_spots", lang), "set:spots")],
                 [(t("set_available", lang), "avail:available", "success") if away
                  else (t("set_away", lang), "avail:away")]]
    else:
        rows.append(switch("alerts", "s_alerts"))
        rows.append([(t("d_button", lang), "wipe:ask", "danger")])
    return text, ui.inline(*rows)


async def show(update, context, row, is_counselor):
    text, markup = panel(row, is_counselor)
    await update.effective_message.reply_text(text, reply_markup=markup)


async def toggle(update, context, row, is_counselor, key):
    column = TOGGLES.get(key)
    if not column or (key == "requests" and not is_counselor):
        return
    table = "counselors" if is_counselor else "users"
    value = row.get(column) is False  # flip; a missing value counts as on
    await db(context).update(table, {column: value}, user_id=row["user_id"])
    text, markup = panel({**row, column: value}, is_counselor)
    await update.callback_query.edit_message_text(text, reply_markup=markup)


async def choose_language(update, context, row):
    await update.effective_message.reply_text(
        t("s_pick_language", row.get("language") or "English"),
        reply_markup=ui.inline([(name, f"lang:{name}") for name in LANGUAGES]))


async def set_language(update, context, row, is_counselor, lang):
    if lang not in LANGUAGES:
        return
    table = "counselors" if is_counselor else "users"
    await db(context).update(table, {"language": lang}, user_id=row["user_id"])
    menu = COUNSELOR_MENU if is_counselor else USER_MENU
    await ui.send(context.bot, row["user_id"], t("s_saved", lang), reply_markup=ui.menu(menu, lang))


async def rename_user(update, context, user, name):
    """A user changes nickname. Their current counselor is told, so nobody is mistaken for someone new."""
    uid, lang = user["user_id"], user.get("language") or "English"
    if not await common.claim_nickname(context, "users", uid, name, state=None):
        return await update.effective_message.reply_text(t("nickname_taken", lang))
    session = await common.active_session(context, uid)
    if session and name != user.get("nickname"):
        c = await db(context).one("counselors", user_id=session["counselor_id"])
        await common.keep_notice(context, c["user_id"],
                                 t("c_renamed", common.clang(c), old=user["nickname"], new=name),
                                 message_thread_id=session.get("thread_id"))
        if session.get("thread_id"):
            try:
                await context.bot.edit_forum_topic(int(c["user_id"]), session["thread_id"], name=name)
            except TelegramError as e:
                ui.log.warning("Could not rename thread: %s", e)
    await update.effective_message.reply_text(t("s_saved", lang), reply_markup=ui.menu(USER_MENU, lang))


async def ask_delete(update, context, user):
    lang = user.get("language") or "English"
    await update.effective_message.reply_text(t("d_confirm", lang), reply_markup=ui.inline(
        [(t("d_yes", lang), "wipe:yes", "danger")], [(t("d_no", lang), "keep")]))


async def delete_data(context, user):
    """A user erases themselves. Counselors are told first, so no chat or request is left hanging."""
    uid, lang, store = user["user_id"], user.get("language") or "English", db(context)
    for session in await store.select("sessions", {"user_id": uid, "status": "active"}):
        await common.finish_chat(context, session["id"], uid)
    for session in await store.select("sessions", {"user_id": uid, "status": "pending"}):
        res = await store.rpc("close_request", p_session=session["id"], p_actor=uid, p_status="cancelled")
        if res["result"] == "ok":
            await common.retire_card(context, res["session"], "c_taken", name=user.get("nickname") or "User")
    await store.rpc("reset_user", p_user=uid)
    await ui.send(context.bot, uid, t("d_done", lang), reply_markup=ui.ReplyKeyboardRemove())


async def tell_users_new_counselor_name(context, counselor, new_name):
    """Users in an open chat learn that the same counselor has a new name."""
    old = counselor.get("nickname")
    if not old or old == new_name:
        return
    for session in await db(context).select("sessions", {"counselor_id": counselor["user_id"], "status": "active"}):
        lang = await common.lang_of(context, session["user_id"])
        await common.keep_notice(context, session["user_id"], t("counselor_renamed", lang, old=old, new=new_name))
