"""Keyboards and safe sending: the one place that decides how buttons look."""
import logging

from telegram import (InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup,
                      ReplyKeyboardRemove)  # noqa: F401 (re-exported)
from telegram.error import TelegramError

from .texts import BUTTONS, label, t

log = logging.getLogger("bonga")


def menu(layout, lang="English"):
    rows = [[KeyboardButton(label(a, lang), style=BUTTONS[a][2]) for a in row] for row in layout]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, is_persistent=True)


def choices(labels):
    return ReplyKeyboardMarkup([[KeyboardButton(x)] for x in labels], resize_keyboard=True)


def inline(*rows):
    """Each row is a list of (text, callback_data) or (text, callback_data, style)."""
    return InlineKeyboardMarkup([[InlineKeyboardButton(b[0], callback_data=b[1], style=b[2] if len(b) > 2 else None)
                                  for b in row] for row in rows])


def topic_picker(topics, chosen, lang):
    rows = []
    for tp in topics:
        on = tp["id"] in chosen
        name = tp["am" if lang == "Amharic" else "en"]
        rows.append([(f"✓ {name}" if on else name, f"tp:{tp['id']}", "success" if on else None)])
    rows.append([(label("done", lang), "tpdone", "primary")])
    return inline(*rows)


def spot_text(name, free, lang):
    return f"{name} · {free} {t('spot' if free == 1 else 'spots', lang)}"


async def send(bot, chat_id, text, **kw):
    """Send, but never let one blocked or missing chat break a flow."""
    try:
        return await bot.send_message(chat_id=int(chat_id), text=text, **kw)
    except TelegramError as e:
        log.warning("Could not message %s: %s", chat_id, e)
        return None
