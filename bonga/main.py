import logging
import os

from aiohttp import web
from telegram import BotCommand, MenuButtonCommands, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, MessageHandler, filters

from . import jobs, router, ui
from .db import SupabaseDB
from .texts import t


async def health_server():
    app = web.Application()

    async def handler(request):
        return web.Response(text="Bot is alive")

    app.router.add_get("/", handler)
    app.router.add_get("/health", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.environ.get("PORT", 8080))).start()


async def post_init(app):
    await health_server()
    await app.bot.set_my_commands([BotCommand("start", "Start"), BotCommand("menu", "Show buttons"),
                                   BotCommand("cancel", "Cancel")])
    await app.bot.set_chat_menu_button(menu_button=MenuButtonCommands())


async def on_error(update, context):
    ui.log.error("Update failed", exc_info=context.error)
    if isinstance(update, Update) and update.effective_chat:
        await ui.send(context.bot, update.effective_chat.id, t("error"))


def main():
    logging.basicConfig(format="%(asctime)s %(name)s %(levelname)s %(message)s", level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # request URLs contain the bot token
    app = Application.builder().token(os.environ["BOT_TOKEN"]).post_init(post_init).build()
    app.bot_data["db"] = SupabaseDB()
    private = filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE
    app.add_handler(CommandHandler(["start", "menu"], router.start, filters=private))
    app.add_handler(CommandHandler("cancel", router.cancel, filters=private))
    app.add_handler(CommandHandler("admin", router.admin_command, filters=private))
    app.add_handler(CallbackQueryHandler(router.callback))
    app.add_handler(MessageHandler(private & ~filters.COMMAND & ~filters.StatusUpdate.ALL, router.message))
    app.add_error_handler(on_error)
    app.job_queue.run_repeating(jobs.sweep, interval=300, first=30)
    app.run_polling(allowed_updates=Update.ALL_TYPES)
