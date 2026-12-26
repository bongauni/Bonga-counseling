"""Admin panel."""
import asyncio
import re


from . import clean, common, ui
from .common import db
from .texts import ADMIN_MENU, t

PROMPTS = {"add": "Send the new counselor's @username.", "reset": "Send the numeric Telegram ID of the user to reset.",
           "broadcast": "Send the text to broadcast to all users, or /cancel."}


async def reply(update, text, **kw):
    await update.effective_message.reply_text(text, reply_markup=kw.get("reply_markup", ui.menu(ADMIN_MENU)))


async def handle(update, context, action):
    store = db(context)
    context.user_data.pop("admin", None)
    if action in PROMPTS:
        context.user_data["admin"] = action
        await reply(update, PROMPTS[action])
    elif action == "stats":
        users = await store.select("users")
        counselors = await store.select("counselors")
        active = await store.select("sessions", {"status": "active"})
        pending = await store.select("sessions", {"status": "pending"})
        # Supabase returns at most 1,000 rows per query by default
        await reply(update, f"Users: {len(users)}\nCounselors: {len(counselors)}\n"
                            f"Open chats: {len(active)}\nWaiting requests: {len(pending)}")
    elif action in ("list", "remove"):
        counselors = await store.select("counselors", order="nickname")
        invites = await store.select("counselor_invites")
        if not counselors and not invites:
            return await reply(update, "No counselors yet.")
        lines, buttons = [], []
        for c in counselors:
            name = c.get("nickname") or f"ID {c['user_id']}"
            free = await store.rpc("free_spots", p_counselor=c["user_id"])
            state = "Away" if c["status"] == "away" else "Full" if free <= 0 else "Open"
            lines.append(f"{name} (ID {c['user_id']}) | {c.get('sex') or 'sex not set'} | {state} | "
                         f"{c['spot_limit'] - free}/{c['spot_limit']}")
            buttons.append([(f"Remove {name}", f"rm:{c['user_id']}", "danger")])
        for i in invites:
            lines.append(f"@{i['username']} | {i['sex']} | waiting for /start")
            buttons.append([(f"Cancel invite @{i['username']}", f"rminv:{i['username']}", "danger")])
        if action == "list":
            await reply(update, "\n".join(lines))
        else:
            await reply(update, "Choose who to remove. This cannot be undone.", reply_markup=ui.inline(*buttons))
    else:
        await reply(update, "Admin panel.")


async def text_input(update, context):
    """The typed answer to one of PROMPTS, or the invite's sex."""
    step, text, store = context.user_data.get("admin"), (update.effective_message.text or "").strip(), db(context)
    if step == "add":
        if not re.fullmatch(r"@?[A-Za-z][A-Za-z0-9_]{3,31}", text):
            return await reply(update, "Send it like @username.")
        context.user_data.update(admin="add_sex", invite=text.lstrip("@").lower())
        return await reply(update, "Counselor's sex?", reply_markup=ui.choices(["Male", "Female"]))
    if step == "add_sex":
        if text not in ("Male", "Female"):
            return await reply(update, "Choose Male or Female.", reply_markup=ui.choices(["Male", "Female"]))
        await store.upsert("counselor_invites", {"username": context.user_data["invite"], "sex": text.lower()})
        context.user_data.pop("admin")
        return await reply(update, f"@{context.user_data['invite']} invited. Ask them to send /start.")
    if step == "reset":
        if not text.isdigit():
            return await reply(update, "Send a numeric ID.")
        context.user_data.pop("admin")
        res = await store.rpc("reset_user", p_user=text)
        if res["result"] != "ok":
            return await reply(update, "User not found.")
        for row in res["counselors"]:
            await ui.send(context.bot, row["counselor_id"], "A user's data was reset. That chat or request is closed.")
        return await reply(update, "User data deleted.")
    if step == "broadcast":
        context.user_data.pop("admin")
        sent = failed = 0
        for user in await store.select("users"):
            with clean.permanent():
                delivered = await ui.send(context.bot, user["user_id"], text)
            sent, failed = sent + bool(delivered), failed + (not delivered)
            await asyncio.sleep(0.05)  # stay under Telegram's rate limit
        return await reply(update, f"Broadcast finished. Sent: {sent}. Failed: {failed}.")


async def callback(update, context, verb, arg):
    query, store = update.callback_query, db(context)
    if verb == "rminv":
        await store.delete("counselor_invites", username=arg)
        return await query.edit_message_text(f"Invite for @{arg} cancelled.")
    name = await remove_counselor(context, arg)
    await query.edit_message_text(f"{name} removed.")


async def remove_counselor(context, uid):
    """Ends their chats, tells the users, and returns the counselor's name."""
    name = await common.nickname(context, "counselors", uid)
    res = await db(context).rpc("remove_counselor", p_counselor=uid)
    for row in res["active"]:
        await common.keep_notice(context, row["user_id"],
                      t("ended", await common.lang_of(context, row["user_id"]), name=name))
    for row in res["pending"]:
        await ui.send(context.bot, row["user_id"],
                      t("rejected", await common.lang_of(context, row["user_id"]), name=name))
    return name
