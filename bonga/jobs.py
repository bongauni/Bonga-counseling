"""Timed notifications."""
from . import common, config, ui
from .texts import t
from .common import db


async def sweep(context):
    for s in await db(context).rpc("expire_requests"):
        await common.retire_card(context, s, "This request has expired.")
        name = await common.nickname(context, "counselors", s["counselor_id"])
        lang = await common.lang_of(context, s["user_id"])
        await ui.send(context.bot, s["user_id"], t("expired", lang, name=name))
    for s in await db(context).rpc("due_reminders", p_hours=config.REMINDER_HOURS):
        await ui.send(context.bot, s["counselor_id"], "A message is waiting for your reply. See My Counselees.")
