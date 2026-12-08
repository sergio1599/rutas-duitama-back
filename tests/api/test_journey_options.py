import asyncio
from dataclasses import asdict, replace
import json

import httpx
import pytest
from fastapi.testclient import TestClient

import rutas_duitama.api.app as api
from rutas_duitama.domain import Point, Walk
from rutas_duitama.geometry import distance_m
from rutas_duitama.providers.base import ProviderError
from rutas_duitama.providers.ors import OrsWalkingProvider
from rutas_duitama.settings import Settings
from tests.planner.fakes import FakeWalking
from tests.planner.test_planner import pattern
from tests.planner.test_transfers import DESTINATION, ORIGIN, transfer_catalog


OPTIONS = '/api/v1/journeys/options'
DIRECT = '/api/v1/journeys/direct'
QUERY = {'origin': asdict(ORIGIN), 'destination': asdict(DESTINATION), 'max_walk_m': 300}


def direct_pattern(route_code, lat, direction=1):
    return replace(pattern(f'{route_code}-{direction}', points=(Point(lat, 0), Point(lat, .016))),
                   route_code=route_code, direction=direction, source_sha256='e'*64, geometry_sha256='f'*64)


def client(provider, direct=()):
    snapshot = transfer_catalog()
    snapshot = replace(snapshot, patterns=(*snapshot.patterns, *direct),
                       catalog_sha256='a'*64, source_commit='b'*40)
    return TestClient(api.create_app(Settings(), catalog_loader=lambda _: snapshot, walking=provider))


def test_mixed_results_preserve_both_modes_and_the_direct_contract():
    direct = (direct_pattern('D1', .002), direct_pattern('D2', .002), direct_pattern('D3', .002))
    with client(FakeWalking(), direct) as http:
        response = http.post(OPTIONS, json=QUERY)
        legacy = http.post(DIRECT, json=QUERY).json()
    assert response.status_code == 200
    result = response.json()
    assert result['outcome'] == 'ready'
    assert result['catalog'] == legacy['catalog']
    assert [option['kind'] for option in result['alternatives']] == ['direct'] * 3 + ['transfer'] * 3
    direct, _, _, transfer, _, _ = result['alternatives']
    assert direct == {'kind': 'direct', 'journey': legacy['alternatives'][0]}
    assert [leg['kind'] for leg in legacy['alternatives'][0]['legs']] == ['walk', 'bus', 'walk']
    assert 'kind' not in legacy['alternatives'][0]
    assert [leg['kind'] for leg in transfer['legs']] == ['walk', 'bus', 'walk', 'bus', 'walk']
    assert (transfer['first']['route_code'], transfer['second']['route_code']) == ('A1', 'B2')
    assert (transfer['first']['operator'], transfer['second']['operator']) == ('Operador A', 'Operador B')
    assert transfer['first']['operational_validity'] == transfer['second']['operational_validity'] == 'unverified'
    assert transfer['legs'][1]['provenance']['pattern_id'] == 'A1-1'
    assert transfer['legs'][3]['provenance']['geometry_sha256'] == 'd'*64
    middle = transfer['legs'][2]['geometry']['coordinates']
    for section, stop, endpoint in [('first', 'alighting', middle[0]), ('second', 'boarding', middle[-1])]:
        suggested = transfer[section][stop]
        point = suggested['walking_endpoint']
        assert [point['lon'], point['lat']] == endpoint
        assert suggested['access_validity'] == suggested['stopping_validity'] == 'unverified'


def test_options_keep_the_best_direction_for_each_of_up_to_six_direct_routes():
    direct = tuple(direct_pattern(f'D{i}', .002) for i in range(1, 8))
    direct += (direct_pattern('D1', .0015, direction=2),)
    with client(FakeWalking(), direct) as http:
        response = http.post(OPTIONS, json=QUERY)
    assert response.status_code == 200
    alternatives = response.json()['alternatives']
    assert [option['kind'] for option in alternatives] == ['direct'] * 6 + ['transfer'] * 3
    assert [option['journey']['pattern_id'] for option in alternatives[:6]] == [
        'D1-2', 'D2-1', 'D3-1', 'D4-1', 'D5-1', 'D6-1',
    ]
    direct_walks = [
        sum(leg['distance_m'] for leg in option['journey']['legs'] if leg['kind'] == 'walk')
        for option in alternatives[:6]
    ]
    transfer_walks = [
        sum(leg['distance_m'] for leg in option['legs'] if leg['kind'] == 'walk')
        for option in alternatives[6:]
    ]
    assert transfer_walks[0] < direct_walks[0] < direct_walks[-1]
    assert direct_walks == sorted(direct_walks)
    assert transfer_walks == sorted(transfer_walks)


def test_only_transfer_is_ready():
    with client(FakeWalking()) as http:
        response = http.post(OPTIONS, json=QUERY)
        legacy = http.post(DIRECT, json=QUERY)
    assert response.status_code == 200
    assert [option['kind'] for option in response.json()['alternatives']] == ['transfer']
    assert legacy.json()['outcome'] == 'no_direct'


def test_direct_survives_an_unavailable_transfer_walk():
    async def walk(start, end):
        if start != ORIGIN and end != DESTINATION:
            raise ProviderError('unavailable')
        return Walk((start, end), distance_m(start, end), 'fixture')

    with client(FakeWalking(walk), (direct_pattern('D1', .002),)) as http:
        response = http.post(OPTIONS, json=QUERY)
    assert response.status_code == 200
    assert response.json()['provider_incomplete']
    assert [option['kind'] for option in response.json()['alternatives']] == ['direct']


@pytest.mark.parametrize('kind,status', [('no_path', 200), ('unavailable', 503)])
def test_empty_has_a_distinct_outcome_only_when_provider_checks_completed(kind, status):
    async def walk(start, end):
        raise ProviderError(kind)

    with client(FakeWalking(walk), (direct_pattern('D1', .002),)) as http:
        response = http.post(OPTIONS, json=QUERY)
    assert response.status_code == status
    if status == 200:
        assert response.json()['outcome'] == 'no_journey'
        assert not response.json()['alternatives']
        assert not response.json()['provider_incomplete']
    else:
        assert response.json() == {'code': 'provider_unavailable', 'message': 'Provider unavailable.'}


def ors_walk_response(request):
    coordinates = json.loads(request.content)['coordinates']
    start, end = (Point(lat, lon) for lon, lat in coordinates)
    return httpx.Response(200, json={
        'type': 'FeatureCollection',
        'features': [{
            'type': 'Feature',
            'geometry': {'type': 'LineString', 'coordinates': coordinates},
            'properties': {'summary': {'distance': distance_m(start, end)}},
        }],
    })


def test_rate_limit_stops_both_modes_until_a_new_request():
    limited = True
    calls = 0
    calls_at_limit = 0

    async def walk(request):
        nonlocal calls, calls_at_limit
        calls += 1
        if limited:
            await asyncio.sleep(0)
            if not calls_at_limit:
                calls_at_limit = calls
            return httpx.Response(429)
        return ors_walk_response(request)

    upstream = httpx.AsyncClient(transport=httpx.MockTransport(walk))
    direct = tuple(direct_pattern(f'D{i}', .002) for i in range(12))
    with client(OrsWalkingProvider(upstream, 'test-key'), direct) as http:
        response = http.post(OPTIONS, json=QUERY)
        limited_calls = calls
        limited = False
        result = http.post(OPTIONS, json=QUERY).json()
        http.portal.call(upstream.aclose)
    assert response.status_code == 429
    assert response.json()['code'] == 'provider_rate_limited'
    assert limited_calls == calls_at_limit
    assert 1 <= limited_calls <= 4
    assert result['outcome'] == 'ready'
    assert {option['kind'] for option in result['alternatives']} == {'direct', 'transfer'}


def test_rate_limit_preserves_direct_walks_already_in_flight():
    both_direct_legs_sent = asyncio.Event()
    limited = asyncio.Event()
    direct_endpoints = set()
    calls_at_limit = 0

    async def walk(start, end):
        nonlocal calls_at_limit
        if start.lat == .002 or end.lat == .002:
            direct_endpoints.add(start == ORIGIN)
            if len(direct_endpoints) == 2:
                both_direct_legs_sent.set()
            await asyncio.wait_for(limited.wait(), 1)
            return Walk((start, end), distance_m(start, end), 'fixture')
        await asyncio.wait_for(both_direct_legs_sent.wait(), 1)
        if not calls_at_limit:
            calls_at_limit = len(provider.calls)
        limited.set()
        raise ProviderError('rate_limited')

    provider = FakeWalking(walk)
    direct = tuple(direct_pattern(f'D{i}', .002) for i in range(12))
    with client(provider, direct) as http:
        response = http.post(OPTIONS, json=QUERY)
    assert response.status_code == 200
    assert response.json()['provider_incomplete']
    assert 'direct' in {option['kind'] for option in response.json()['alternatives']}
    assert len(provider.calls) == calls_at_limit


@pytest.mark.parametrize('destination,outcome', [(Point(1, 1), 'outside_coverage'),
                                                (Point(0, .0001), 'points_too_close')])
def test_early_outcomes_do_not_start_walks(destination, outcome):
    provider = FakeWalking()
    with client(provider) as http:
        response = http.post(OPTIONS, json={**QUERY, 'destination': asdict(destination)})
    assert response.status_code == 200
    assert response.json()['outcome'] == outcome and not response.json()['search_limited']
    assert not provider.calls


def test_combined_search_shares_four_provider_slots():
    transfer_started = asyncio.Event()

    async def delayed(start, end):
        if start.lat != .002 and end.lat != .002:
            transfer_started.set()
        await transfer_started.wait()
        await asyncio.sleep(.005)
        return Walk((start, end), distance_m(start, end), 'fixture')

    provider = FakeWalking(delayed)
    direct = tuple(direct_pattern(f'D{i}', .002) for i in range(12))
    with client(provider, direct) as http:
        response = http.post(OPTIONS, json=QUERY)
    assert response.status_code == 200
    assert len(provider.calls) == 36
    assert provider.peak == 4
    assert provider.active == 0


@pytest.mark.parametrize('fast_mode', [None, 'direct', 'transfer'])
def test_shared_deadline_drains_walks_and_preserves_ready_alternatives(monkeypatch, fast_mode):
    monkeypatch.setattr(api, 'OPTIONS_DEADLINE_S', .12, raising=False)

    async def walk(start, end):
        touches_direct_pattern = start.lat == .002 or end.lat == .002
        fast = (fast_mode == 'direct' and touches_direct_pattern and
                (start == ORIGIN or end == DESTINATION)) or (
                fast_mode == 'transfer' and not touches_direct_pattern)
        if not fast:
            await asyncio.Event().wait()
        return Walk((start, end), distance_m(start, end), 'fixture')

    provider = FakeWalking(walk)
    direct = tuple(direct_pattern(f'D{i}', .002) for i in range(3))
    with client(provider, direct) as http:
        response = http.post(OPTIONS, json=QUERY)
    if fast_mode is None:
        assert response.status_code == 504
        assert response.json()['code'] == 'planning_timeout'
    else:
        assert response.status_code == 200
        assert response.json()['search_limited']
        assert response.json()['provider_incomplete']
        assert {option['kind'] for option in response.json()['alternatives']} == {fast_mode}
    assert provider.active == 0 and provider.cancelled > 0


def test_disconnecting_the_http_caller_cancels_pending_walks():
    async def scenario():
        walk_started = asyncio.Event()

        async def walk(start, end):
            walk_started.set()
            await asyncio.Event().wait()

        provider = FakeWalking(walk)
        app = client(provider, (direct_pattern('D1', .002),)).app
        scope = {
            'type': 'http', 'asgi': {'version': '3.0'}, 'http_version': '1.1',
            'scheme': 'http', 'method': 'POST', 'path': OPTIONS,
            'headers': [(b'content-type', b'application/json')], 'query_string': b'',
        }
        incoming = asyncio.Queue()
        incoming.put_nowait({'type': 'http.request', 'body': json.dumps(QUERY).encode()})

        async def send(message):
            pass

        async with app.router.lifespan_context(app):
            request = asyncio.create_task(app(scope, incoming.get, send))
            await asyncio.wait_for(walk_started.wait(), 1)
            incoming.put_nowait({'type': 'http.disconnect'})
            await asyncio.wait_for(request, .5)
        assert provider.active == 0 and provider.cancelled > 0

    asyncio.run(scenario())
