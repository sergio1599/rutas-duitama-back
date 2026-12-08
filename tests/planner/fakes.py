import asyncio
from rutas_duitama.domain import Walk
from rutas_duitama.geometry import distance_m


class FakeWalking:
    def __init__(self, response=None):
        self.response = response
        self.calls = []
        self.active = self.peak = self.cancelled = 0

    async def walk(self, start, end):
        self.calls.append((start, end))
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await asyncio.sleep(0)
            if self.response:
                return await self.response(start, end)
            return Walk((start, end), distance_m(start, end), 'fake')
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        finally:
            self.active -= 1
