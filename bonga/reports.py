"""Reporting a chat (both sides), and the admins' review of reports."""
from . import admin, clean, common, config, ui
from .common import db
from .texts import label, t

REASONS = {"h": "Harassment", "i": "Inappropriate content", "p": "Asked for personal details", "o": "Other"}


# ── Reporter
async def start(update, context, uid, is_counselor, lang):
    chats = await db(context).rpc("reportable", p_uid=uid, p_is_counselor=is_counselor)
    if not chats:
        return await update.effective_message.reply_text(t("r_none", lang))
    if len(chats) == 1:
        return await ask_reason(update, context, chats[0]["id"], lang, chats[0]["name"])
    rows = [[((c["name"] or "-") + (f" ({t('r_ended', lang)})" if c["ended"] else ""), f"rpick:{c['id']}")]
            for c in chats[:10]]
    await update.effective_message.reply_text(t("r_which", lang), reply_markup=ui.inline(*rows))


async def ask_reason(update, context, session_id, lang, name=None):
    rows = [[(t(f"r_{code}", lang), f"rsn:{session_id}:{code}", "danger")] for code in REASONS]
    rows.append([(label("back", lang), "keep")])
    await update.effective_message.reply_text(t("r_why", lang), reply_markup=ui.inline(*rows))


async def submit(update, context, uid, lang, arg):
    session_id, _, code = arg.partition(":")
    if code not in REASONS:
        return
    res = await db(context).rpc("file_report", p_session=int(session_id), p_reporter=uid, p_reason=REASONS[code])
    if res["result"] != "ok":
        key = "r_duplicate" if res["result"] == "duplicate" else "r_none"
        return await update.callback_query.edit_message_text(t(key, lang))
    report = res["report"]
    delivered = 0
    with clean.permanent():  # an admin alert stays in the chat
        for who in config.admin_ids() - {report["reported_id"]}:  # never to the person it is about
            delivered += bool(await ui.send(context.bot, who, describe(report), reply_markup=buttons(report)))
    await update.callback_query.edit_message_text(t("reported" if delivered else "r_saved", lang))


# ── Admins
def describe(r):
    reported_role = "counselor" if r["reporter_role"] == "user" else "user"
    return (f"Report #{r['id']}: {r.get('reason') or 'No reason'}\n"
            f"From {r['reporter_role']}: {r.get('reporter_name') or '-'} (ID {r['reporter_id']})\n"
            f"About {reported_role}: {r.get('reported_name') or '-'} (ID {r['reported_id']})")


def buttons(r):
    row = [("Resolve", f"rres:{r['id']}")]
    if r["reported_id"] not in config.admin_ids():
        if r["reporter_role"] == "user":
            row.append(("Remove Counselor", f"rrm:{r['id']}", "danger"))
        else:
            row.append(("Block User", f"rblk:{r['id']}", "danger"))
    return ui.inline(row)


async def show(update, context, uid):
    reply = update.effective_message.reply_text
    rows = await db(context).select("reports", {"status": "open"}, order="created_at", limit=50)
    mine = [r for r in rows if r["reported_id"] != uid and r["reported_id"]][:10]
    blocked = await db(context).select("blocked", order="created_at", limit=20)
    if not mine:
        await reply("No open reports for you to review.")
    for r in mine:
        await reply(describe(r), reply_markup=buttons(r))
    if blocked:
        await reply("Blocked users:", reply_markup=ui.inline(
            *[[(f"Unblock {await common.nickname(context, 'users', b['user_id'])} ({b['user_id']})",
                f"unblk:{b['user_id']}")] for b in blocked]))


async def close(context, report_id, admin_id):
    await db(context).update("reports", {"status": "resolved", "resolved_by": admin_id}, id=report_id)


async def decide(update, context, uid, verb, arg):
    query = update.callback_query
    if verb == "unblk":
        await db(context).delete("blocked", user_id=arg)
        return await query.edit_message_text(f"User {arg} unblocked.")
    r = await db(context).one("reports", id=int(arg))
    if not r or r["reported_id"] == uid:
        return
    if r["status"] != "open":
        return await query.edit_message_text(f"Report #{r['id']} was already resolved.")
    target, done = r["reported_id"], "resolved"
    if verb != "rres" and target in config.admin_ids():
        return
    if verb == "rrm":
        await admin.remove_counselor(context, target)
        done = "resolved, counselor removed"
    elif verb == "rblk":
        await block(context, target)
        done = "resolved, user blocked"
    await close(context, r["id"], uid)
    await query.edit_message_text(f"{describe(r)}\n\n{done.capitalize()}.")


async def block(context, user_id):
    res = await db(context).rpc("block_user", p_user=user_id)
    name = await common.nickname(context, "users", user_id)
    for s in res["active"]:
        c = await db(context).one("counselors", user_id=s["counselor_id"])
        await ui.send(context.bot, s["counselor_id"], t("ended", common.clang(c), name=name))
    for s in res["pending"]:
        await common.retire_card(context, s, "c_taken", name=name)
    await ui.send(context.bot, user_id, t("blocked", await common.lang_of(context, user_id)))
