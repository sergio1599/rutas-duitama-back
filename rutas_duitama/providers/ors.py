"""HeiGIT hosted ORS adapters; no geometric fallback or automatic retry."""
import math
import logging
from contextvars import ContextVar
import httpx

from rutas_duitama.domain import Coverage, Place, Point, Walk
from rutas_duitama.geometry import distance_m
from .base import ProviderError, walking_request_guard
from .cache import TTLCache

WALK_URL = 'https://api.heigit.org/openrouteservice/v2/directions/foot-walking/geojson'
SEARCH_URL = 'https://api.heigit.org/pelias/v1/search'
REVERSE_URL = 'https://api.heigit.org/pelias/v1/reverse'

_private_request = ContextVar('ors_private_request', default=False)


class _PrivateHttpxLog(logging.Filter):
    def filter(self, record):
        if _private_request.get():
            record.msg = 'ORS HTTP request completed'
            record.args = ()
        return True


_private_httpx_log = _PrivateHttpxLog()


def _number(value):
    if type(value) not in (float, int):
        raise ValueError('invalid number')
    try:
        number = float(value)
    except OverflowError:
        raise ValueError('invalid number') from None
    if not math.isfinite(number):
        raise ValueError('invalid number')
    return number


def _point(coordinates):
    if not isinstance(coordinates, list) or len(coordinates) != 2:
        raise ValueError('invalid coordinates')
    lon, lat = map(_number, coordinates)
    if not -180 <= lon <= 180 or not -90 <= lat <= 90:
        raise ValueError('invalid coordinates')
    return Point(lat, lon)


class _OrsProvider:
    def __init__(self, client: httpx.AsyncClient, key: str | None):
        self._client = client
        self._key = key.strip() if key else None
        self._cache = TTLCache()
        # HTTPX emits complete GET URLs at INFO. Redact only our task's call;
        # unrelated clients retain their normal records and logger levels.
        logging.getLogger('httpx').addFilter(_private_httpx_log)

    async def _request(self, method, url, **kwargs):
        if not self._key:
            raise ProviderError('unconfigured')
        token = _private_request.set(True)
        try:
            try:
                response = await self._client.request(method, url, headers={'Authorization': self._key, 'Accept': 'application/geo+json'}, timeout=8.0, follow_redirects=False, **kwargs)
            except httpx.TimeoutException:
                raise ProviderError('timeout') from None
            except httpx.HTTPError:
                raise ProviderError('unavailable') from None
        finally:
            _private_request.reset(token)
        if response.status_code == 429:
            raise ProviderError('rate_limited')
        if response.status_code != 200:
            # A bare 404 can also denote an unsupported endpoint.
            if method == 'POST' and response.status_code in (400, 404):
                try:
                    code = response.json().get('error', {}).get('code')
                except (ValueError, AttributeError):
                    code = None
                if type(code) is int and code in (2009, 2010):
                    raise ProviderError('no_path')
            raise ProviderError('unavailable')
        try:
            return response.json()
        except ValueError:
            raise ProviderError('invalid_response') from None


class OrsWalkingProvider(_OrsProvider):
    def __init__(self, client: httpx.AsyncClient, key: str | None, *, max_snap_m: int = 15):
        super().__init__(client, key)
        self._max_snap_m = max_snap_m

    async def walk(self, start: Point, end: Point) -> Walk:
        async def load():
            # The cache can queue a load after the planner admits this walk.
            if guard := walking_request_guard.get():
                guard()
            data = await self._request('POST', WALK_URL, json={'coordinates': [[start.lon, start.lat], [end.lon, end.lat]], 'instructions': False})
            try:
                if data['type'] != 'FeatureCollection' or len(data['features']) != 1:
                    raise ValueError('invalid route collection')
                feature = data['features'][0]
                if feature['geometry']['type'] != 'LineString':
                    raise ValueError('invalid route geometry')
                points = tuple(_point(p) for p in feature['geometry']['coordinates'])
                metres = _number(feature['properties']['summary']['distance'])
                # ORS can report a singleton for a genuinely zero-length walk.
                # Preserve its snapped point; never synthesize a connector.
                if len(points) == 1 and metres == 0:
                    points = (points[0], points[0])
                if len(points) < 2 or metres < 0:
                    raise ValueError('invalid route')
                start_gap, end_gap = distance_m(start, points[0]), distance_m(end, points[-1])
                if distance_m(start, points[-1]) + distance_m(end, points[0]) + 1e-6 < start_gap + end_gap:
                    raise ValueError('reversed route')
                geometry_bound = sum(distance_m(a, b) for a, b in zip(points, points[1:]))
                if metres + 1 < geometry_bound:
                    raise ValueError('invalid route distance')
                # A valid route snapped too far away cannot connect these
                # points. Reject it without treating it as a provider outage.
                if max(start_gap, end_gap) > self._max_snap_m:
                    raise ProviderError('no_path')
                return Walk(points, metres, 'openrouteservice')
            except (KeyError, TypeError, ValueError, IndexError):
                raise ProviderError('invalid_response') from None
        async def load_outcome():
            try:
                return await load()
            except ProviderError as error:
                if error.kind != 'no_path':
                    raise
                return 'no_path'

        outcome = await self._cache.get_or_create((start, end), load_outcome)
        if outcome == 'no_path':
            raise ProviderError('no_path')
        return outcome


class OrsPlacesProvider(_OrsProvider):
    async def reverse(self, point: Point) -> str | None:
        # Labels describe nearby geometry, never a replacement for the query point.
        # Do not cache GPS/map points: their labels are ephemeral UI enrichment.
        data = await self._request('GET', REVERSE_URL, params={
            'point.lat': point.lat, 'point.lon': point.lon, 'size': 5,
            'boundary.circle.radius': .1, 'layers': 'address,street'})
        try:
            if data['type'] != 'FeatureCollection' or not isinstance(data['features'], list):
                raise ValueError('invalid reverse collection')
            candidates = []
            for feature in data['features']:
                if feature['geometry']['type'] != 'Point':
                    raise ValueError('invalid reverse geometry')
                nearby = _point(feature['geometry']['coordinates'])
                properties = feature['properties']
                label = properties['label']
                if not isinstance(label, str) or not label.strip():
                    raise ValueError('invalid reverse label')
                gap = distance_m(point, nearby)
                if properties['layer'] in ('address', 'street') and gap <= 100:
                    candidates.append((gap, label.strip()))
            return min(candidates)[1] if candidates else None
        except (KeyError, TypeError, ValueError, IndexError):
            raise ProviderError('invalid_response') from None

    async def search(self, query: str, coverage: Coverage) -> tuple[Place, ...]:
        query = query.strip()
        if not 3 <= len(query) <= 120:
            raise ValueError('invalid query')
        min_lon, min_lat, max_lon, max_lat = coverage
        async def load():
            data = await self._request('GET', SEARCH_URL, params={'text': query, 'size': 5, 'boundary.rect.min_lon': min_lon, 'boundary.rect.min_lat': min_lat, 'boundary.rect.max_lon': max_lon, 'boundary.rect.max_lat': max_lat})
            try:
                if data['type'] != 'FeatureCollection' or not isinstance(data['features'], list):
                    raise ValueError('invalid places collection')
                places = []
                ids = set()
                for feature in data['features']:
                    if feature['geometry']['type'] != 'Point':
                        raise ValueError('invalid place geometry')
                    point = _point(feature['geometry']['coordinates'])
                    properties = feature['properties']
                    identifier, label = properties['gid'], properties['label']
                    if not isinstance(identifier, str) or not identifier.strip() or not isinstance(label, str) or not label.strip():
                        raise ValueError('invalid place label')
                    if min_lon <= point.lon <= max_lon and min_lat <= point.lat <= max_lat and identifier not in ids:
                        places.append(Place(identifier, label, point))
                        ids.add(identifier)
                    if len(places) == 5:
                        break
                return tuple(places)
            except (KeyError, TypeError, ValueError, IndexError):
                raise ProviderError('invalid_response') from None
        return await self._cache.get_or_create((query, coverage), load)
