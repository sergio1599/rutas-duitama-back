"""Load the complete byte-verified historical catalog; never fall back."""
import hashlib
import json
import math
from pathlib import Path
from .domain import CatalogSnapshot, Pattern, Point

CATALOG_SHA256 = '25b86d8364f25f4867ba35e9ac917b7150cf23212d546025e9427da8f0729c68'

def _distance(a: Point, b: Point) -> float:
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    h = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(math.radians(b.lon-a.lon)/2)**2
    return 2 * 6371008.8 * math.asin(math.sqrt(min(1, max(0, h))))

def load_catalog(directory: Path) -> CatalogSnapshot:
    try:
        return _load(Path(directory).resolve())
    except (OSError, KeyError, TypeError, IndexError, json.JSONDecodeError) as exc:
        raise ValueError('invalid or incomplete verified catalog') from exc

def _load(directory: Path) -> CatalogSnapshot:
    raw = (directory / 'catalog.json').read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != CATALOG_SHA256:
        raise ValueError('catalog hash mismatch')
    catalog = json.loads(raw)
    records = catalog['routes']
    if len(records) != 52 or len({r['id'] for r in records}) != 52:
        raise ValueError('expected 52 unique patterns')
    patterns = []
    for record in records:
        identity = (record['id'], record['route_code'], record['direction'])
        if record['status'] != 'candidate' or record['operational_validity'] != 'unverified' or identity[0] != f'{identity[1]}-{identity[2]}' or identity[2] not in (1, 2):
            raise ValueError('invalid pattern identity or validity')
        path = (directory / record['geometry']['file']).resolve()
        if path.parent != directory:
            raise ValueError('geometry outside catalog directory')
        geometry_raw = path.read_bytes()
        if hashlib.sha256(geometry_raw).hexdigest() != record['geometry']['sha256']:
            raise ValueError('geometry hash mismatch')
        data = json.loads(geometry_raw)
        if data['type'] != 'FeatureCollection' or len(data['features']) != 1:
            raise ValueError('expected one historical line')
        feature = data['features'][0]
        for metadata in (data['provenance'], feature['properties']):
            if (metadata['route_id'], metadata['route_code'], metadata['direction']) != identity or metadata['source_sha256'] != record['source']['sha256']:
                raise ValueError('geometry identity or provenance mismatch')
        geometry = feature['geometry']
        if geometry['type'] != 'LineString':
            raise ValueError('expected LineString')
        points = []
        for coordinate in geometry['coordinates']:
            if len(coordinate) != 2 or any(type(v) not in (float, int) or not math.isfinite(v) for v in coordinate):
                raise ValueError('invalid coordinates')
            lon, lat = coordinate
            if not -90 <= lat <= 90 or not -180 <= lon <= 180:
                raise ValueError('coordinates outside geographic bounds')
            points.append(Point(lat, lon))
        if len(points) < 2:
            raise ValueError('line needs two points')
        cumulative = [0.0]
        for a, b in zip(points, points[1:]):
            cumulative.append(cumulative[-1] + _distance(a, b))
        if cumulative[-1] <= 0:
            raise ValueError('zero-length pattern')
        patterns.append(Pattern(*identity, record['operator'], tuple(points), tuple(cumulative), record['source']['sha256'], record['geometry']['sha256']))
    points = [point for pattern in patterns for point in pattern.points]
    coverage = (min(p.lon for p in points), min(p.lat for p in points), max(p.lon for p in points), max(p.lat for p in points))
    return CatalogSnapshot(tuple(patterns), digest, catalog['source']['commit'], coverage)
