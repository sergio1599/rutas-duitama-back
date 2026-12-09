import asyncio
import json
import logging
from pathlib import Path
import httpx
import pytest
from rutas_duitama.domain import Point
from rutas_duitama.providers.base import ProviderError
from rutas_duitama.providers.ors import OrsPlacesProvider, OrsWalkingProvider

A, B = Point(5.82, -73.03), Point(5.821, -73.03)
COVERAGE = (-73.1, 5.7, -72.9, 5.9)
KEY = 'private-test-key'


def fixture(name):
    return json.loads((Path(__file__).parent / 'fixtures' / 'ors' / name).read_text())


def walk(handler, key=KEY):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await OrsWalkingProvider(client, key).walk(A, B)
    return asyncio.run(run())


def test_foot_walking_direction_and_headers():
    def handler(request):
        assert request.method == 'POST'
        assert request.url == 'https://api.heigit.org/openrouteservice/v2/directions/foot-walking/geojson'
        assert request.headers['Authorization'] == KEY
        assert json.loads(request.content)['coordinates'] == [[A.lon, A.lat], [B.lon, B.lat]]
        assert request.extensions['timeout'] == dict(connect=8, read=8, write=8, pool=8)
        return httpx.Response(200, json=fixture('walk.json'))
    result = walk(handler)
    assert result.points == (A, B)
    assert result.distance_m == 112
    assert result.provider == 'openrouteservice'


def test_search_submit_not_autocomplete():
    async def run():
        requests = []
        def handler(request):
            requests.append(request)
            assert request.url.path == '/pelias/v1/search'
            assert request.url.params['text'] == 'Parque Duitama'
            assert request.url.params['size'] == '5'
            assert request.url.params['boundary.rect.min_lon'] == '-73.1'
            assert request.headers['Authorization'] == KEY
            assert 'api_key' not in request.url.params
            return httpx.Response(200, json=fixture('places.json'))
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = OrsPlacesProvider(client, KEY)
            first = await provider.search(' Parque Duitama ', COVERAGE)
            assert first[0].point == A
            assert len(first) == 1
            assert await provider.search('Parque Duitama', COVERAGE) == first
            assert len(requests) == 1
    asyncio.run(run())


@pytest.mark.parametrize('coordinates', [[[-73.03, 5.821], [-73.03, 5.82]], [[-73.03, 5.83], [-73.03, 5.821]], [[-73.03, 5.82], [-73.03, 5.83]]])
def test_inverted_or_far_endpoints_rejected(coordinates):
    data = fixture('walk.json')
    data['features'][0]['geometry']['coordinates'] = coordinates
    with pytest.raises(ProviderError, match='invalid_response'):
        walk(lambda _: httpx.Response(200, json=data))


@pytest.mark.parametrize('endpoint', [0, 1])
@pytest.mark.parametrize('gap_m,kind', [(14.999, None), (15.001, 'no_path')])
def test_well_formed_endpoint_gap_is_unusable_not_outage(endpoint, gap_m, kind):
    import math
    data = fixture('walk.json')
    data['features'][0]['geometry']['coordinates'][endpoint][1] += math.degrees(gap_m / 6371008.8)
    data['features'][0]['properties']['summary']['distance'] = 150
    if kind:
        with pytest.raises(ProviderError, match=kind):
            walk(lambda _: httpx.Response(200, json=data))
    else:
        result = walk(lambda _: httpx.Response(200, json=data))
        assert len(result.points) == 2


@pytest.mark.parametrize('distance', [-1, 50, float('nan')])
def test_far_endpoint_does_not_hide_invalid_distance(distance):
    data = fixture('walk.json')
    data['features'][0]['geometry']['coordinates'][0][1] -= .001
    data['features'][0]['properties']['summary']['distance'] = distance
    with pytest.raises(ProviderError, match='invalid_response'):
        walk(lambda _: httpx.Response(200, content=json.dumps(data)))


def test_far_reversed_geometry_remains_invalid_response():
    data = fixture('walk.json')
    data['features'][0]['geometry']['coordinates'] = [[B.lon, B.lat + .001], [A.lon, A.lat - .001]]
    data['features'][0]['properties']['summary']['distance'] = 500
    with pytest.raises(ProviderError, match='invalid_response'):
        walk(lambda _: httpx.Response(200, json=data))


def test_shorter_walk_to_far_snapped_endpoint_is_unusable_not_an_outage():
    data = fixture('walk.json')
    feature = data['features'][0]
    feature['geometry']['coordinates'][-1][1] = 5.82055
    feature['properties']['summary']['distance'] = 61.2
    with pytest.raises(ProviderError, match='no_path'):
        walk(lambda _: httpx.Response(200, json=data))


def test_repeated_unusable_walk_does_not_consume_provider_quota():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(404, json={'error': {'code': 2010}})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = OrsWalkingProvider(client, KEY)
            for _ in range(3):
                with pytest.raises(ProviderError, match='no_path'):
                    await provider.walk(A, B)

    asyncio.run(run())
    assert len(requests) == 1


@pytest.mark.parametrize('endpoint', [0, 1])
def test_exact_fifteen_metre_gap_is_accepted(endpoint):
    import math
    async def run():
        start, end = Point(0, 0), Point(.001, 0)
        coords = [[0, 0], [0, .001]]
        coords[endpoint][0] = math.degrees(15 / 6371008.8)
        data = fixture('walk.json')
        data['features'][0]['geometry']['coordinates'] = coords
        data['features'][0]['properties']['summary']['distance'] = 150
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=data))) as client:
            result = await OrsWalkingProvider(client, KEY).walk(start, end)
            assert result.points[endpoint].lon == coords[endpoint][0]
    asyncio.run(run())


def test_far_endpoint_does_not_hide_malformed_geometry():
    data = fixture('walk.json')
    data['features'][0]['geometry']['coordinates'] = [[A.lon, A.lat - .001], [None, B.lat]]
    with pytest.raises(ProviderError, match='invalid_response'):
        walk(lambda _: httpx.Response(200, json=data))


@pytest.mark.parametrize('distance', [float('inf'), float('nan'), -1, 50, True, '112'])
def test_nonfinite_distance_rejected(distance):
    data = fixture('walk.json')
    data['features'][0]['properties']['summary']['distance'] = distance
    with pytest.raises(ProviderError, match='invalid_response'):
        walk(lambda _: httpx.Response(200, content=json.dumps(data)))


@pytest.mark.parametrize('status,body,kind', [(429, {'error': {'code': 2009}}, 'rate_limited'), (503, {'error': {'code': 2009}}, 'unavailable'), (404, {}, 'unavailable'), (400, {'error': {'code': 2009}}, 'no_path'), (404, {'error': {'code': 2010}}, 'no_path'), (200, {}, 'invalid_response')])
def test_no_path_is_not_provider_outage(status, body, kind):
    with pytest.raises(ProviderError, match=kind):
        walk(lambda _: httpx.Response(status, json=body))


def test_timeout_and_malformed():
    for handler, kind in [(lambda _: httpx.Response(200, content='not JSON'), 'invalid_response'), (lambda _: (_ for _ in ()).throw(httpx.ReadTimeout('private data')), 'timeout')]:
        with pytest.raises(ProviderError, match=kind) as caught:
            walk(handler)
        assert caught.value.__cause__ is None


def test_unconfigured_never_requests():
    with pytest.raises(ProviderError, match='unconfigured'):
        walk(lambda _: pytest.fail('network called'), key=None)


def test_directional_cache_success_only():
    async def run():
        calls = []
        def handler(request):
            calls.append(1)
            if len(calls) == 1:
                return httpx.Response(429)
            coords = json.loads(request.content)['coordinates']
            data = fixture('walk.json')
            data['features'][0]['geometry']['coordinates'] = coords
            return httpx.Response(200, json=data)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = OrsWalkingProvider(client, KEY)
            with pytest.raises(ProviderError):
                await provider.walk(A, B)
            await provider.walk(A, B)
            await provider.walk(A, B)
            await provider.walk(B, A)
            assert len(calls) == 3
    asyncio.run(run())


def test_logs_contain_no_coordinates_or_key(caplog):
    with pytest.raises(ProviderError) as caught:
        walk(lambda _: httpx.Response(404, json={'error': {'message': KEY + '5.82 -73.03'}}))
    assert str(caught.value) == 'unavailable'
    assert KEY not in caplog.text
    assert '5.82' not in caplog.text
    assert '-73.03' not in caplog.text


def test_search_logs_at_info_are_private(caplog):
    caplog.set_level(logging.INFO)
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=fixture('places.json')))) as client:
            await OrsPlacesProvider(client, KEY).search('private street name', COVERAGE)
    asyncio.run(run())
    for secret in (KEY, 'private', '-73.1', '5.7'):
        assert secret not in caplog.text


def test_unrelated_httpx_logs_unchanged(caplog):
    caplog.set_level(logging.INFO)
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=fixture('places.json')))) as client:
            await OrsPlacesProvider(client, KEY).search('Parque', COVERAGE)
            await client.get('https://example.org/public')
    asyncio.run(run())
    assert 'https://example.org/public' in caplog.text
    assert 'ORS HTTP request completed' in caplog.text


@pytest.mark.parametrize('coordinates', [[[True, 5.82], [-73.03, 5.821]], [[-73.03, 91], [-73.03, 5.821]], [[-73.03], [-73.03, 5.821]], [[-73.03, 5.82, 1], [-73.03, 5.821]], [[-73.03, '5.82'], [-73.03, 5.821]]])
def test_malformed_route_points(coordinates):
    data = fixture('walk.json')
    data['features'][0]['geometry']['coordinates'] = coordinates
    with pytest.raises(ProviderError, match='invalid_response'):
        walk(lambda _: httpx.Response(200, json=data))


def test_places_maximum_five_and_finite():
    async def run():
        data = fixture('places.json')
        data['features'] = [dict(data['features'][0], properties={'gid': str(i), 'label': 'Place'}) for i in range(8)]
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=data))) as client:
            assert len(await OrsPlacesProvider(client, KEY).search('Parque', COVERAGE)) == 5
        data['features'][0]['geometry']['coordinates'] = [None, 5.82]
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=data))) as client:
            with pytest.raises(ProviderError, match='invalid_response'):
                await OrsPlacesProvider(client, KEY).search('Parque', COVERAGE)
    asyncio.run(run())


def test_reversed_route_with_both_endpoints_within_tolerance():
    async def run():
        nearby = Point(A.lat + .00005, A.lon)
        data = fixture('walk.json')
        data['features'][0]['geometry']['coordinates'] = [[nearby.lon, nearby.lat], [A.lon, A.lat]]
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=data))) as client:
            with pytest.raises(ProviderError, match='invalid_response'):
                await OrsWalkingProvider(client, KEY).walk(A, nearby)
    asyncio.run(run())


def test_snapped_endpoints_retained_without_connector():
    data = fixture('walk.json')
    data['features'][0]['geometry']['coordinates'][0][0] += .00005
    result = walk(lambda _: httpx.Response(200, json=data))
    assert result.points[0] != A
    assert len(result.points) == 2


def test_route_distance_cannot_be_less_than_geometry_geodesic_bound():
    data = fixture('walk.json')
    data['features'][0]['geometry']['coordinates'].insert(1, [-73.031, 5.8205])
    with pytest.raises(ProviderError, match='invalid_response'):
        walk(lambda _: httpx.Response(200, json=data))


@pytest.mark.parametrize('field', ['distance', 'coordinate'])
def test_oversized_json_integer_is_invalid_response(field):
    data = fixture('walk.json')
    if field == 'distance':
        data['features'][0]['properties']['summary']['distance'] = 10 ** 400
    else:
        data['features'][0]['geometry']['coordinates'][0][0] = 10 ** 400
    with pytest.raises(ProviderError, match='invalid_response'):
        walk(lambda _: httpx.Response(200, json=data))


def singleton_walk(data, end=A):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, content=json.dumps(data)))) as client:
            return await OrsWalkingProvider(client, KEY).walk(A, end)
    return asyncio.run(run())


def test_coincident_zero_distance_singleton_preserves_provider_point():
    result = singleton_walk(fixture('singleton.json'))
    snapped = Point(A.lat, A.lon + .0000015)
    assert snapped != A
    assert result.points == (snapped, snapped)
    assert result.distance_m == 0
    assert result.provider == 'openrouteservice'


def test_singleton_accepts_distinct_endpoints_snapped_to_the_same_point():
    result = singleton_walk(fixture('singleton.json'), Point(A.lat + .000001, A.lon))
    assert result.points[0] == result.points[1]
    assert result.distance_m == 0


def test_singleton_rejects_distinct_endpoint_outside_snap_limit():
    with pytest.raises(ProviderError, match='no_path'):
        singleton_walk(fixture('singleton.json'), B)


@pytest.mark.parametrize('distance', [1, .000001, -1, float('nan'), float('inf'), '0', None, True, 10 ** 400])
def test_singleton_rejects_nonzero_or_invalid_distance(distance):
    data = fixture('singleton.json')
    data['features'][0]['properties']['summary']['distance'] = distance
    with pytest.raises(ProviderError, match='invalid_response'):
        singleton_walk(data)


def test_singleton_far_provider_point_is_no_path():
    data = fixture('singleton.json')
    data['features'][0]['geometry']['coordinates'] = [[-73.03, 5.821]]
    with pytest.raises(ProviderError, match='no_path'):
        singleton_walk(data)


@pytest.mark.parametrize('coordinates', [[-73.03, 91], [None, 5.82], [float('nan'), 5.82], [-73.03, '5.82'], [True, 5.82], [-73.03], [-73.03, 5.82, 0], [10 ** 400, 5.82]])
def test_singleton_rejects_malformed_provider_point(coordinates):
    data = fixture('singleton.json')
    data['features'][0]['geometry']['coordinates'] = [coordinates]
    with pytest.raises(ProviderError, match='invalid_response'):
        singleton_walk(data)

