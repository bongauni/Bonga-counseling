"""Handles different people in parallel, and each person's updates strictly in order."""
import asyncio

from telegram.ext import BaseUpdateProcessor


class PerUserProcessor(BaseUpdateProcessor):
    def __init__(self, limit=64):
        super().__init__(limit)
        self.locks = {}  # user id -> [lock, number of updates using it]

    async def do_process_update(self, update, coroutine):
        user = getattr(update, "effective_user", None)
        if not user:
            await coroutine
            return
        entry = self.locks.setdefault(user.id, [asyncio.Lock(), 0])
        entry[1] += 1
        try:
            async with entry[0]:
                await coroutine
        finally:
            entry[1] -= 1
            if not entry[1]:
                del self.locks[user.id]

    async def initialize(self):
        pass

    async def shutdown(self):
        pass
