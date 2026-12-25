"""All database access, with an in-memory cache in front.

The cache assumes ONE running copy of the bot: every write goes through it and clears what it touched.
Tests swap SupabaseDB for a Postgres class with the same methods."""
import os
import time

CACHED = {"users", "counselors", "sessions", "topics", "user_topics", "counselor_topics"}
READ_ONLY_RPC = {"list_counselors", "free_spots"}
RPC_CHANGES = ("users", "counselors", "sessions", "user_topics", "counselor_topics")
TTL = 60  # seconds; bounds staleness after a manual edit in the Supabase dashboard
MAX_ENTRIES = 5000


class CachedDB:
    def __init__(self, inner):
        self.inner = inner
        self.cache = {}
        self.version = dict.fromkeys(CACHED, 0)

    def clear(self, *tables):
        for table in tables or CACHED:
            if table in CACHED:
                self.version[table] += 1
                for key in [k for k in self.cache if k[0] == table]:
                    del self.cache[key]

    async def select(self, table, eq=None, order=None, desc=False, limit=None):
        if table not in CACHED:
            return await self.inner.select(table, eq, order, desc, limit)
        key = (table, tuple(sorted((eq or {}).items())), order, desc, limit)
        hit = self.cache.get(key)
        if hit and hit[0] > time.monotonic():
            return [dict(row) for row in hit[1]]
        version = self.version[table]
        rows = await self.inner.select(table, eq, order, desc, limit)
        if version == self.version[table]:  # no write happened while we were reading
            if len(self.cache) >= MAX_ENTRIES:
                self.cache.clear()
            self.cache[key] = (time.monotonic() + TTL, [dict(row) for row in rows])
        return rows

    async def one(self, table, **eq):
        rows = await self.select(table, eq, limit=1)
        return rows[0] if rows else None

    async def _write(self, tables, call):
        self.clear(*tables)
        try:
            return await call
        finally:
            self.clear(*tables)

    async def insert(self, table, row):
        return await self._write((table,), self.inner.insert(table, row))

    async def upsert(self, table, row):
        await self._write((table,), self.inner.upsert(table, row))

    async def update(self, table, values, **eq):
        await self._write((table,), self.inner.update(table, values, **eq))

    async def delete(self, table, **eq):
        await self._write((table,), self.inner.delete(table, **eq))

    async def touch(self, table, values, **eq):
        """Update columns the bot never reads back (message timestamps), keeping the cache."""
        await self.inner.update(table, values, **eq)

    async def rpc(self, name, **params):
        if name in READ_ONLY_RPC:
            return await self.inner.rpc(name, **params)
        return await self._write(RPC_CHANGES, self.inner.rpc(name, **params))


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
