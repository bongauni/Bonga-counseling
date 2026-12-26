"""All database access, with an in-memory cache in front.

The cache assumes ONE running copy of the bot: every write goes through it and clears what it touched.
Tests swap SupabaseDB for a Postgres class with the same methods."""
import contextvars
import os
import time

CACHED = {"blocked", "users", "counselors", "sessions", "topics", "user_topics", "counselor_topics"}
READ_ONLY_RPC = {"list_counselors", "free_spots", "reportable"}
RPC_CHANGES = {  # which cached tables each database function can change
    "create_request": ("sessions",), "file_report": (), "purge_wiped": ("sessions",), "block_user": ("blocked", "sessions", "counselors"),
    "close_request": ("sessions",), "expire_requests": ("sessions",),
    "due_reminders": (), "end_session": ("sessions", "counselors"), "accept_request": ("sessions", "counselors"),
    "remove_counselor": ("sessions", "counselors", "counselor_topics"),
    "reset_user": ("sessions", "counselors", "users", "user_topics")}
TTL = 3600  # seconds. After editing rows by hand in Supabase, restart the bot
MAX_ENTRIES = 5000
calls = contextvars.ContextVar("db_calls", default=None)  # [count, seconds] for the update being handled


async def timed(call):
    start = time.perf_counter()
    try:
        return await call
    finally:
        stats = calls.get()
        if stats is not None:
            stats[0] += 1
            stats[1] += time.perf_counter() - start


class CachedDB:
    def __init__(self, inner):
        self.inner = inner
        self.cache = {}
        self.version = dict.fromkeys(CACHED, 0)

    def clear(self, *tables, row=None):
        """Forget cached reads of these tables. With row (known column values of what changed), keep
        reads that asked for a different value, such as another person's records."""
        for table in tables or CACHED:
            if table in CACHED:
                self.version[table] += 1
                for key in [k for k in self.cache if k[0] == table]:
                    if not row or all(row.get(column, value) == value for column, value in key[1]):
                        del self.cache[key]

    async def select(self, table, eq=None, order=None, desc=False, limit=None):
        if table not in CACHED:
            return await timed(self.inner.select(table, eq, order, desc, limit))
        key = (table, tuple(sorted((eq or {}).items())), order, desc, limit)
        hit = self.cache.get(key)
        if hit and hit[0] > time.monotonic():
            return [dict(row) for row in hit[1]]
        version = self.version[table]
        rows = await timed(self.inner.select(table, eq, order, desc, limit))
        if version == self.version[table]:  # no write happened while we were reading
            if len(self.cache) >= MAX_ENTRIES:
                self.cache.clear()
            self.cache[key] = (time.monotonic() + TTL, [dict(row) for row in rows])
        return rows

    async def one(self, table, **eq):
        rows = await self.select(table, eq, limit=1)
        return rows[0] if rows else None

    async def _write(self, tables, call, row=None):
        self.clear(*tables, row=row)
        try:
            return await timed(call)
        finally:
            self.clear(*tables, row=row)

    async def insert(self, table, row):
        return await self._write((table,), self.inner.insert(table, row), row)

    async def upsert(self, table, row):
        await self._write((table,), self.inner.upsert(table, row), {k: row[k] for k in list(row)[:1]})

    async def update(self, table, values, **eq):
        await self._write((table,), self.inner.update(table, values, **eq), eq)

    async def delete(self, table, **eq):
        await self._write((table,), self.inner.delete(table, **eq), eq)

    async def touch(self, table, values, **eq):
        """Update columns the bot never reads back (message timestamps), keeping the cache."""
        await timed(self.inner.update(table, values, **eq))

    async def rpc(self, name, **params):
        if name in READ_ONLY_RPC:
            return await timed(self.inner.rpc(name, **params))
        return await self._write(RPC_CHANGES.get(name, CACHED), self.inner.rpc(name, **params))


class SupabaseDB:
    def __init__(self, client):
        self.client = client

    @classmethod
    async def create(cls):
        from supabase import acreate_client
        return cls(await acreate_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"]))

    async def _run(self, query):
        return (await query.execute()).data

    @staticmethod
    def _where(query, eq):
        for key, value in (eq or {}).items():
            query = query.eq(key, value)
        return query

    async def select(self, table, eq=None, order=None, desc=False, limit=None):
        q = self._where(self.client.table(table).select("*"), eq)
        if order:
            q = q.order(order, desc=desc)
        if limit:
            q = q.limit(limit)
        return await self._run(q)

    async def insert(self, table, row):
        return (await self._run(self.client.table(table).insert(row)))[0]

    async def upsert(self, table, row):
        await self._run(self.client.table(table).upsert(row))

    async def update(self, table, values, **eq):
        await self._run(self._where(self.client.table(table).update(values), eq))

    async def delete(self, table, **eq):
        await self._run(self._where(self.client.table(table).delete(), eq))

    async def rpc(self, name, **params):
        return await self._run(self.client.rpc(name, params))
