"""Timed notifications."""
from . import common, config, ui
from .texts import t
from .common import db


async def sweep(context):
    for s in await db(context).rpc("expire_requests"):
        await common.retire_card(context, s, "c_expired")
        name = await common.nickname(context, "counselors", s["counselor_id"])
        lang = await common.lang_of(context, s["user_id"])
        await ui.send(context.bot, s["user_id"], t("expired", lang, name=name))
    for s in await db(context).rpc("due_reminders", p_hours=config.REMINDER_HOURS):
        c = await db(context).one("counselors", user_id=s["counselor_id"])
        if c and c.get("notify_alerts") is not False:
            await ui.send(context.bot, c["user_id"], t("c_reminder", common.clang(c)))
    await db(context).rpc("purge_wiped")  # bare records of deleted accounts, after 48 hours
