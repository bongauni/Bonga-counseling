"""All database access. Tests swap SupabaseDB for a Postgres class with the same methods."""
import asyncio
import os


class SupabaseDB:
    def __init__(self):
        from supabase import create_client
        self.client = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])

    async def _run(self, query):
        return (await asyncio.to_thread(query.execute)).data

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

    async def one(self, table, **eq):
        rows = await self.select(table, eq, limit=1)
        return rows[0] if rows else None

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
