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

from bonga import jobs, router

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

    async def rpc(self, name, **params):
        args = ",".join(f"{k} => %s" for k in params)
        return self.q(f"select {name}({args}) as r", list(params.values()))[0]["r"]


class Bot:
    def __init__(self):
        self.log, self.n, self.threads = [], 100, 0
        self.bot = NS(has_topics_enabled=False)

    async def send_message(self, chat_id, text, reply_markup=None, message_thread_id=None):
        self.n += 1
        self.log.append((str(chat_id), text, reply_markup, message_thread_id))
        return NS(message_id=self.n)

    async def copy_message(self, chat_id, from_chat, message_id, message_thread_id=None):
        self.log.append((str(chat_id), f"copy from {from_chat}", None, message_thread_id))

    async def edit_message_text(self, text, chat_id=None, message_id=None):
        self.log.append((str(chat_id), text, None, None))

    async def create_forum_topic(self, chat_id, name):
        self.threads += 1
        return NS(message_thread_id=self.threads)

    async def edit_forum_topic(self, chat_id, thread, name=None):
        pass


class World:
    def __init__(self):
        self.db, self.bot, self.data = PgDB(), Bot(), {}

    def ctx(self, uid):
        return NS(bot=self.bot, application=NS(bot_data={"db": self.db}), user_data=self.data.setdefault(uid, {}))

    async def say(self, uid, text, thread=None, username=None, **media):
        async def reply_text(t, reply_markup=None):
            await self.bot.send_message(uid, t, reply_markup)
        msg = NS(text=text, caption=None, chat_id=uid, message_id=1, message_thread_id=thread,
                 reply_text=reply_text, **media)
        up = NS(message=msg, effective_message=msg, effective_user=NS(id=uid, username=username))
        await (router.start if text == "/start" else router.message)(up, self.ctx(uid))

    async def tap(self, uid, data):
        async def reply_text(t, reply_markup=None):
            await self.bot.send_message(uid, t, reply_markup)

        async def nothing(*a, **k):
            pass

        async def edit(t, **k):
            await self.bot.send_message(uid, t)
        msg = NS(reply_text=reply_text, message_thread_id=None)
        query = NS(data=data, answer=nothing, edit_message_text=edit, edit_message_reply_markup=nothing,
                   message=msg, from_user=NS(id=uid))
        await router.callback(NS(callback_query=query, effective_message=msg, effective_user=NS(id=uid)),
                              self.ctx(uid))

    def got(self, uid, part, since=0):
        return any(c == str(uid) and part in t for c, t, *_ in self.bot.log[since:])

    def session(self, user, counselor):
        rows = self.db.q("select * from sessions where user_id=%s and counselor_id=%s order by id desc",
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
    db.execute(schema)
    db.execute(schema)  # safe to run twice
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
    assert w.got(B, "Musa: hi from musa", before)
    await w.tap(B, f"switch:{w.session(V, B)['id']}")
    before = len(w.bot.log)
    await w.say(B, "hello musa")
    assert w.got(V, f"copy from {B}", before) and not w.got(U, "copy", before)
    await w.tap(B, f"end:{w.session(V, B)['id']}")
    before = len(w.bot.log)
    await w.say(B, "are you there")
    assert w.got(B, "Not sent", before) and not w.got(U, "copy", before)
    print("ok  switching, and nothing is sent after the selected chat ends")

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
    db.execute((ROOT / "sql/002_security.sql").read_text().replace("to service_role", "to postgres")
               .replace(", anon, authenticated", ""))
    print("ok  admin actions and security script\nALL PASSED")


asyncio.run(main())
