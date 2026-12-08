"""Shared wire fixtures, audited bus clips, and real API serialization offline."""
import json
import http.client
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from rutas_duitama.api.app import create_app
from rutas_duitama.api.schemas import DirectRequest, DirectResponse, ErrorResponse, HealthResponse, PlacesRequest, PlacesResponse, ReverseRequest, ReverseResponse
from rutas_duitama.catalog import load_catalog
from rutas_duitama.domain import Point, Position, Walk
from rutas_duitama.geometry import candidate_positions, clip_pattern, distance_m
from rutas_duitama.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / 'docs/contracts/direct-planner-v1'
EXAMPLES = json.loads((CONTRACT / 'examples.json').read_text())
HISTORY = json.loads((CONTRACT / 'historical-examples.json').read_text())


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
