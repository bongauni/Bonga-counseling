"""End-to-end flows: real handlers and SQL, fake Telegram.
Needs a disposable Postgres:  TEST_DSN="host=... dbname=postgres user=..." python -m tests.test_flow
WARNING: drops the public schema of that database."""
import asyncio
import os
import pathlib
import threading
from types import SimpleNamespace as NS

import psycopg
from psycopg.rows import dict_row

from bonga import clean, jobs, relay, reports, router
from bonga.db import CachedDB
from telegram import MessageEntity

relay.ALBUM_WAIT = 0.05
clean.DELAY = 0

DSN = os.environ["TEST_DSN"]
ROOT = pathlib.Path(__file__).parent.parent


def connect():
    return psycopg.connect(DSN, autocommit=True, row_factory=dict_row)


class PgDB:
    def __init__(self):
        self.c = connect()

    def q(self, sql, args=()):
        cur = self.c.execute(sql, args)
        return cur.fetchall() if cur.description else []

    @staticmethod
    def where(eq):
        return (" where " + " and ".join(f"{k} = %s" for k in eq)) if eq else ""

    async def select(self, table, eq=None, order=None, desc=False, limit=None):
        sql = f"select * from {table}{self.where(eq)}"
        sql += f" order by {order}{' desc' if desc else ''}" if order else ""
        sql += f" limit {limit}" if limit else ""
        return self.q(sql, list((eq or {}).values()))

    async def one(self, table, **eq):
        rows = await self.select(table, eq, limit=1)
        return rows[0] if rows else None

    async def insert(self, table, row):
        return self.q(f"insert into {table} ({','.join(row)}) values ({','.join(['%s'] * len(row))}) returning *",
                      list(row.values()))[0]

    async def upsert(self, table, row):
        key = next(iter(row))
        rest = ",".join(f"{k}=excluded.{k}" for k in list(row)[1:])
        self.q(f"insert into {table} ({','.join(row)}) values ({','.join(['%s'] * len(row))}) on conflict ({key}) "
               + (f"do update set {rest}" if rest else "do nothing"), list(row.values()))

    async def update(self, table, values, **eq):
        self.q(f"update {table} set {','.join(k + '=%s' for k in values)}{self.where(eq)}",
               [*values.values(), *eq.values()])

    async def delete(self, table, **eq):
        self.q(f"delete from {table}{self.where(eq)}", list(eq.values()))

    touch = update

    async def rpc(self, name, **params):
        args = ",".join(f"{k} => %s" for k in params)
        return self.q(f"select {name}({args}) as r", list(params.values()))[0]["r"]


class Bot:
    def __init__(self):
        self.log, self.calls, self.n, self.threads = [], [], 100, 0
        self.bot = NS(has_topics_enabled=False)
        self.screens, self.visible = clean.Screens(), {}

    def _new(self, name, **kw):
        self.n += 1
        self.calls.append((name, kw, self.n))
        return NS(message_id=self.n)

    async def send_message(self, chat_id, text, reply_markup=None, message_thread_id=None, **kw):
        self.log.append((str(chat_id), text, reply_markup, message_thread_id))
        sent = self._new("send_message", chat_id=chat_id, text=text, **kw)
        self.visible.setdefault(int(chat_id), {})[sent.message_id] = text
        self.screens.note(self, chat_id, sent.message_id, reply_markup)
        return sent

    async def copy_message(self, chat_id, from_chat_id, message_id, message_thread_id=None, **kw):
        self.log.append((str(chat_id), f"copy from {from_chat_id}", None, message_thread_id))
        return self._new("copy_message", chat_id=chat_id, **kw)

    async def send_media_group(self, chat_id, media, **kw):
        self.log.append((str(chat_id), f"album of {len(media)}", None, None))
        return [self._new("album", chat_id=chat_id, caption=m.caption) for m in media]

    async def edit_message_text(self, text, chat_id=None, message_id=None, **kw):
        self.log.append((str(chat_id), text, None, None))
        self.calls.append(("edit_text", dict(chat_id=chat_id, message_id=message_id, text=text), 0))

    async def edit_message_caption(self, **kw):
        self.calls.append(("edit_caption", kw, 0))

    async def edit_message_media(self, **kw):
        self.calls.append(("edit_media", kw, 0))

    async def delete_messages(self, chat_id, message_ids):
        for m in message_ids:
            self.visible.get(int(chat_id), {}).pop(m, None)
            self.calls.append(("tidy", dict(chat_id=chat_id, message_id=m), 0))

    async def delete_message(self, chat_id, message_id):
        self.calls.append(("delete", dict(chat_id=chat_id, message_id=message_id), 0))

    async def set_message_reaction(self, chat_id, message_id, reaction=None):
        self.calls.append(("react", dict(chat_id=chat_id, message_id=message_id), 0))

    async def create_forum_topic(self, chat_id, name):
        self.threads += 1
        return NS(message_thread_id=self.threads)

    async def edit_forum_topic(self, chat_id, thread, name=None):
        pass


class World:
    def __init__(self):
        self.db, self.bot, self.data, self.shared, self.tasks = CachedDB(PgDB()), Bot(), {}, {}, []
        self.mid = 1000

    def ctx(self, uid):
        app = NS(bot_data=self.shared, create_task=lambda c: self.tasks.append(asyncio.ensure_future(c)))
        self.shared["db"] = self.db
        return NS(bot=self.bot, application=app, user_data=self.data.setdefault(uid, {}))

    def message(self, uid, text=None, thread=None, message_id=None, **extra):
        async def reply_text(t, reply_markup=None):
            await self.bot.send_message(uid, t, reply_markup)
        self.mid += 1
        fields = dict.fromkeys(relay.CAPTIONED + relay.BARE + ("caption", "caption_entities", "entities", "quote",
                               "reply_to_message", "media_group_id", "link_preview_options"))
        fields.update(extra)
        return NS(text=text, chat_id=uid, message_id=message_id or self.mid, message_thread_id=thread,
                  reply_text=reply_text, **fields)

    async def say(self, uid, text=None, username=None, reply=None, **kw):
        if reply:
            kw["reply_to_message"] = NS(message_id=reply)
        msg = self.message(uid, text, **kw)
        up = NS(message=msg, effective_message=msg, effective_user=NS(id=uid, username=username))
        await (router.start if text == "/start" else router.message)(up, self.ctx(uid))
        return msg.message_id

    async def edit(self, uid, message_id, text=None, **kw):
        msg = self.message(uid, text, message_id=message_id, **kw)
        await relay.edited(NS(edited_message=msg, effective_user=NS(id=uid)), self.ctx(uid))

    async def delete(self, uid, target):
        msg = self.message(uid, "/del", reply_to_message=NS(message_id=target) if target else None)
        await relay.delete(NS(effective_message=msg, effective_user=NS(id=uid)), self.ctx(uid))

    def copy_of(self, uid, message_id, is_user):
        who, col, other = ("user_id", "user_msg", "counselor_msg") if is_user else ("counselor_id", "counselor_msg", "user_msg")
        return self.db.inner.q(f"select {other} as m from message_links where {who}=%s and {col}=%s and not header",
                               (str(uid), message_id))[0]["m"]

    async def tap(self, uid, data):
        async def reply_text(t, reply_markup=None):
            await self.bot.send_message(uid, t, reply_markup)

        async def nothing(*a, **k):
            pass

        async def edit(t, **k):
            await self.bot.send_message(uid, t)
        # the message holding the tapped button: the newest one with that button
        holder = next((n for name, kw, n in reversed(self.bot.calls) if name == "send_message" and int(kw["chat_id"]) == uid), 1)
        msg = NS(reply_text=reply_text, message_thread_id=None, message_id=holder)
        query = NS(data=data, answer=nothing, edit_message_text=edit, edit_message_reply_markup=nothing,
                   message=msg, from_user=NS(id=uid))
        await router.callback(NS(callback_query=query, effective_message=msg, effective_user=NS(id=uid)),
                              self.ctx(uid))

    def got(self, uid, part, since=0):
        return any(c == str(uid) and part in t for c, t, *_ in self.bot.log[since:])

    def session(self, user, counselor):
        rows = self.db.inner.q("select * from sessions where user_id=%s and counselor_id=%s order by id desc",
                         (str(user), str(counselor)))
        return rows[0] if rows else None


LEGACY = """
drop schema public cascade; create schema public;
create table users (user_id text primary key, sex text, language text, registered boolean, counselor_id text, topic text);
create table counselors (user_id text primary key, sex text, available boolean, manually_busy boolean, current_user_id text);
create table messages (id serial primary key, user_id text, counselor_id text, role text, text text, ts timestamptz default now());
insert into users values ('9','male','English',true,'8',null);
insert into counselors values ('8','male',false,false,'9');
insert into messages (user_id,counselor_id,role,text) values ('9','8','User','old message');
"""
ADMIN, A, B, C, U, V = 439115108, 11, 12, 13, 21, 22


async def counselor_signup(w, uid, name, spots):
    await w.say(ADMIN, "Add Counselor")
    await w.say(ADMIN, f"@{name}_tg")
    await w.say(ADMIN, "Male")
    await w.say(uid, "/start", username=f"{name}_tg")
    await w.say(uid, name)
    await w.tap(uid, "tp:2")
    await w.tap(uid, "tpdone")
    await w.tap(uid, f"spots:{spots}")


async def user_signup(w, uid, name):
    await w.say(uid, "/start")
    await w.say(uid, "English")
    await w.say(uid, name)
    await w.say(uid, "Male")
    await w.tap(uid, "tp:2")
    await w.tap(uid, "tpdone")


async def main():
    db = connect()
    db.execute(LEGACY)
    schema = (ROOT / "sql/001_schema.sql").read_text()
    updates = (ROOT / "sql/003_updates.sql").read_text()
    nicks = (ROOT / "sql/004_unique_nicknames.sql").read_text()
    prefs = (ROOT / "sql/005_settings.sql").read_text()
    reporting = (ROOT / "sql/006_reports.sql").read_text()
    for script in (schema, schema, updates, updates, nicks, nicks, prefs, prefs, reporting, reporting, *[(ROOT / "sql/007_delete_keeps_reportable.sql").read_text()] * 2):  # each is safe to run twice
        db.execute(script)
    old = db.execute("select * from sessions").fetchall()
    assert len(old) == 1 and old[0]["status"] == "active", old
    assert db.execute("select session_id from messages").fetchone()["session_id"] == old[0]["id"]
    print("ok  migration keeps open chats and history")

    w = World()
    await counselor_signup(w, A, "Selam", 1)
    await counselor_signup(w, B, "Dawit", 2)
    await counselor_signup(w, C, "Abel", 1)
    await user_signup(w, U, "Hana")
    await user_signup(w, V, "Musa")
    await w.say(U, "Find Counselor")
    offered = [b.text for row in w.bot.log[-1][2].keyboard for b in row]
    assert "Selam · 1 spot" in offered and "Dawit · 2 spots" in offered, offered
    print("ok  onboarding and filtered counselor list")

    # Nobody can take a name already in use, by a user or a counselor, whatever the capitals or spacing
    await w.say(41, "/start")
    await w.say(41, "English")
    for taken in ("hana", "  HANA ", "Selam"):
        before = len(w.bot.log)
        await w.say(41, taken)
        assert w.got(41, "is taken", before), taken
    await w.say(41, "Sara")
    assert db.execute("select nickname from users where user_id='41'").fetchone()["nickname"] == "Sara"
    gate, out = threading.Barrier(2), []

    def claim(uid):
        with connect() as conn:
            gate.wait()
            try:
                conn.execute("insert into users (user_id, nickname) values (%s, 'Twin')", (uid,))
                out.append("saved")
            except psycopg.errors.RaiseException:
                out.append("taken")
    ts = [threading.Thread(target=claim, args=(u,)) for u in ("51", "52")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(out) == ["saved", "taken"], out
    db.execute("delete from users where user_id in ('41','51','52')")
    w.db.clear()
    print("ok  nicknames are unique, even when two pick at once")

    for name in ("Selam", "Dawit", "Abel"):
        await w.say(U, f"{name} · 1 spot")
    await w.say(V, "Selam · 1 spot")
    before = len(w.bot.log)
    await w.tap(A, f"acc:{w.session(U, A)['id']}")
    assert w.session(U, A)["status"] == "active"
    assert w.session(U, B)["status"] == w.session(U, C)["status"] == "cancelled"
    assert w.got(B, "no longer available", before) and w.got(C, "no longer available", before)
    assert w.session(V, A)["status"] == "cancelled" and w.got(V, "now full", before)
    await w.tap(B, f"acc:{w.session(U, B)['id']}")
    assert w.session(U, B)["status"] == "cancelled"
    print("ok  first accept wins; others are notified; full counselor closes the queue")

    # True race: two connections accept the same user at once
    for attempt in range(20):
        db.execute("delete from sessions where user_id='22'")
        ids = [db.execute("insert into sessions (user_id,counselor_id,status,expires_at) values "
                          "('22',%s,'pending',now()+interval '1 hour') returning id", (c,)).fetchone()["id"]
               for c in ("12", "13")]
        gate, results = threading.Barrier(2), []

        def accept(sid, cid):
            with connect() as conn:
                gate.wait()
                results.append(conn.execute("select accept_request(%s,%s) r", (sid, cid)).fetchone()["r"]["result"])
        threads = [threading.Thread(target=accept, args=a) for a in zip(ids, ("12", "13"))]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert sorted(results) == ["accepted", "unavailable"], results
    db.execute("delete from sessions where user_id='22'; update counselors set active_session_id=null "
               "where user_id in ('12','13')")
    w.db.clear()
    print("ok  20 simultaneous accepts: exactly one winner every time")

    # Counselor with two chats: no silent change of recipient
    await w.tap(A, f"end:{w.session(U, A)['id']}")
    for uid in (U, V):
        await w.say(uid, "Dawit · 2 spots")
        await w.tap(B, f"acc:{w.session(uid, B)['id']}")
    before = len(w.bot.log)
    await w.say(B, "hello")
    assert w.got(U, f"copy from {B}", before) and not w.got(V, "copy", before)
    before = len(w.bot.log)
    await w.say(V, "hi from musa")
    assert any(c == str(B) and t.startswith("Musa\n") and t.endswith("hi from musa") for c, t, *_ in w.bot.log[before:])
    await w.tap(B, f"switch:{w.session(V, B)['id']}")
    before = len(w.bot.log)
    await w.say(B, "hello musa")
    assert w.got(V, f"copy from {B}", before) and not w.got(U, "copy", before)
    await w.tap(B, f"end:{w.session(V, B)['id']}")
    before = len(w.bot.log)
    await w.say(B, "are you there")
    assert w.got(B, "Not sent", before) and not w.got(U, "copy", before)
    print("ok  switching, and nothing is sent after the selected chat ends")

    # Telegram-style reply, edit, delete, files, albums, reactions. Dawit chats with Hana(U) and Musa(V)
    for uid in (V,):
        await w.say(uid, "Dawit · 1 spot")
        await w.tap(B, f"acc:{w.session(uid, B)['id']}")
    hana = await w.say(U, "I feel low")
    at_b = w.copy_of(U, hana, True)
    await w.say(V, "hello", entities=[MessageEntity("italic", 0, 5)])
    sent = [c for c in w.bot.calls if c[0] == "send_message" and c[1]["text"].endswith("hello")][-1][1]
    name = sent["text"].split("\n")[0]
    assert [(e.type, e.offset) for e in sent["entities"]] == [("blockquote", 0), ("bold", 0), ("italic", len(name) + 1)]
    before = len(w.bot.log)
    answer = await w.say(B, "I hear you", reply=at_b)  # reply picks Hana, whatever chat was selected
    assert w.got(U, "copy", before) and not w.got(V, "copy", before)
    assert w.bot.calls[-1][1]["reply_parameters"].message_id == hana
    before = len(w.bot.log)
    await w.say(B, "and you", reply=999999)
    assert w.got(B, "can't tell", before) and not w.got(U, "copy", before) and not w.got(V, "copy", before)
    print("ok  reply goes to the right user; unclear replies are not sent")

    await w.edit(U, hana, "I feel very low")
    assert w.bot.calls[-1][0] == "edit_text" and w.bot.calls[-1][1]["message_id"] == at_b
    assert w.bot.calls[-1][1]["text"].startswith("Hana\n") and w.bot.calls[-1][1]["text"].endswith("very low\nedited")
    at_u = w.copy_of(B, answer, False)
    await w.edit(B, answer, "I hear you, Hana")
    assert w.bot.calls[-1][1] == {"chat_id": U, "message_id": at_u, "text": "I hear you, Hana\nedited"}
    await w.delete(B, at_b)  # not the counselor's own message
    assert w.got(B, "reply /del to your own")
    calls = len(w.bot.calls)
    await w.delete(U, hana)
    assert ("delete", {"chat_id": B, "message_id": at_b}, 0) in w.bot.calls[calls:]
    assert not db.execute("select 1 from messages where user_msg=%s and user_id='21'", (hana,)).fetchone()
    print("ok  edit and delete are mirrored")

    voice = await w.say(U, voice=NS(file_id="VOICE1"))
    assert [c for c in w.bot.calls if c[0] == "copy_message"][-1][1]["caption"] == "Hana"
    assert db.execute("select file_id, kind from messages where user_msg=%s and user_id='21'", (voice,)).fetchone() \
        == {"file_id": "VOICE1", "kind": "voice"}
    calls = len(w.bot.calls)
    sticker = await w.say(U, sticker=NS(file_id="S1"))
    assert [c[0] for c in w.bot.calls[calls:]] == ["send_message", "copy_message"]
    await w.delete(U, sticker)  # removes the name line too
    assert [c[0] for c in w.bot.calls[calls:]].count("delete") == 4
    for i in range(3):
        await w.say(U, photo=[NS(file_id=f"P{i}")], media_group_id="g1", caption="look" if i == 0 else None)
    await w.say(U, "after the album")
    order = [t for c, t, *_ in w.bot.log if c == str(B)][-2:]
    assert order[0] == "album of 3" and order[1].endswith("after the album"), order
    await w.say(U, photo=[NS(file_id="P9")], media_group_id="g2")
    await asyncio.gather(*w.tasks)
    assert "copy from 21" in [t for c, t, *_ in w.bot.log if c == str(B)][-1]
    await relay.reaction(NS(message_reaction=NS(user=NS(id=U), message_id=voice, new_reaction=())), w.ctx(U))
    assert w.bot.calls[-1][0] == "react"
    print("ok  voice, sticker, album order, reaction; only file ids stored")

    # Accept against cancel, and two users racing for one spot
    def race(*queries):
        gate, out = threading.Barrier(len(queries)), []

        def run(sql, args):
            with connect() as conn:
                gate.wait()
                out.append(conn.execute(sql, args).fetchone()["r"]["result"])
        ts = [threading.Thread(target=run, args=q) for q in queries]
        [t.start() for t in ts]
        [t.join() for t in ts]
        return sorted(out)

    def pending(user, cid):
        return db.execute("insert into sessions (user_id,counselor_id,status,expires_at) values "
                          "(%s,%s,'pending',now()+interval '1 hour') returning id", (user, cid)).fetchone()["id"]
    for _ in range(20):
        sid = pending("31", "13")
        out = race(("select accept_request(%s,'13') r", (sid,)), ("select close_request(%s,'31','cancelled') r", (sid,)))
        assert out in (["accepted", "unavailable"], ["ok", "unavailable"]), out
        db.execute("delete from sessions where counselor_id='13'")
        a_, b_ = pending("31", "13"), pending("32", "13")
        out = race(("select accept_request(%s,'13') r", (a_,)), ("select accept_request(%s,'13') r", (b_,)))
        assert out in (["accepted", "full"], ["accepted", "unavailable"]), out
        db.execute("delete from sessions where counselor_id='13'")
    db.execute("update counselors set active_session_id=null where user_id='13'")
    for uid in (V,):
        await w.tap(B, f"end:{w.session(uid, B)['id']}")
    w.db.clear()
    print("ok  accept vs cancel, and two users for one spot")

    w.bot.bot.has_topics_enabled = True
    await w.say(V, "Selam · 1 spot")
    await w.tap(A, f"acc:{w.session(V, A)['id']}")
    thread = w.session(V, A)["thread_id"]
    before = len(w.bot.log)
    await w.say(A, "in thread", thread=thread)
    await w.say(V, "reply")
    assert w.got(V, "copy", before) and w.bot.log[-1][3] == thread
    before = len(w.bot.log)
    await w.say(A, "outside any thread")
    assert w.got(A, "Not sent", before) and not w.got(V, "copy", before)
    print("ok  threaded mode routes by thread")

    db.execute("update sessions set last_user_msg_at=now()-interval '2 days', last_counselor_msg_at=null "
               "where status='active' and user_id='22'")
    await w.say(ADMIN, "Add Counselor")
    await w.tap(V, f"end:{w.session(V, A)['id']}")
    await w.say(V, "Selam · 1 spot")
    db.execute("update sessions set expires_at=now()-interval '1 minute' where status='pending'")
    w.db.clear()
    before = len(w.bot.log)
    await jobs.sweep(w.ctx(0))
    assert w.got(V, "No reply from Selam", before)
    print("ok  expiry")

    await w.say(ADMIN, "Counselor Mode")
    await w.say(ADMIN, "Boss")
    await w.say(ADMIN, "Male")
    await w.tap(ADMIN, "tp:2")
    await w.tap(ADMIN, "tpdone")
    await w.tap(ADMIN, "spots:2")

    def listed():
        return "Boss" in str(db.execute("select list_counselors('22') r").fetchone()["r"])
    assert listed()
    await w.say(V, "Boss · 2 spots")
    before = len(w.bot.log)
    await w.say(ADMIN, "Counselor Mode")
    assert w.got(ADMIN, "is off", before) and not listed() and w.session(V, ADMIN)["status"] == "rejected"
    await w.say(ADMIN, "Counselor Mode")
    assert listed()
    await w.say(V, "Boss · 2 spots")
    await w.tap(ADMIN, f"acc:{w.session(V, ADMIN)['id']}")
    before = len(w.bot.log)
    await w.say(ADMIN, "Counselor Mode")
    assert w.got(ADMIN, "End your open chats", before)
    await w.tap(ADMIN, f"end:{w.session(V, ADMIN)['id']}")
    await w.say(ADMIN, "Counselor Mode")
    assert not listed()
    print("ok  admin counselor mode on and off")

    for text in ("Statistics", "List Counselors", "Remove Counselor"):
        await w.say(ADMIN, text)
    await w.tap(ADMIN, f"rm:{B}")
    assert w.session(U, B)["status"] == "ended"
    await w.say(ADMIN, "Reset User Data")
    await w.say(ADMIN, str(U))
    assert not db.execute("select 1 from users where user_id='21'").fetchone()
    # Cleanup: only conversation, the menu message and lasting notices remain
    async def settle():
        await asyncio.gather(*list(w.bot.screens.tasks))

    def on_screen(uid):
        return list(w.bot.visible.get(uid, {}).values())
    await w.say(61, "/start")
    await w.say(61, "English")
    await w.say(61, "Clean")
    await w.say(61, "Male")
    await w.tap(61, "tp:2")
    await w.tap(61, "tpdone")
    pressed = await w.say(61, "My Requests")
    await w.say(61, "Help")
    await settle()
    assert ("tidy", {"chat_id": 61, "message_id": pressed}, 0) in w.bot.calls
    assert len(on_screen(61)) == 1 and on_screen(61)[0].startswith("Find Counselor:"), on_screen(61)
    await w.say(61, "Urgent Help")
    await w.say(61, "History")
    await settle()
    assert any("immediate danger" in x for x in on_screen(61))
    typed = await w.say(61, "hello?")
    await settle()
    assert ("tidy", {"chat_id": 61, "message_id": typed}, 0) not in w.bot.calls
    print("ok  used menus and button presses are removed; chat and safety text stay")

    # Settings: language, sound, alerts and nickname for both roles
    w.bot.bot.has_topics_enabled = False
    await counselor_signup(w, 71, "Liya", 2)
    await w.say(61, "Settings")
    await w.tap(61, "set:language")
    before = len(w.bot.log)
    await w.tap(61, "lang:Amharic")
    assert w.got(61, "ተቀምጧል", before)
    await w.say(71, "ቅንብሮች")
    await w.tap(71, "lang:Amharic")
    await w.tap(71, "tog:sound")
    await w.tap(61, "tog:alerts")
    w.db.clear()
    assert db.execute("select notify_sound s, language l from counselors where user_id='71'").fetchone() == {"s": False, "l": "Amharic"}
    before = len(w.bot.log)
    await w.say(71, "እገዛ")
    assert w.got(71, "ተማካሪዎቼ", before)
    await w.say(61, "አማካሪ ፈልግ")
    offered = [b.text for row in w.bot.log[-1][2].keyboard for b in row]
    liya = next(x for x in offered if x.startswith("Liya"))
    before = len(w.bot.log)
    await w.say(61, liya)
    assert w.got(71, "አዲስ ጥያቄ", before)
    await w.tap(71, f"acc:{w.session(61, 71)['id']}")
    calls = len(w.bot.calls)
    await w.say(61, "quiet please")
    sent = [k for n, k, _ in w.bot.calls[calls:] if n == "send_message" and "quiet please" in k["text"]][0]
    assert sent["disable_notification"] is True
    await w.tap(61, "set:nickname")
    before = len(w.bot.log)
    await w.say(61, "Liya")
    assert w.got(61, "ተይዟል", before)
    await w.say(61, "Fresh")
    assert w.got(71, "Fresh", before)
    assert db.execute("select nickname n, state s from users where user_id='61'").fetchone() == {"n": "Fresh", "s": None}
    print("ok  settings: language, sound, alerts, nickname")

    # Reporting: reasons, after a chat ends, never to the reported person, review, block
    os.environ["ADMIN_IDS"] = "900"
    sid = w.session(61, 71)["id"]

    def said(since):
        return [(c, x) for c, x, *_ in w.bot.log[since:]]
    before = len(w.bot.log)
    await w.tap(71, f"end:{sid}")
    await w.say(71, "Report")
    await w.tap(71, f"rsn:{sid}:h")
    alerts = sorted(c for c, x in said(before) if x.startswith("Report #"))
    assert alerts == sorted(["900", str(ADMIN)]) and any("Fresh" in x and "Harassment" in x for _, x in said(before)), said(before)
    before = len(w.bot.log)
    await w.tap(71, f"rsn:{sid}:h")
    assert not any(x.startswith("Report #") for _, x in said(before))
    before = len(w.bot.log)
    await w.tap(22, f"rsn:{sid}:o")  # not a participant
    assert not any(x.startswith("Report #") for _, x in said(before))
    rid = db.execute("select id from reports where session_id=%s", (sid,)).fetchone()["id"]
    await w.say(ADMIN, "Reports")
    await w.tap(61, f"rblk:{rid}")  # not an admin
    assert not db.execute("select 1 from blocked").fetchone()
    await w.tap(ADMIN, f"rblk:{rid}")
    assert db.execute("select status s from reports where id=%s", (rid,)).fetchone()["s"] == "resolved"
    before = len(w.bot.log)
    await w.say(61, "Find Counselor")
    await w.say(61, "/start")
    assert w.session(61, 71)["status"] == "ended"
    assert [x for c, x in said(before) if c == "61"] == ["ከአሁን በኋላ ይህን አገልግሎት መጠቀም አይችሉም።"] * 2
    await w.tap(ADMIN, "unblk:61")
    before = len(w.bot.log)
    await w.say(61, "Help")
    assert w.got(61, "አማካሪ ፈልግ", before)
    # a report about an admin goes only to the other admin, who cannot remove them
    db.execute("insert into sessions (user_id,counselor_id,status,started_at) values ('61',%s,'active',now())", (str(ADMIN),))
    w.db.clear()
    boss = w.session(61, ADMIN)["id"]
    before = len(w.bot.log)
    await w.tap(61, f"rsn:{boss}:p")
    assert [c for c, x in said(before) if x.startswith("Report #")] == ["900"]
    markup = [m for c, x, m, _ in w.bot.log[before:] if x.startswith("Report #")][0]
    assert [b.text for b in markup.inline_keyboard[0]] == ["Resolve"]
    before = len(w.bot.log)
    await reports.show(NS(effective_message=w.message(ADMIN)), w.ctx(ADMIN), str(ADMIN))
    assert not any(x.startswith("Report #") for _, x in said(before))
    await w.tap(22, "report:1")  # an old button for someone else's chat only opens the reasons
    await counselor_signup(w, 81, "Temp", 1)
    await w.say(61, "/start")
    w.db.clear()
    db.execute("update sessions set status='ended', ended_at=now() where user_id='61' and status='active'")
    tmp = db.execute("insert into sessions (user_id,counselor_id,status,started_at) values ('61','81','active',now()) "
                     "returning id").fetchone()["id"]
    w.db.clear()
    await w.tap(61, f"rsn:{tmp}:i")
    rid = db.execute("select id from reports where session_id=%s", (tmp,)).fetchone()["id"]
    await w.tap(ADMIN, f"rrm:{rid}")
    assert not db.execute("select 1 from counselors where user_id='81'").fetchone()
    assert db.execute("select status s from sessions where id=%s", (tmp,)).fetchone()["s"] == "ended"
    print("ok  reports: reasons, after end, routing, block and unblock")

    await user_signup(w, 91, "Eraser")
    await counselor_signup(w, 92, "Keeper", 1)
    await counselor_signup(w, 93, "Other", 1)
    await w.say(91, "Keeper · 1 spot")
    await w.tap(92, f"acc:{w.session(91, 92)['id']}")
    await w.say(91, "secret")
    await w.say(91, "Settings")
    await w.tap(91, "wipe:ask")
    assert db.execute("select 1 from users where user_id='91'").fetchone()  # asking deletes nothing
    before = len(w.bot.log)
    await w.tap(91, "wipe:yes")
    assert w.got(92, "Eraser", before) and w.got(91, "/start", before)
    for table in ("users", "user_topics", "messages", "message_links", "waitlist"):
        assert not db.execute(f"select 1 from {table} where user_id='91'").fetchone(), table
    kept = db.execute("select id, status, wiped_at from sessions where user_id='91'").fetchall()
    assert len(kept) == 1 and kept[0]["status"] == "ended" and kept[0]["wiped_at"], kept
    await user_signup(w, 91, "Newname")  # a new account is not linked to the old chat
    assert db.execute("select reportable('91', false) r").fetchone()["r"] == []
    assert [c["name"] for c in db.execute("select reportable('92', true) r").fetchone()["r"]] == [None]
    before = len(w.bot.log)
    await w.say(92, "Report")
    await w.tap(92, f"rsn:{kept[0]['id']}:h")
    alert = [x for c, x, *_ in w.bot.log[before:] if x.startswith("Report #")][0]
    assert "(ID 91)" in alert and "Newname" not in alert and "Eraser" not in alert, alert
    db.execute("update sessions set ended_at = now() - interval '49 hours' where user_id='91'")
    w.db.clear()
    await jobs.sweep(w.ctx(0))
    assert not db.execute("select 1 from sessions where user_id='91'").fetchone()
    await w.tap(91, "wipe:yes")
    await user_signup(w, 91, "Eraser")  # the old nickname is free again
    await w.say(91, "Other · 1 spot")
    await w.tap(91, "wipe:yes")  # with a request still waiting
    assert not db.execute("select 1 from sessions where user_id='91'").fetchone()
    await w.tap(92, "wipe:yes")  # counselors have no such button
    assert db.execute("select 1 from counselors where user_id='92'").fetchone()
    print("ok  delete my data")

    await asyncio.gather(*list(w.bot.screens.tasks))  # let earlier deletions finish first
    # An offline counselor must still find the name change above the new messages
    w.bot.screens.enabled = True
    await user_signup(w, 95, "Before")
    await counselor_signup(w, 96, "Offline", 1)
    await w.say(95, "Offline · 1 spot")
    await w.tap(96, f"acc:{w.session(95, 96)['id']}")
    await w.say(95, "Settings")
    await w.tap(95, "set:nickname")
    await w.say(95, "After")
    await w.say(95, "are you there?")
    await asyncio.gather(*list(w.bot.screens.tasks))
    seen = list(w.bot.visible.get(96, {}).values())
    assert any("Before" in x and "After" in x for x in seen) and any(x.endswith("are you there?") for x in seen), seen
    await w.say(96, "hello")  # even after the counselor's own action
    await asyncio.gather(*list(w.bot.screens.tasks))
    assert any("Before" in x and "After" in x for x in w.bot.visible[96].values())
    await w.say(96, "Settings")
    await w.tap(96, "set:nickname")
    await w.say(96, "Renamed")
    await asyncio.gather(*list(w.bot.screens.tasks))
    await w.say(95, "ok")
    assert any("Offline" in x and "Renamed" in x for x in w.bot.visible[95].values())
    print("ok  name changes stay visible to the other side")

    w.bot.screens.enabled = False
    w.bot.screens.temp.clear()
    calls = len(w.bot.calls)
    await w.say(22, "Help")
    await w.say(22, "History")
    await asyncio.gather(*list(w.bot.screens.tasks))
    assert not [c for c in w.bot.calls[calls:] if c[0] == "tidy"]
    print("ok  CLEAN_CHAT=off removes nothing")

    db.execute((ROOT / "sql/002_security.sql").read_text().replace("to service_role", "to postgres")
               .replace(", anon, authenticated", ""))
    print("ok  admin actions and security script\nALL PASSED")


asyncio.run(main())
