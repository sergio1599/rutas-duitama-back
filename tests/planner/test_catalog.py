import hashlib
import json
from pathlib import Path
import pytest
from rutas_duitama.catalog import load_catalog, CATALOG_SHA256

DIRECTORY = Path(__file__).resolve().parents[2] / 'data/derived/catalog'

def test_all_52_hashes_and_identities():
    snapshot = load_catalog(DIRECTORY)
    records = json.loads((DIRECTORY / 'catalog.json').read_bytes())['routes']
    assert len(snapshot.patterns) == 52
    assert snapshot.catalog_sha256 == CATALOG_SHA256 == '25b86d8364f25f4867ba35e9ac917b7150cf23212d546025e9427da8f0729c68'
    for pattern, record in zip(snapshot.patterns, records):
        assert (pattern.id, pattern.route_code, pattern.direction) == (record['id'], record['route_code'], record['direction'])
        assert pattern.geometry_sha256 == hashlib.sha256((DIRECTORY / record['geometry']['file']).read_bytes()).hexdigest()
        assert pattern.source_sha256 == record['source']['sha256']
        assert len(pattern.points) == len(pattern.cumulative_m) >= 2
        assert pattern.cumulative_m[0] == 0
        assert pattern.cumulative_m[-1] > 25

def test_corrupt_candidate_prevents_startup(tmp_path):
    (tmp_path / 'catalog.json').write_bytes((DIRECTORY / 'catalog.json').read_bytes())
    records = json.loads((DIRECTORY / 'catalog.json').read_bytes())['routes']
    for record in records:
        name = record['geometry']['file']
        (tmp_path / name).write_bytes((DIRECTORY / name).read_bytes())
    assert len(load_catalog(tmp_path).patterns) == 52
    changed = tmp_path / records[0]['geometry']['file']
    original = changed.read_bytes()
    changed.write_bytes(original + b' \n')
    assert json.loads(changed.read_bytes()) == json.loads(original)
    with pytest.raises(ValueError, match='geometry hash mismatch'):
        load_catalog(tmp_path)

def test_incomplete_or_modified_catalog_rejected(tmp_path):
    (tmp_path / 'catalog.json').write_text('{"routes": []}')
    with pytest.raises(ValueError):
        load_catalog(tmp_path)
