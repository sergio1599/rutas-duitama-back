"""Synthetic contracts run independently of the optional historical checkout."""

import copy
import hashlib
import json
from pathlib import Path

import pytest


def feature(kind="LineString", coordinates=None, source_id="way/1", properties=None):
    return {
        "type": "Feature",
        "id": source_id,
        "properties": properties if properties is not None else {"@id": source_id},
        "geometry": {
            "type": kind,
            "coordinates": coordinates if coordinates is not None else [[-73, 5], [-72, 6]],
        },
    }


def collection(features=None):
    return {
        "type": "FeatureCollection",
        "timestamp": "2016-10-01T18:56:02Z",
        "copyright": "Historical OSM data under ODbL.",
        "features": features if features is not None else [feature()],
    }


def write_source(tmp_path, document):
    path = tmp_path / "A3-synthetic.geojson"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def read(path):
    from tools.a3_audit.source import read_source

    return read_source(path)


def assert_source_error(path, context):
    from tools.a3_audit.source import SourceError

    with pytest.raises(SourceError) as error:
        read(path)
    assert str(path) in str(error.value)
    assert context in str(error.value)


def test_reads_a3_metadata(tmp_path):
    relation = {
        "role": "forward", "rel": "6537685",
        "reltags": {"operator": "Tundama", "ref": "A3", "from": "Cerro Pino"},
        "extra": {"source": "historical"},
    }
    document = collection([
        feature(properties={"@id": "way/1", "name": "Calle 5", "@relations": [relation]}),
        feature(source_id="way/2", properties={"@relations": [relation]}),
    ])
    path = write_source(tmp_path, document)
    original = path.read_bytes()
    dataset = read(path)
    assert dataset.path == path
    assert dataset.sha256 == hashlib.sha256(original).hexdigest()
    assert dataset.timestamp == "2016-10-01T18:56:02Z"
    assert dataset.license == "Historical OSM data under ODbL."
    assert len(dataset.segments) == 2
    assert dataset.segments[0].source_id == "way/1"
    assert dataset.segments[0].coordinates == ((-73.0, 5.0), (-72.0, 6.0))
    assert dataset.segments[0].tags["name"] == "Calle 5"
    assert dataset.segments[0].tags["@relations"] == [relation]
    assert dataset.relations == (relation,)
    assert path.read_bytes() == original
    with pytest.raises(TypeError):
        dataset.segments[0].coordinates[0][0] = 0


def test_traffic_signal_is_not_promoted_to_stop(tmp_path):
    tags = {"highway": "traffic_signals", "name": "La dorada", "@version": "30"}
    dataset = read(write_source(tmp_path, collection([
        feature("Point", [-73, 5], "node/1", tags),
        feature("Point", [-72, 6], "node/2", {"barrier": "gate"}),
    ])))
    assert len(dataset.points) == 2
    assert dataset.points[0].source_id == "node/1"
    assert dataset.points[0].tags == tags
    assert dataset.points[0].coordinates == (-73.0, 5.0)
    assert dataset.points[1].tags == {"barrier": "gate"}
    assert dataset.segments == ()
    with pytest.raises(TypeError):
        dataset.points[0].coordinates[0] = 0


@pytest.mark.parametrize("position", [
    [float("nan"), 5], [float("inf"), 5], [-73, float("-inf")],
    [True, 5], [-73, False], ["-73", 5], [None, 5],
    [181, 5], [-181, 5], [-73, 91], [-73, -91],
    [], [-73], [-73, 5, 10], None, {"lon": -73, "lat": 5},
])
@pytest.mark.parametrize("kind", ["Point", "LineString"])
def test_rejects_invalid_coordinates(tmp_path, position, kind):
    item = feature(kind, source_id="bad/42")
    item["geometry"]["coordinates"] = position if kind == "Point" else [[-73, 5], position]
    path = write_source(tmp_path, collection([feature(), item]))
    assert_source_error(path, "bad/42")


@pytest.mark.parametrize("coordinates", [[], [[-73, 5]], None, "not a line", {}])
def test_rejects_short_or_malformed_lines(tmp_path, coordinates):
    item = feature()
    item["geometry"]["coordinates"] = coordinates
    assert_source_error(write_source(tmp_path, collection([item])), "way/1")


@pytest.mark.parametrize("document", [
    None, [], {}, {"type": "Feature"},
    {"type": "FeatureCollection"},
    {"type": "FeatureCollection", "features": None},
    {"type": "FeatureCollection", "features": {}},
    {"type": "FeatureCollection", "features": [], "timestamp": 2016},
    {"type": "FeatureCollection", "features": [], "copyright": False},
])
def test_rejects_malformed_collection(tmp_path, document):
    assert_source_error(write_source(tmp_path, document), "collection")


@pytest.mark.parametrize("invalid", [
    None, [], {},
    {"type": "NotFeature", "id": "bad/42"},
    {"type": "Feature", "id": "bad/42", "properties": [], "geometry": None},
    {"type": "Feature", "id": "bad/42", "properties": {}, "geometry": None},
    {"type": "Feature", "id": "bad/42", "properties": {}, "geometry": {}},
    feature("Polygon", [[[-73, 5], [-72, 6], [-73, 5]]], "bad/42"),
    feature("MultiLineString", [[[-73, 5], [-72, 6]]], "bad/42"),
])
def test_rejects_invalid_feature_instead_of_dropping_it(tmp_path, invalid):
    assert_source_error(write_source(tmp_path, collection([feature(), invalid])), "features[1]")


@pytest.mark.parametrize("relations", [None, {}, [None], [{}], [
    {"rel": "1", "role": 3, "reltags": {}}
], [{"rel": "1", "role": "", "reltags": []}], [
    {"rel": True, "role": "", "reltags": {}}
]])
def test_rejects_malformed_relation_metadata(tmp_path, relations):
    item = feature(properties={"@relations": relations})
    assert_source_error(write_source(tmp_path, collection([item])), "way/1")


@pytest.mark.parametrize("source_id", [None, True, [], {}, "", float("inf")])
def test_rejects_invalid_explicit_source_id(tmp_path, source_id):
    assert_source_error(write_source(tmp_path, collection([feature(source_id=source_id)])), "features[0]")


def test_uses_property_id_or_feature_index_when_id_is_absent(tmp_path):
    item = feature()
    del item["id"]
    other = copy.deepcopy(item)
    other["properties"] = {}
    dataset = read(write_source(tmp_path, collection([item, other])))
    assert [segment.source_id for segment in dataset.segments] == ["way/1", "features[1]"]


def test_accepts_coordinate_limits_and_absent_optional_metadata(tmp_path):
    dataset = read(write_source(tmp_path, {
        "type": "FeatureCollection", "features": [feature(coordinates=[[-180, -90], [180, 90]])],
    }))
    assert dataset.segments[0].coordinates == ((-180.0, -90.0), (180.0, 90.0))
    assert dataset.timestamp is None
    assert dataset.license is None
    assert dataset.relations == ()


@pytest.mark.parametrize("content", [b"{", b"\xff", b'{"type": "FeatureCollection", "features": ['] )
def test_wraps_json_and_encoding_errors(tmp_path, content):
    path = tmp_path / "broken.geojson"
    path.write_bytes(content)
    assert_source_error(path, "collection")


def test_wraps_io_errors(tmp_path):
    assert_source_error(tmp_path / "missing.geojson", "collection")


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
@pytest.mark.parametrize("location", ["properties", "relation", "collection", "geometry"])
def test_rejects_non_json_constants_in_metadata(tmp_path, constant, location):
    item = feature(source_id="bad/42")
    document = collection([item])
    if location == "properties":
        item["properties"]["speed"] = ["INVALID_CONSTANT"]
    elif location == "relation":
        item["properties"]["@relations"] = [{
            "rel": "1", "role": "", "reltags": {"speed": "INVALID_CONSTANT"},
        }]
    elif location == "collection":
        document["metadata"] = {"speed": "INVALID_CONSTANT"}
    else:
        item["geometry"]["metadata"] = {"speed": "INVALID_CONSTANT"}
    path = tmp_path / "non-json-constant.geojson"
    path.write_text(json.dumps(document).replace('"INVALID_CONSTANT"', constant), encoding="utf-8")
    assert_source_error(path, "collection" if location == "collection" else "bad/42")


def test_preserves_quoted_constant_text_in_metadata(tmp_path):
    dataset = read(write_source(tmp_path, collection([
        feature(properties={"description": ["NaN", "Infinity", "-Infinity"]}),
    ])))
    assert dataset.segments[0].tags == {"description": ["NaN", "Infinity", "-Infinity"]}


@pytest.mark.parametrize("number", ["1e999", "-1e999"])
@pytest.mark.parametrize("location,context", [
    ("collection", "collection.metadata.nested[0].speed"),
    ("properties", "collection.features[0] (bad/42).properties.metadata.nested[0].speed"),
    ("relation", "collection.features[0] (bad/42).properties.@relations[0].reltags.metadata.nested[0].speed"),
    ("geometry", "collection.features[0] (bad/42).geometry.metadata.nested[0].speed"),
])
def test_rejects_overflowing_numbers_with_nested_metadata_context(tmp_path, number, location, context):
    from tools.a3_audit.source import SourceError

    item = feature(source_id="bad/42")
    document = collection([item])
    metadata = {"nested": [{"speed": "OVERFLOW"}]}
    if location == "collection":
        document["metadata"] = metadata
    elif location == "properties":
        item["properties"]["metadata"] = metadata
    elif location == "relation":
        item["properties"]["@relations"] = [{
            "rel": "1", "role": "", "reltags": {"metadata": metadata},
        }]
    else:
        item["geometry"]["metadata"] = metadata
    path = tmp_path / "overflow.geojson"
    path.write_text(json.dumps(document).replace('"OVERFLOW"', number), encoding="utf-8")

    with pytest.raises(SourceError) as error:
        read(path)
    assert error.value.path == path
    assert error.value.context == context
    assert str(path) in str(error.value)
    assert "finite" in str(error.value)


@pytest.mark.parametrize("filename, segments, points, relation_id", [
    ("A3-1.geojson", 36, 10, "6537685"),
    ("A3-2.geojson", 33, 8, "6537708"),
])
def test_reads_optional_historical_a3(filename, segments, points, relation_id):
    path = Path(__file__).resolve().parents[2].parent / "referencia-duitamap" / "data" / filename
    if not path.is_file():
        pytest.skip("Optional historical referencia-duitamap sibling is absent")
    dataset = read(path)
    assert len(dataset.segments) == segments
    assert len(dataset.points) == points
    assert dataset.timestamp == "2016-10-01T18:56:02Z"
    assert "ODbL" in dataset.license
    assert {relation["reltags"]["operator"] for relation in dataset.relations} == {"Tundama"}
    assert {relation["rel"] for relation in dataset.relations} == {relation_id}
    assert all("public_transport" not in point.tags for point in dataset.points)
