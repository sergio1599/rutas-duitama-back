"""Calculate walking geometry using a local Valhalla graph."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import partial

from rutas_duitama.domain import Point, Walk
from rutas_duitama.geometry import distance_m
from rutas_duitama.planning import PLACE_SNAP_LIMIT_M
from .base import ProviderError
from .cache import TTLCache


def _decode_shape(shape: str) -> tuple[Point, ...]:
    coordinates = [0, 0]
    values = iter(shape)
    points = []
    while (first := next(values, None)) is not None:
        for index, digit in enumerate((first, None)):
            delta = shift = 0
            digit = next(values) if digit is None else digit
            while True:
                value = ord(digit) - 63
                if not 0 <= value <= 63 or shift > 30:
                    raise ValueError('invalid polyline')
                delta |= (value & 31) << shift
                if value < 32:
                    break
                shift += 5
                digit = next(values)
            coordinates[index] += ~(delta >> 1) if delta & 1 else delta >> 1
        points.append(Point(coordinates[0] / 1e6, coordinates[1] / 1e6))
    return tuple(points)


class ValhallaWalkingProvider:
    def __init__(self, config_path):
        from valhalla import Actor, ValhallaError
        self._actor = Actor(config_path)
        self._error_type = ValhallaError
        self._workers = ThreadPoolExecutor(max_workers=1)
        self._cache = TTLCache()

    def close(self):
        self._workers.shutdown(cancel_futures=True)

    def _route(self, start, end):
        locations = [
            {'lat': point.lat, 'lon': point.lon, 'radius': PLACE_SNAP_LIMIT_M,
             'search_cutoff': PLACE_SNAP_LIMIT_M}
            for point in (start, end)
        ]
        try:
            result = self._actor.route({
                'locations': locations, 'costing': 'pedestrian', 'directions_type': 'none',
            })
        except self._error_type as error:
            if error.code in (170, 171, 442, 443):
                raise ProviderError('no_path') from None
            raise ProviderError('unavailable') from None
        try:
            points = _decode_shape(result['trip']['legs'][0]['shape'])
            if len(points) == 1:
                points = (points[0], points[0])
            if not points:
                raise ValueError('empty polyline')
            metres = sum(distance_m(a, b) for a, b in zip(points, points[1:]))
        except (IndexError, KeyError, ValueError, TypeError, StopIteration):
            raise ProviderError('invalid_response') from None
        return Walk(points, metres, 'valhalla')

    async def walk(self, start, end):
        async def load():
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(self._workers, partial(self._route, start, end))
        return await self._cache.get_or_create((start, end), load)
