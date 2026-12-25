"""Keeps the chat for conversation: menus, notices and button presses are removed once used.

Kept: chat messages, request cards until answered, urgent-help text, admin alerts, broadcasts, and the one
message that carries the menu buttons (deleting it can hide the buttons on some Telegram apps).
The list lives in memory: after a restart, messages already on screen stay there."""
import asyncio
import contextlib
import contextvars
import os

from telegram import InlineKeyboardMarkup, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.error import TelegramError
from telegram.ext import ExtBot

_permanent = contextvars.ContextVar("permanent", default=False)
DELAY = 1.0  # seconds: let the reply arrive before anything is deleted


@contextlib.contextmanager
def permanent():
    """Messages sent inside this block are never cleaned up."""
    token = _permanent.set(True)
    try:
        yield
    finally:
        _permanent.reset(token)


class Screens:
    def __init__(self):
        self.temp = {}   # chat id -> {message id: has inline buttons}
        self.menu = {}   # chat id -> the message carrying the menu buttons
        self.tasks = set()
        self.enabled = os.environ.get("CLEAN_CHAT", "on").strip().lower() != "off"

    def note(self, bot, chat_id, message_id, markup):
        """Call for every message the bot sends."""
        if not self.enabled or _permanent.get():
            return
        chat = int(chat_id)
        if isinstance(markup, ReplyKeyboardMarkup):
            old, self.menu[chat] = self.menu.get(chat), message_id
            self.drop(bot, chat, [old] if old else [])
            return
        inline = isinstance(markup, InlineKeyboardMarkup)
        if inline and markup.inline_keyboard[0][0].callback_data.startswith("acc:"):
            return  # a request card stays until it is answered
        if isinstance(markup, ReplyKeyboardRemove) and chat in self.menu:
            self.drop(bot, chat, [self.menu.pop(chat)])
        self.temp.setdefault(chat, {})[message_id] = inline

    def sweep(self, bot, chat_id, keep=None, notices_only=False):
        """Remove used screens. notices_only leaves open dialogs for someone who is mid-choice."""
        chat = int(chat_id)
        shown = self.temp.get(chat, {})
        gone = [m for m, inline in shown.items() if m != keep and not (notices_only and inline)]
        for m in gone:
            del shown[m]
        self.drop(bot, chat, gone)

    def tidy(self, bot, chat_id, ids):
        """Cosmetic removal, skipped when CLEAN_CHAT=off."""
        if self.enabled:
            self.drop(bot, chat_id, ids)

    def drop(self, bot, chat_id, ids):
        """Delete in the background so nobody waits for it. Used directly for request cards."""
        if not ids:
            return

        async def run():
            await asyncio.sleep(DELAY)
            for start in range(0, len(ids), 100):
                try:
                    await bot.delete_messages(int(chat_id), ids[start:start + 100])
                except TelegramError:
                    pass  # already gone, or older than Telegram allows

        task = asyncio.ensure_future(run())
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)


class CleanBot(ExtBot):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        with self._unfrozen():  # the library freezes its objects after construction
            self.screens = Screens()

    async def send_message(self, chat_id, text, *args, **kwargs):
        message = await super().send_message(chat_id, text, *args, **kwargs)
        self.screens.note(self, chat_id, message.message_id, kwargs.get("reply_markup"))
        return message
