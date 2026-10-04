"""Replay historical snapshot, identity, order and geometry checks offline."""
import argparse
import hashlib
import json
from pathlib import Path
from tools.a3_audit.__main__ import order_sha256
from tools.a3_audit.models import OrderEvidence, OrderedOccurrence
from tools.a3_audit.normalize import normalize
from tools.a3_audit.source import read_source
from tools.route_catalog.collector import orient, timestamp

sha = lambda raw: hashlib.sha256(raw).hexdigest()
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', type=Path, required=True, help='Canonical historical GeoJSON directory')
base = parser.parse_args().source
root = Path('data/evidence/catalog')
derived = Path('data/derived/catalog')
before = json.loads((root / 'source-hashes.json').read_bytes())
evidence = json.loads((root / 'audited-evidence.json').read_bytes())
catalog = json.loads((derived / 'catalog.json').read_bytes())
assert len(evidence['routes']) == len(catalog['routes']) == len(before) == 52
checked = {}
for entry in catalog['routes']:
    rid = entry['id']
    route = evidence['routes'][rid]
    raw = (base / entry['source']['name']).read_bytes()
    assert sha(raw) == before[entry['source']['name']] == entry['source']['sha256'] == route['source_sha256'], rid
    dataset = read_source(base / entry['source']['name'])
    provenance = route['provenance']
    history_bytes = (root / provenance['history_snapshot']['file']).read_bytes()
    relation_bytes = (root / provenance['relation_snapshot']['file']).read_bytes()
    assert sha(history_bytes) == provenance['history_snapshot']['sha256'], rid
    assert sha(relation_bytes) == provenance['relation_snapshot']['sha256'], rid
    history = json.loads(history_bytes)['elements']
    eligible = [r for r in history if timestamp(r['timestamp']) <= timestamp(dataset.timestamp)]
    selected = max(eligible, key=lambda r: r['version'])
    assert json.loads(relation_bytes)['elements'] == [selected], rid
    assert selected['id'] == provenance['relation_id'] and selected['version'] == provenance['relation_version'], rid
    assert selected.get('visible') is not False, rid
    assert {str(r['rel']) for r in dataset.relations if r['reltags'].get('route') == 'bus'} == {str(selected['id'])}, rid
    tags = selected['tags']
    assert tags.get('type') == 'route' and tags.get('route') == 'bus', rid
    if tags.get('ref') != entry['route_code']:
        assert 'ref' not in tags and provenance['identity_review']['decision'] == 'confirmed_absent_ref_only', rid
        assert tags['name'] == provenance['identity_review']['historical_name'], rid
    occurrences = orient(dataset, selected['members'])
    assert occurrences == route['occurrences'] and order_sha256(occurrences) == route['order_sha256'], rid
    order = OrderEvidence(route['source_ref'], route['source_sha256'],
                          tuple(OrderedOccurrence(o['source_id'], o['reverse']) for o in occurrences))
    normalized = normalize(dataset, order)
    assert normalized.status == entry['status'] == 'candidate' and not normalized.incidents and not entry['reasons'], rid
    candidate_bytes = (derived / entry['geometry']['file']).read_bytes()
    assert sha(candidate_bytes) == entry['geometry']['sha256'], rid
    candidate = json.loads(candidate_bytes)
    assert candidate['features'][0]['geometry']['coordinates'] == [list(p) for p in normalized.coordinates], rid
    for p in (candidate['provenance'], candidate['features'][0]['properties']):
        assert p['route_id'] == rid and p['route_code'] == entry['route_code'] and p['direction'] == entry['direction'], rid
        assert p['source_sha256'] == route['source_sha256'] and p['evidence']['order_sha256'] == route['order_sha256'], rid
        assert p['operational_validity'] == 'unverified', rid
    checked[rid] = {'relation_id': selected['id'], 'relation_version': selected['version'],
                    'occurrences': len(occurrences), 'positions': len(normalized.coordinates),
                    'identity_method': 'explicit_ref' if 'ref' in tags else 'documented_absent_ref_review'}
assert len(list(derived.glob('*-candidate.geojson'))) == 52
proof = {'schema_version': 1, 'source_commit': catalog['source']['commit'],
         'catalog_sha256': sha((derived / 'catalog.json').read_bytes()),
         'summary': {'directions': 52, 'candidate': 52, 'needs_review': 0,
                     'automatic_collection': 45, 'documented_identity_review': 7},
         'source_bytes_unchanged': True, 'snapshot_hashes_verified': True,
         'latest_version_before_extraction': True, 'exact_coverage_unique_orientation_verified': True,
         'operational_validity': 'unverified', 'routes': checked}
(root / 'verification.json').write_text(json.dumps(proof, indent=2, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')
print(json.dumps({k: v for k, v in proof.items() if k != 'routes'}))
