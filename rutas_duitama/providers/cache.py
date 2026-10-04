"""Bounded success cache with exact keys and coalesced asynchronous loads."""
import asyncio
from collections import OrderedDict
import math
from time import monotonic
from threading import RLock


class TTLCache:
    def __init__(self, max_entries=256, ttl_seconds=300, clock=monotonic):
        if type(max_entries) is not int or max_entries <= 0 or not math.isfinite(ttl_seconds) or ttl_seconds <= 0:
            raise ValueError('invalid cache limits')
        self._max_entries = max_entries
        self._ttl = ttl_seconds
        self._clock = clock
        self._entries = OrderedDict()
        self._guard = RLock()
        # Fixed stripes avoid an unbounded table of per-query locks.
        self._locks = tuple(asyncio.Lock() for _ in range(32))

    def _expire(self):
        now = self._clock()
        for key in tuple(self._entries):
            if self._entries[key][0] <= now:
                del self._entries[key]

    def get(self, key):
        with self._guard:
            self._expire()
            entry = self._entries.get(key)
            if entry is None:
                return None
            self._entries.move_to_end(key)
            return entry[1]

    def set(self, key, value):
        with self._guard:
            self._expire()
            self._entries[key] = (self._clock() + self._ttl, value)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    async def get_or_create(self, key, factory):
        value = self.get(key)
        if value is not None:
            return value
        async with self._locks[hash(key) % len(self._locks)]:
            value = self.get(key)
            if value is None:
                value = await factory()
                self.set(key, value)
            return value
