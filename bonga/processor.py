"""Handles different people in parallel, and each person's updates strictly in order."""
import asyncio
import logging
import time

from telegram.ext import BaseUpdateProcessor

from .db import calls

log = logging.getLogger("bonga.speed")


async def measured(coroutine):
    """Log how long one update took, and how much of that was the database."""
    stats, start = [0, 0.0], time.perf_counter()
    token = calls.set(stats)
    try:
        await coroutine
    finally:
        calls.reset(token)
        log.info("handled in %d ms (database: %d calls, %d ms)",
                 (time.perf_counter() - start) * 1000, stats[0], stats[1] * 1000)


class PerUserProcessor(BaseUpdateProcessor):
    def __init__(self, limit=64):
        super().__init__(limit)
        self.locks = {}  # user id -> [lock, number of updates using it]

    async def do_process_update(self, update, coroutine):
        user = getattr(update, "effective_user", None)
        if not user:
            await measured(coroutine)
            return
        entry = self.locks.setdefault(user.id, [asyncio.Lock(), 0])
        entry[1] += 1
        try:
            async with entry[0]:
                await measured(coroutine)
        finally:
            entry[1] -= 1
            if not entry[1]:
                del self.locks[user.id]

    async def initialize(self):
        pass

    async def shutdown(self):
        pass
