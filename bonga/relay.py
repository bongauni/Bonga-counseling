"""Passes messages between the two sides without revealing who sent them.

Replies, edits, albums and reactions follow Telegram's own gestures. message_links remembers which
message in one chat matches which in the other. Files are never downloaded: Telegram copies them."""
import asyncio
from datetime import datetime, timezone

from telegram import (InputMediaAnimation, InputMediaAudio, InputMediaDocument, InputMediaPhoto,
                      InputMediaVideo, MessageEntity, ReplyParameters)
from telegram.error import BadRequest, TelegramError

from . import clean, common, counselor, ui
from .common import db
from .texts import t

# animation must come before document: Telegram sets both for a GIF
CAPTIONED = ("animation", "photo", "video", "audio", "voice", "document")
BARE = ("sticker", "video_note", "poll", "dice")
MEDIA = {"animation": InputMediaAnimation, "photo": InputMediaPhoto, "video": InputMediaVideo,
         "audio": InputMediaAudio, "document": InputMediaDocument}
ALBUM_WAIT = 1.0
CHAT = "chat"  # returned for conversation messages, which are never cleaned up


def utf16(text):
    return len(text.encode("utf-16-le")) // 2


def kind_of(msg):
    """'text', a media kind, or None for types that are not relayed (contacts, locations)."""
    if msg.text:
        return "text"
    return next((k for k in CAPTIONED + BARE if getattr(msg, k, None)), None)


def file_id_of(msg, kind):
    media = getattr(msg, kind, None)
    if kind == "photo" and media:
        return media[-1].file_id
    return getattr(media, "file_id", None)


def stored_text(msg, kind):
    if kind == "text":
        return msg.text
    return f"[{kind.replace('_', ' ')}] {msg.caption or ''}".strip()


def tagged(tag, text, entities):
    """Put the name in a quote block above the text, keeping the sender's formatting."""
    head = f"{tag}\n" if text else tag
    name = [MessageEntity(kind, 0, utf16(tag)) for kind in (MessageEntity.BLOCKQUOTE, MessageEntity.BOLD)]
    return head + (text or ""), [*name, *MessageEntity.shift_entities(head, entities or [])]


def marked(text, entities, lang, limit):
    """Add a small "edited" line. Telegram may show no label of its own when a bot edits a message."""
    note = t("edited", lang)
    head = f"{text}\n" if text else ""
    if utf16(head + note) > limit:
        return text, entities
    return head + note, [*(entities or []), MessageEntity(MessageEntity.ITALIC, utf16(head), utf16(note))]


def side(is_user):
    """Column names for one side of a link."""
    return ("user_id", "user_msg") if is_user else ("counselor_id", "counselor_msg")


async def links(context, uid, message_id, is_user):
    """Rows for a message as it appears in this person's chat."""
    who, msg_col = side(is_user)
    return await db(context).select("message_links", {who: uid, msg_col: message_id})


async def reply_to(context, s, msg, is_user):
    original = msg.reply_to_message
    if not original:
        return None
    uid = s["user_id"] if is_user else s["counselor_id"]
    rows = [r for r in await links(context, uid, original.message_id, is_user)
            if r["session_id"] == s["id"] and not r["header"]]
    if not rows:
        return None
    quote = msg.quote if msg.quote and msg.quote.is_manual else None
    return ReplyParameters(rows[0][side(not is_user)[1]], allow_sending_without_reply=True,
                           quote=quote.text if quote else None, quote_entities=quote.entities if quote else None)


async def with_reply(send, params, **kw):
    """A quoted fragment may not exist in the copy; then reply to the whole message."""
    try:
        return await send(reply_parameters=params, **kw)
    except BadRequest:
        if not params or not params.quote:
            raise
        return await send(reply_parameters=ReplyParameters(params.message_id, allow_sending_without_reply=True), **kw)


async def delivery_options(context, s, is_user, thread):
    """Thread, and silence if the person receiving has turned message sound off."""
    table, uid = ("counselors", s["counselor_id"]) if is_user else ("users", s["user_id"])
    receiver = await db(context).one(table, user_id=uid)
    options = {"message_thread_id": thread} if thread else {}
    if receiver and receiver.get("notify_sound") is False:
        options["disable_notification"] = True
    return options


async def deliver(context, s, msg, kind, is_user, tag, thread):
    """Send one message across. Returns [(new message id, is header, is tagged)]."""
    with clean.permanent():
        return await _deliver(context, s, msg, kind, is_user, tag, thread)


async def _deliver(context, s, msg, kind, is_user, tag, thread):
    bot = context.bot
    dest = int(s["counselor_id"] if is_user else s["user_id"])
    params = await reply_to(context, s, msg, is_user)
    extra = await delivery_options(context, s, is_user, thread)
    sent = []

    if tag and kind == "text" and utf16(f"{tag}\n{msg.text}") <= 4096:
        text, entities = tagged(tag, msg.text, msg.entities)
        m = await with_reply(bot.send_message, params, chat_id=dest, text=text, entities=entities,
                             link_preview_options=msg.link_preview_options, **extra)
        return [(m.message_id, False, True)]
    if tag and kind in CAPTIONED and utf16(f"{tag}\n{msg.caption or ''}") <= 1024:
        caption, entities = tagged(tag, msg.caption, msg.caption_entities)
        m = await with_reply(bot.copy_message, params, chat_id=dest, from_chat_id=msg.chat_id,
                             message_id=msg.message_id, caption=caption, caption_entities=entities, **extra)
        return [(m.message_id, False, True)]
    if tag:  # no room for a name inside it (sticker, video note, very long text)
        text, entities = tagged(tag, None, None)
        head = await bot.send_message(chat_id=dest, text=text, entities=entities, **extra)
        sent.append((head.message_id, True, False))
    m = await with_reply(bot.copy_message, params, chat_id=dest, from_chat_id=msg.chat_id,
                         message_id=msg.message_id, **extra)
    return sent + [(m.message_id, False, False)]


async def record(context, s, is_user, items):
    """items: [(source message, kind, delivered)]. Saves history and links."""
    writes = []
    for msg, kind, delivered in items:
        for new_id, header, has_tag in delivered:
            user_msg, counselor_msg = (msg.message_id, new_id) if is_user else (new_id, msg.message_id)
            writes.append(db(context).insert("message_links", {
                "session_id": s["id"], "user_id": s["user_id"], "counselor_id": s["counselor_id"],
                "user_msg": user_msg, "counselor_msg": counselor_msg, "from_user": is_user,
                "header": header, "tagged": has_tag}))
        content = [new_id for new_id, header, _ in delivered if not header]
        writes.append(db(context).insert("messages", {
            "user_id": s["user_id"], "counselor_id": s["counselor_id"], "session_id": s["id"],
            "role": "User" if is_user else "Counselor", "text": stored_text(msg, kind), "kind": kind,
            "file_id": file_id_of(msg, kind), "user_msg": msg.message_id if is_user else content[0]}))
    values = {"last_user_msg_at" if is_user else "last_counselor_msg_at": datetime.now(timezone.utc).isoformat()}
    if is_user:
        values["reminded"] = False
    writes.append(db(context).touch("sessions", values, id=s["id"]))
    await asyncio.gather(*writes)


async def destination(context, s, is_user):
    """(name tag, thread id) for a message going this way."""
    if not is_user:
        return None, None
    if s.get("thread_id") and counselor.threads_on(context):
        return None, s["thread_id"]
    return await common.chat_name(context, s), None


# ── Albums arrive as separate messages; collect them, then send one album.
def albums(context):
    return context.application.bot_data.setdefault("albums", {})


async def flush(context, uid):
    """Send this person's waiting album. Also called before their next message, to keep the order."""
    lock = context.application.bot_data.setdefault("album_locks", {}).setdefault(uid, asyncio.Lock())
    async with lock:
        album = albums(context).pop(uid, None)
        if not album:
            return
        s, is_user, msgs, lang = album["session"], album["is_user"], album["msgs"], album["lang"]
        context.bot.screens.sweep(context.bot, s["counselor_id" if is_user else "user_id"], notices_only=True)
        try:
            if len(msgs) == 1:
                kind = kind_of(msgs[0])
                tag, thread = await destination(context, s, is_user)
                done = [(msgs[0], kind, await deliver(context, s, msgs[0], kind, is_user, tag, thread))]
            else:
                done = await send_album(context, s, is_user, msgs)
        except TelegramError as e:
            ui.log.error("Album relay failed: %s", e)
            await ui.send(context.bot, uid, t("failed", lang))
            return
        await record(context, s, is_user, done)


async def send_album(context, s, is_user, msgs):
    tag, thread = await destination(context, s, is_user)
    media, flags = [], []
    for i, msg in enumerate(msgs):
        kind = kind_of(msg)
        caption, entities, has_tag = msg.caption, msg.caption_entities, False
        if tag and i == 0 and utf16(f"{tag}\n{caption or ''}") <= 1024:
            (caption, entities), has_tag = tagged(tag, caption, entities), True
        media.append(MEDIA[kind](media=file_id_of(msg, kind), caption=caption, caption_entities=entities))
        flags.append((kind, has_tag))
    extra = await delivery_options(context, s, is_user, thread)
    head = []
    if tag and not flags[0][1]:
        with clean.permanent():
            text, entities = tagged(tag, None, None)
            h = await context.bot.send_message(chat_id=int(s["counselor_id"]), text=text, entities=entities, **extra)
        head = [(h.message_id, True, False)]
    sent = await context.bot.send_media_group(
        chat_id=int(s["counselor_id"] if is_user else s["user_id"]), media=media,
        reply_parameters=await reply_to(context, s, msgs[0], is_user), **extra)
    return [(msg, kind, (head if i == 0 else []) + [(new.message_id, False, has_tag)])
            for i, (msg, new, (kind, has_tag)) in enumerate(zip(msgs, sent, flags))]


async def flush_later(context, uid, album):
    await asyncio.sleep(ALBUM_WAIT)
    if albums(context).get(uid) is album:
        await flush(context, uid)


async def relay(context, s, msg, is_user, lang):
    uid = s["user_id"] if is_user else s["counselor_id"]
    kind = kind_of(msg)
    if kind is None:
        return await msg.reply_text(t("blocked_type", lang))
    group = msg.media_group_id if kind in MEDIA else None
    album = albums(context).get(uid)
    if group and album and album["group"] == group:
        album["msgs"].append(msg)
        return
    await flush(context, uid)
    if group:
        album = {"group": group, "msgs": [msg], "session": s, "is_user": is_user, "lang": lang}
        albums(context)[uid] = album
        context.application.create_task(flush_later(context, uid, album))
        return
    context.bot.screens.sweep(context.bot, s["counselor_id" if is_user else "user_id"], notices_only=True)
    tag, thread = await destination(context, s, is_user)
    try:
        delivered = await deliver(context, s, msg, kind, is_user, tag, thread)
    except TelegramError as e:
        ui.log.error("Relay failed: %s", e)
        return await msg.reply_text(t("failed", lang))
    await record(context, s, is_user, [(msg, kind, delivered)])


async def from_user(update, context, user):
    msg, lang = update.effective_message, user.get("language") or "English"
    s = await common.active_session(context, user["user_id"])
    if s:
        await relay(context, s, msg, True, lang)
    else:
        await msg.reply_text(t("not_connected", lang))
    return CHAT


async def reply_target(context, c, msg):
    """In threaded mode the thread decides. Otherwise a reply picks the chat of the message replied to.
    Returns (session, error text)."""
    lang = common.clang(c)
    if counselor.threads_on(context):
        return await counselor.current_session(msg, context, c), t("c_not_thread", lang)
    original = msg.reply_to_message
    if original:
        rows = await links(context, c["user_id"], original.message_id, False)
        if rows:
            s = await db(context).one("sessions", id=rows[0]["session_id"])
            return s, t("c_not_ended", lang)
        if len(await db(context).select("sessions", {"counselor_id": c["user_id"], "status": "active"})) > 1:
            return None, t("c_not_unclear", lang)
    return (await counselor.current_session(msg, context, c),
            t("c_not_choose", lang))


async def from_counselor(update, context, c):
    msg = update.effective_message
    s, error = await reply_target(context, c, msg)
    if not s or s["status"] != "active":
        await msg.reply_text(error)
        return CHAT
    if not counselor.threads_on(context) and c.get("active_session_id") != s["id"]:
        # Replying to another user's message moves the chat there, and says so
        await db(context).update("counselors", {"active_session_id": s["id"]}, user_id=c["user_id"])
        await ui.send(context.bot, c["user_id"], t("c_now", common.clang(c), name=await common.chat_name(context, s)))
    await relay(context, s, msg, False, common.clang(c))
    return CHAT


async def identify(context, uid):
    """(is this person writing as a user, their language)."""
    c = await common.counselor(context, uid)
    if c:
        return False, common.clang(c)
    return True, await common.lang_of(context, uid)


async def edited(update, context):
    msg, uid = update.edited_message, str(update.effective_user.id)
    is_user, lang = await identify(context, uid)
    await flush(context, uid)
    rows = [r for r in await links(context, uid, msg.message_id, is_user)
            if r["from_user"] == is_user and not r["header"]]
    kind = kind_of(msg)
    if not rows or kind is None:
        return
    row = rows[0]
    s = await db(context).one("sessions", id=row["session_id"])
    if not s or s["status"] != "active":
        return
    other_msg = row[side(not is_user)[1]]
    target = {"chat_id": int(s["counselor_id"] if is_user else s["user_id"]), "message_id": other_msg}
    receiver = await db(context).one("counselors" if is_user else "users",
                                     user_id=s["counselor_id" if is_user else "user_id"])
    other_lang = (receiver or {}).get("language") or "English"
    tag = None
    if row["tagged"]:
        tag = await common.chat_name(context, s)
    try:
        if kind == "text":
            text, entities = tagged(tag, msg.text, msg.entities) if tag else (msg.text, msg.entities)
            text, entities = marked(text, entities, other_lang, 4096)
            await context.bot.edit_message_text(text=text, entities=entities,
                                                link_preview_options=msg.link_preview_options, **target)
        elif kind in CAPTIONED:
            caption, entities = msg.caption, msg.caption_entities
            if tag:
                caption, entities = tagged(tag, caption, entities)
            caption, entities = marked(caption, entities, other_lang, 1024)
            if kind in MEDIA:  # also covers a replaced file
                await context.bot.edit_message_media(
                    media=MEDIA[kind](media=file_id_of(msg, kind), caption=caption, caption_entities=entities), **target)
            else:
                await context.bot.edit_message_caption(caption=caption, caption_entities=entities, **target)
        else:
            return
    except TelegramError as e:
        if "not modified" not in str(e).lower():
            ui.log.warning("Edit not mirrored: %s", e)
            await ui.send(context.bot, uid, t("edit_failed", lang))
        return
    await db(context).update("messages", {"text": stored_text(msg, kind), "file_id": file_id_of(msg, kind)},
                             user_id=s["user_id"], user_msg=row["user_msg"])


async def delete(update, context):
    """Reply /del to your own message. Telegram does not tell bots about ordinary deletions."""
    msg, uid = update.effective_message, str(update.effective_user.id)
    context.bot.screens.sweep(context.bot, uid)
    is_user, lang = await identify(context, uid)
    await flush(context, uid)
    original = msg.reply_to_message
    rows = await links(context, uid, original.message_id, is_user) if original else []
    rows = [r for r in rows if r["from_user"] == is_user]
    if not rows:
        context.bot.screens.drop(context.bot, uid, [msg.message_id])
        return await msg.reply_text(t("del_how", lang))
    other = int(rows[0]["counselor_id"] if is_user else rows[0]["user_id"])
    try:
        for row in rows:
            await context.bot.delete_message(other, row[side(not is_user)[1]])
    except TelegramError as e:
        ui.log.warning("Delete failed: %s", e)
        return await msg.reply_text(t("del_failed", lang))
    await db(context).delete("messages", user_id=rows[0]["user_id"], user_msg=rows[0]["user_msg"])
    await db(context).delete("message_links", **dict(zip(side(is_user), (uid, original.message_id))))
    for message_id in (original.message_id, msg.message_id):
        try:
            await context.bot.delete_message(int(uid), message_id)
        except TelegramError as e:
            ui.log.warning("Could not tidy up: %s", e)


async def reaction(update, context):
    change = update.message_reaction
    if not change.user:
        return
    uid = str(change.user.id)
    is_user, _ = await identify(context, uid)
    rows = [r for r in await links(context, uid, change.message_id, is_user) if not r["header"]]
    if not rows:
        return
    other = int(rows[0]["counselor_id"] if is_user else rows[0]["user_id"])
    try:
        await context.bot.set_message_reaction(other, rows[0][side(not is_user)[1]],
                                               reaction=list(change.new_reaction)[:1])
    except TelegramError as e:
        ui.log.warning("Reaction not mirrored: %s", e)
