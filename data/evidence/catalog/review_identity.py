"""Offline review of absent ref only; preserves automatic collector artifacts."""
import argparse
import hashlib
import json
from pathlib import Path
from tools.a3_audit.__main__ import order_sha256
from tools.a3_audit.models import OrderEvidence, OrderedOccurrence
from tools.a3_audit.normalize import normalize
from tools.a3_audit.report import json_text
from tools.a3_audit.source import read_source
from tools.route_catalog.collector import orient, timestamp

root = Path('data/evidence/catalog')
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', type=Path, required=True, help='Canonical historical GeoJSON directory')
source = parser.parse_args().source
automatic = json.loads((root / 'evidence.json').read_bytes())
report = json.loads((root / 'collect-report.json').read_bytes())
review = {}
for rid, result in report['routes'].items():
    if result['status'] == 'collected':
        continue
    assert result['reason'] == 'relation_identity_mismatch', rid
    dataset = read_source(source / (rid + '.geojson'))
    code = rid.rsplit('-', 1)[0]
    records = [r for r in dataset.relations if r['reltags'].get('type') == 'route'
               and r['reltags'].get('route') == 'bus']
    ids = {str(r['rel']) for r in records}
    assert len(ids) == 1, rid
    relation_id = int(next(iter(ids)))
    history_file = f'{rid}-relation-{relation_id}-history.json'
    history_bytes = (root / history_file).read_bytes()
    history = json.loads(history_bytes)['elements']
    eligible = [r for r in history if timestamp(r['timestamp']) <= timestamp(dataset.timestamp)]
    selected = max(eligible, key=lambda r: r['version'])
    version = selected['version']
    relation_file = f'{rid}-relation-{relation_id}-v{version}.json'
    relation_bytes = (root / relation_file).read_bytes()
    assert json.loads(relation_bytes)['elements'] == [selected], rid
    assert selected['id'] == relation_id and selected.get('visible') is not False, rid
    tags = selected['tags']
    assert tags.get('type') == 'route' and tags.get('route') == 'bus', rid
    assert 'ref' not in tags, rid  # Wrong or empty ref is NOT accepted.
    assert {r['reltags'].get('ref') for r in records} <= {None, code}, rid
    assert code in {r['reltags'].get('ref') for r in records}, rid
    names = {r['reltags'].get('name') for r in records}
    assert names == {tags['name']} and tags['name'].startswith(code + ' - '), rid
    corroboration = {}
    for field in ('from', 'to', 'operator'):
        values = {r['reltags'].get(field) for r in records if r['reltags'].get(field) is not None}
        assert len(values) == 1 and values == {tags.get(field)}, (rid, field)
        corroboration[field] = tags[field]
    requests = result['requests']
    for raw, request in zip((history_bytes, relation_bytes), requests, strict=True):
        assert hashlib.sha256(raw).hexdigest() == request['sha256'], rid
    occurrences = orient(dataset, selected['members'])
    order = OrderEvidence(requests[1]['url'], dataset.sha256,
                          tuple(OrderedOccurrence(o['source_id'], o['reverse']) for o in occurrences))
    normalized = normalize(dataset, order)
    assert normalized.status == 'candidate' and not normalized.incidents, rid
    proof = {'decision': 'confirmed_absent_ref_only', 'relation_id': relation_id,
             'route_code': code, 'source_name': dataset.path.name,
             'source_sha256': dataset.sha256, 'source_ref_present': code,
             'historical_ref': None, 'historical_name': tags['name'],
             'corroboration': corroboration, 'relation_version': version,
             'relation_timestamp': selected['timestamp'],
             'extraction_timestamp': dataset.timestamp,
             'occurrences': len(occurrences), 'operational_validity': 'unverified'}
    review[rid] = proof
    automatic['routes'][rid] = {
        'source_ref': requests[1]['url'], 'source_sha256': dataset.sha256,
        'order_sha256': order_sha256(occurrences), 'occurrences': occurrences,
        'provenance': {'relation_id': relation_id, 'relation_version': version,
            'relation_timestamp': selected['timestamp'], 'history_url': requests[0]['url'],
            'retrieved_at': report['recorded_at'], 'orientation_solutions': 1,
            'member_order': 'Exact historical relation way member sequence',
            'orientation': 'Unique continuous solution respecting roles and source oneway',
            'history_snapshot': {'file': history_file, 'sha256': hashlib.sha256(history_bytes).hexdigest()},
            'relation_snapshot': {'file': relation_file, 'sha256': hashlib.sha256(relation_bytes).hexdigest()},
            'identity_review': proof, 'operational_validity': 'unverified'}}
automatic['metadata']['method'] += '; seven absent-ref cases reviewed offline by exact relation ID, source ref, name and endpoints/operator'
(root / 'audited-evidence.json').write_text(json_text(automatic), encoding='utf-8', newline='\n')
(root / 'identity-review.json').write_text(json_text({'schema_version': 1,
    'recorded_at': report['recorded_at'], 'method': 'Offline absent-ref identity corroboration; strict collector result retained',
    'operational_validity': 'unverified', 'routes': review}), encoding='utf-8', newline='\n')
print(f'Reviewed absent-ref cases: {len(review)}; combined evidence: {len(automatic["routes"])}')
