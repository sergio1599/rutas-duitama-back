import json
import httpx
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from rutas_duitama.api.app import create_app
from rutas_duitama.domain import CatalogSnapshot, Pattern, Point, Walk, Place
from rutas_duitama.geometry import distance_m
from rutas_duitama.providers.base import ProviderError
from rutas_duitama.providers.ors import OrsWalkingProvider
from rutas_duitama.settings import Settings

PREFIX = '/api/v1'
QUERY = {'origin': {'lat': .001, 'lon': .002}, 'destination': {'lat': .001, 'lon': .008}}

def snapshot(_):
    points = (Point(0,0), Point(0,.01))
    pattern = Pattern('test', 'T', 1, None, points, (0., distance_m(*points)), 'a'*64, 'b'*64)
    return CatalogSnapshot((pattern,), 'c'*64, 'd'*40, (-.01,-.01,.02,.01))

class Walking:
    def __init__(self, failure=None): self.failure = failure
    async def walk(self, start, end):
        if self.failure: raise self.failure
        return Walk((start,end), distance_m(start,end), 'fixture')

class Places:
    async def search(self, query, coverage):
        return (Place('fixture','Illustrative',Point(0,.002)),)

def client(**kwargs):
    return TestClient(create_app(Settings(), catalog_loader=snapshot, **kwargs))

def test_health_without_key():
    with client() as c:
        assert c.get(PREFIX+'/health').json()['providers'] == {'places':False,'walking':False}
        assert c.post(PREFIX+'/journeys/direct',json=QUERY).status_code == 503
        assert c.post(PREFIX+'/places/search',json={'query':'Duitama'}).status_code == 503

def test_reverse_label_is_additive_and_search_only_injection_still_works():
    class Reversible(Places):
        async def reverse(self, point):
            assert point == Point(0, .002)
            return 'Calle ejemplo'
    with client(places=Reversible()) as c:
        response = c.post(PREFIX+'/places/reverse', json={'point':{'lat':0.,'lon':.002}})
        assert response.status_code == 200
        assert response.json() == {'schema_version':1,'label':'Calle ejemplo','approximate':True}
        assert c.post(PREFIX+'/places/reverse',json={'point':{'lat':True,'lon':0.}}).status_code == 422
    with client(places=Places()) as c:
        assert c.post(PREFIX+'/places/search',json={'query':'Duitama'}).status_code == 200
        assert c.post(PREFIX+'/places/reverse',json={'point':{'lat':0.,'lon':.002}}).status_code == 503

def test_direct_response_three_legs_and_provenance():
    with client(walking=Walking(),places=Places()) as c:
        response = c.post(PREFIX+'/journeys/direct',json=QUERY)
        assert response.status_code == 200
        result = response.json()
        a = result['alternatives'][0]
        assert [leg['kind'] for leg in a['legs']] == ['walk','bus','walk']
        assert a['legs'][1]['provenance']['source_sha256'] == 'a'*64
        endpoint = a['boarding']['walking_endpoint']
        assert [endpoint['lon'],endpoint['lat']] == a['legs'][0]['geometry']['coordinates'][-1]
        assert a['boarding']['access_validity'] == 'unverified'
        assert result['operational_validity'] == 'unverified'
        assert c.post(PREFIX+'/places/search',json={'query':'Duitama'}).json()['places'][0]['id'] == 'fixture'

def test_schema_and_catalog_version_match():
    with client(walking=Walking()) as c:
        assert c.get(PREFIX+'/health').json()['catalog'] == c.post(PREFIX+'/journeys/direct',json=QUERY).json()['catalog']
    saved = json.loads(Path('docs/contracts/direct-planner-v1/openapi.json').read_text())
    assert create_app(Settings()).openapi() == saved

@pytest.mark.parametrize('kind,status', [('timeout',503),('unavailable',503),('rate_limited',503),('invalid_response',503),('no_path',200)])
def test_failure_outcomes_and_status_codes(kind,status):
    with client(walking=Walking(ProviderError(kind))) as c:
        r = c.post(PREFIX+'/journeys/direct',json=QUERY)
        assert r.status_code == status
        if status == 200: assert r.json()['outcome'] == 'no_direct'

def test_cors_allowlist():
    app = create_app(Settings(api_allowed_origins=(
        'http://localhost:5173', 'https://rutas-duitama-front.amplify.app',
    )),catalog_loader=snapshot)
    with TestClient(app) as c:
        headers = {'Origin':'http://localhost:5173','Access-Control-Request-Method':'POST'}
        assert c.options(PREFIX+'/journeys/direct',headers=headers).headers['access-control-allow-origin'] == headers['Origin']
        headers['Origin'] = 'https://rutas-duitama-front.amplify.app'
        assert c.options(PREFIX+'/journeys/direct',headers=headers).headers['access-control-allow-origin'] == headers['Origin']
        headers['Origin'] = 'https://feature-i18n-7abc--rutas-duitama-front.amplify.app'
        assert c.options(PREFIX+'/journeys/direct',headers=headers).headers['access-control-allow-origin'] == headers['Origin']
        headers['Origin']='https://untrusted.example'
        assert 'access-control-allow-origin' not in c.options(PREFIX+'/journeys/direct',headers=headers).headers
        headers['Origin']='https://rutas-duitama-front.amplify.app.attacker.example'
        assert 'access-control-allow-origin' not in c.options(PREFIX+'/journeys/direct',headers=headers).headers

def test_startup_rejects_corrupt_catalog():
    def broken(_): raise ValueError('corrupt catalog')
    with pytest.raises(ValueError,match='corrupt catalog'):
        with TestClient(create_app(Settings(),catalog_loader=broken)): pass


def test_planning_deadline_returns_504(monkeypatch):
    import asyncio
    import rutas_duitama.api.app as module
    from rutas_duitama.planner import DirectPlanner
    class ShortPlanner(DirectPlanner):
        def __init__(self,*args): super().__init__(*args,deadline_s=.01)
    class SlowWalking:
        async def walk(self,start,end): await asyncio.sleep(1)
    monkeypatch.setattr(module,'DirectPlanner',ShortPlanner)
    with client(walking=SlowWalking()) as c:
        assert c.post(PREFIX+'/journeys/direct',json=QUERY).status_code == 504

def test_verified_results_survive_partial_failure():
    from dataclasses import replace
    def two_patterns(path):
        cat = snapshot(path)
        other = replace(cat.patterns[0],id='other',points=(Point(.0001,0),Point(.0001,.01)))
        return replace(cat,patterns=(cat.patterns[0],other))
    class Partial:
        async def walk(self,start,end):
            if start.lat == .0001 or end.lat == .0001: raise ProviderError('unavailable')
            return Walk((start,end),distance_m(start,end),'fixture')
    with TestClient(create_app(Settings(),catalog_loader=two_patterns,walking=Partial())) as c:
        r = c.post(PREFIX+'/journeys/direct',json=QUERY)
        assert r.status_code == 200
        assert r.json()['alternatives'] and r.json()['provider_incomplete']


@pytest.mark.parametrize('mode,outcome,status', [('all_gap', 'no_direct', 200), ('partial_gap', 'ready', 200), ('technical', None, 503)])
def test_real_walking_adapter_endpoint_gaps_are_not_provider_outage(mode, outcome, status):
    from dataclasses import replace
    def two_patterns(path):
        cat = snapshot(path)
        other = replace(cat.patterns[0], id='other', points=(Point(.0001,0),Point(.0001,.01)))
        return replace(cat, patterns=(cat.patterns[0],other))
    def handler(request):
        if mode == 'technical':
            return httpx.Response(503)
        coords = json.loads(request.content)['coordinates']
        gap = mode == 'all_gap' or any(p[1] == .0001 for p in coords)
        if gap:
            coords = [[p[0] + .0002, p[1]] for p in coords]
        metres = distance_m(Point(coords[0][1], coords[0][0]), Point(coords[-1][1], coords[-1][0])) + 50
        return httpx.Response(200, json={'type':'FeatureCollection','features':[{'type':'Feature','geometry':{'type':'LineString','coordinates':coords},'properties':{'summary':{'distance':metres}}}]})
    import asyncio
    upstream = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        with TestClient(create_app(Settings(), catalog_loader=two_patterns, walking=OrsWalkingProvider(upstream, 'test-key'))) as c:
            response = c.post(PREFIX+'/journeys/direct', json=QUERY)
            assert response.status_code == status
            if outcome:
                result = response.json()
                assert result['outcome'] == outcome
                assert result['provider_incomplete'] is False
                assert bool(result['alternatives']) == (outcome == 'ready')
    finally:
        asyncio.run(upstream.aclose())



def test_production_transport_pool_has_four_connections(monkeypatch):
    import httpx
    import rutas_duitama.api.app as module
    original = httpx.AsyncHTTPTransport
    created = []
    def transport(**kwargs):
        instance = original(**kwargs)
        created.append(instance)
        return instance
    monkeypatch.setattr(module.httpx,'AsyncHTTPTransport',transport)
    with client():
        assert len(created) == 1
        assert created[0]._pool._max_connections == 4
        assert created[0]._pool._max_keepalive_connections == 4
    assert not created[0]._pool.connections
