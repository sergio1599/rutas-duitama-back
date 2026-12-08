"""Shared wire fixtures, audited bus clips, and real API serialization offline."""
import json
import http.client
from copy import deepcopy
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from rutas_duitama.api.app import create_app
from rutas_duitama.api.schemas import DirectRequest, DirectResponse, ErrorResponse, HealthResponse, OptionsResponse, PlacesRequest, PlacesResponse, ReverseRequest, ReverseResponse
from rutas_duitama.catalog import load_catalog
from rutas_duitama.domain import Point, Position, Walk
from rutas_duitama.geometry import candidate_positions, clip_pattern, distance_m
from rutas_duitama.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / 'docs/contracts/direct-planner-v1'
EXAMPLES = json.loads((CONTRACT / 'examples.json').read_text())
HISTORY = json.loads((CONTRACT / 'historical-examples.json').read_text())
OPTIONS = json.loads((CONTRACT / 'options-examples.json').read_text())


@pytest.mark.parametrize('status_phrase', ['Unprocessable Entity', 'Unprocessable Content'])
def test_openapi_contract_is_independent_of_python_422_phrase(monkeypatch, status_phrase):
    monkeypatch.setitem(http.client.responses, 422, status_phrase)
    saved = json.loads((CONTRACT / 'openapi.json').read_text())
    assert create_app(Settings()).openapi() == saved


def test_shared_examples_roundtrip_through_strict_backend_and_openapi():
    pairs = [(HealthResponse, EXAMPLES['health']), (PlacesRequest, EXAMPLES['places_request']),
             (PlacesResponse, EXAMPLES['places_response']), (DirectRequest, EXAMPLES['direct_request'])]
    pairs += [(DirectResponse, response) for response in EXAMPLES['direct_responses']]
    pairs += [(ErrorResponse, error['body']) for error in EXAMPLES['errors']]
    pairs += [(ReverseRequest, EXAMPLES['reverse_request'])]
    pairs += [(ReverseResponse, body) for body in EXAMPLES['reverse_responses']]
    for schema, body in pairs:
        assert schema.model_validate(body).model_dump() == body
    saved = json.loads((CONTRACT / 'openapi.json').read_text())
    assert create_app(Settings()).openapi() == saved
    assert {r['outcome'] for r in EXAMPLES['direct_responses']} == {'ready', 'no_direct', 'outside_coverage', 'points_too_close'}
    assert {e['status'] for e in EXAMPLES['errors']} == {422, 503, 504}


@pytest.mark.parametrize('name', ['historical_clip', 'repeated_occurrence'])
def test_shared_historical_clip_matches_audited_vertices_and_provenance(name):
    fixture = HISTORY[name]
    snapshot = load_catalog(ROOT / 'data/derived/catalog')
    pattern = next(p for p in snapshot.patterns if p.id == fixture['pattern_id'])
    response = DirectResponse.model_validate(fixture['response'])
    alternative = response.alternatives[0]
    first, last = fixture['vertex_indexes']
    bus = alternative.legs[1]
    assert bus.geometry.coordinates == [[p.lon, p.lat] for p in pattern.points[first:last + 1]]
    assert bus.provenance.source_sha256 == pattern.source_sha256
    assert bus.provenance.geometry_sha256 == pattern.geometry_sha256
    positions = [Position(**{**s.position.model_dump(), 'point': Point(**s.position.point.model_dump())}) for s in (alternative.boarding, alternative.alighting)]
    assert clip_pattern(pattern, *positions) == pattern.points[first:last + 1]
    if name == 'repeated_occurrence':
        assert pattern.points[first] == pattern.points[last]
        candidates = candidate_positions(pattern, pattern.points[first], 0).positions
        assert any(p.distance_m == pattern.cumulative_m[first] for p in candidates)
        assert any(p.distance_m == pattern.cumulative_m[last] for p in candidates)
        assert alternative.alighting.position.distance_m > alternative.boarding.position.distance_m


class FixtureWalking:
    async def walk(self, start, end):
        return Walk((start, end), distance_m(start, end), 'test-only')


def test_actual_api_plans_historical_catalog_with_only_test_provider_injected():
    with TestClient(create_app(Settings(), walking=FixtureWalking())) as client:
        health = client.get('/api/v1/health').json()
        assert health['catalog'] == EXAMPLES['health']['catalog']
        response = client.post('/api/v1/journeys/direct', json=HISTORY['historical_clip']['query'])
        assert response.status_code == 200
        result = DirectResponse.model_validate(response.json())
        assert result.outcome == 'ready'
        assert all([leg.kind for leg in a.legs] == ['walk', 'bus', 'walk'] for a in result.alternatives)


def test_options_examples_match_the_live_api_and_historical_bus_clips():
    query = OPTIONS['options_request']
    assert DirectRequest.model_validate(query).model_dump() == query
    for body in OPTIONS['options_responses']:
        assert OptionsResponse.model_validate(body).model_dump() == body
    assert {r['outcome'] for r in OPTIONS['options_responses']} == {
        'ready', 'no_journey', 'outside_coverage', 'points_too_close',
    }

    from tests.api.fixture_server import app
    with TestClient(app) as client:
        partial = client.post('/api/v1/places/search', json={'query': 'transbordo'}).json()['places']
        assert {place['label']: place['point'] for place in partial} == {
            'Origen transbordo': query['origin'], 'Destino transbordo': query['destination'],
        }
        assert client.post('/api/v1/places/search', json={'query': 'inventado'}).json()['places'] == []
        for query_name, endpoint in [('Origen transbordo', 'origin'), ('Destino transbordo', 'destination')]:
            places = client.post('/api/v1/places/search', json={'query': query_name}).json()['places']
            assert places[0]['point'] == query[endpoint]
        response = client.post('/api/v1/journeys/options', json=query)
        assert response.status_code == 200
        assert response.json() == OPTIONS['options_responses'][0]
        result = OptionsResponse.model_validate(response.json())
        assert {option.kind for option in result.alternatives} == {'direct', 'transfer'}
        patterns = {pattern.id: pattern for pattern in app.state.catalog.patterns}
        for option in result.alternatives:
            if option.kind == 'direct':
                continue
            for section, bus in ((option.first, option.legs[1]), (option.second, option.legs[3])):
                pattern = patterns[section.pattern_id]
                assert bus.provenance.source_sha256 == pattern.source_sha256
                assert bus.provenance.geometry_sha256 == pattern.geometry_sha256
                assert section.route_code == pattern.route_code and section.direction == pattern.direction
                positions = [
                    Position(stop.position.segment_index, stop.position.fraction, stop.position.distance_m,
                             Point(**stop.position.point.model_dump()))
                    for stop in (section.boarding, section.alighting)
                ]
                assert bus.geometry.coordinates == [[p.lon, p.lat] for p in clip_pattern(pattern, *positions)]


@pytest.mark.parametrize('fault', ['leg_order', 'pattern_reference', 'walk_endpoint', 'bus_endpoint', 'gap'])
def test_options_schema_rejects_mismatched_transfer_geometry(fault):
    body = deepcopy(OPTIONS['options_responses'][0])
    transfer = next(option for option in body['alternatives'] if option['kind'] == 'transfer')
    if fault == 'leg_order':
        transfer['legs'][1], transfer['legs'][2] = transfer['legs'][2], transfer['legs'][1]
    elif fault == 'pattern_reference':
        transfer['legs'][1]['provenance']['pattern_id'] = transfer['second']['pattern_id']
    elif fault == 'walk_endpoint':
        transfer['legs'][2]['geometry']['coordinates'][0][1] += .0001
    elif fault == 'bus_endpoint':
        transfer['legs'][3]['geometry']['coordinates'][0][1] += .0001
    else:
        transfer['second']['boarding']['gap_m'] += 1
    with pytest.raises(ValidationError):
        OptionsResponse.model_validate(body)

def test_public_landmark_demo_has_direct_and_transfer_options():
    from tests.api.fixture_server import app

    with TestClient(app) as client:
        points = {}
        for text, label, endpoint in (
            ('exito', 'Éxito', 'origin'),
            ('nuevo terminal', 'Nuevo Terminal', 'destination'),
        ):
            places = client.post('/api/v1/places/search', json={'query': text}).json()['places']
            assert [place['label'] for place in places] == [label]
            points[endpoint] = places[0]['point']
        response = client.post('/api/v1/journeys/options', json={**points, 'max_walk_m': 500})
        assert response.status_code == 200
        alternatives = response.json()['alternatives']
        direct_codes = [option['journey']['route_code'] for option in alternatives if option['kind'] == 'direct']
        assert {'A10', 'A11'} <= set(direct_codes)
        assert len(direct_codes) == len(set(direct_codes))
        kinds = [option['kind'] for option in alternatives]
        assert 'transfer' in kinds
        assert kinds == sorted(kinds)
