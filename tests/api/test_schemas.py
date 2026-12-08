import json
from pathlib import Path
import pytest
from pydantic import ValidationError
from rutas_duitama.api.schemas import DirectRequest, DirectResponse, PointSchema, ReverseResponse

@pytest.mark.parametrize('value', [1, 1.0, 'true', False])
def test_reverse_approximation_is_a_strict_boolean(value):
    with pytest.raises(ValidationError):
        ReverseResponse(label='Calle ejemplo', approximate=value)

@pytest.mark.parametrize('value', [float('nan'), float('inf'), -float('inf'), '5', True])
def test_schema_rejects_nan_infinity_and_extra_fields(value):
    with pytest.raises(ValidationError):
        PointSchema(lat=value, lon=0)
    with pytest.raises(ValidationError):
        PointSchema(lat=5, lon=-73, secret='key')

@pytest.mark.parametrize('limit', [301, 0, 500.0, '500', True])
def test_walk_limit_is_literal(limit):
    with pytest.raises(ValidationError):
        DirectRequest(origin={'lat':5,'lon':-73}, destination={'lat':5.1,'lon':-73}, max_walk_m=limit)

@pytest.mark.parametrize('limit', [300,500,800])
def test_allowed_walk_limits(limit):
    assert DirectRequest(origin={'lat':5,'lon':-73}, destination={'lat':5.1,'lon':-73}, max_walk_m=limit).max_walk_m == limit

def test_response_has_no_time_or_secret():
    examples = json.loads((Path(__file__).resolve().parents[2] / 'docs/contracts/direct-planner-v1/examples.json').read_text())
    for response in examples['direct_responses']:
        validated = DirectResponse.model_validate(response)
        assert validated.model_dump(mode='json') == response
        assert not any(word in json.dumps(response) for word in ['duration','api_key','travel_time'])

@pytest.mark.parametrize('field,value', [('schema_version', True), ('schema_version', 1.0)])
def test_response_version_requires_integer(field, value):
    example = json.loads((Path(__file__).resolve().parents[2] / 'docs/contracts/direct-planner-v1/examples.json').read_text())['direct_responses'][1]
    example[field] = value
    with pytest.raises(ValidationError):
        DirectResponse.model_validate(example)

@pytest.mark.parametrize('mutate', ['legs_order', 'secret', 'infinite_line', 'duplicate_pattern', 'wrong_bus_pattern', 'reverse_positions', 'validity'])
def test_response_rejects_invalid_journeys(mutate):
    example = json.loads((Path(__file__).resolve().parents[2] / 'docs/contracts/direct-planner-v1/examples.json').read_text())['direct_responses'][0]
    alt = example['alternatives'][0]
    if mutate == 'legs_order':
        alt['legs'].reverse()
        alt['legs'][0], alt['legs'][1] = alt['legs'][1], alt['legs'][0]
    elif mutate == 'secret':
        alt['api_key'] = 'never-send-this'
    elif mutate == 'infinite_line':
        alt['legs'][1]['geometry']['coordinates'][0][0] = float('inf')
    elif mutate == 'duplicate_pattern':
        example['alternatives'].append(alt)
    elif mutate == 'wrong_bus_pattern':
        alt['legs'][1]['provenance']['pattern_id'] = 'A2-1'
    elif mutate == 'reverse_positions':
        alt['alighting']['position']['distance_m'] = 0.0
    elif mutate == 'validity':
        alt['boarding']['stopping_validity'] = 'verified'
    with pytest.raises(ValidationError):
        DirectResponse.model_validate(example)

def test_settings_secret_is_not_in_repr(monkeypatch):
    from rutas_duitama.settings import Settings
    monkeypatch.setenv('ORS_API_KEY', 'private-test-token')
    monkeypatch.setenv('API_ALLOWED_ORIGINS', 'http://localhost:5173,https://example.org')
    monkeypatch.setenv('CATALOG_DIRECTORY', 'custom/catalog')
    settings = Settings.from_env()
    assert settings.ors_api_key == 'private-test-token'
    assert 'private-test-token' not in repr(settings)
    assert settings.api_allowed_origins == ('http://localhost:5173', 'https://example.org')
    assert settings.catalog_directory == Path('custom/catalog')

@pytest.mark.parametrize('origin', ['*', 'https://x/path', 'https://user:password@x', 'ftp://x'])
def test_settings_rejects_nonorigin_cors(monkeypatch, origin):
    from rutas_duitama.settings import Settings
    monkeypatch.setenv('API_ALLOWED_ORIGINS', origin)
    with pytest.raises(ValueError):
        Settings.from_env()

def test_all_other_examples_validate():
    from rutas_duitama.api.schemas import HealthResponse, PlacesRequest, PlacesResponse, ErrorResponse
    examples = json.loads((Path(__file__).resolve().parents[2] / 'docs/contracts/direct-planner-v1/examples.json').read_text())
    HealthResponse.model_validate(examples['health'])
    PlacesRequest.model_validate(examples['places_request'])
    PlacesResponse.model_validate(examples['places_response'])
    DirectRequest.model_validate(examples['direct_request'])
    for error in examples['errors']:
        ErrorResponse.model_validate(error['body'])
