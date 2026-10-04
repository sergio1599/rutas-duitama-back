"""Exact vertex graph contracts; no inferred route traversal or connectors."""

from copy import deepcopy
from pathlib import Path

from tools.a3_audit.models import PointFeature, Segment, SourceDataset


def dataset(*segments, points=()):
    return SourceDataset(Path("synthetic.geojson"), "synthetic-hash", None, None,
                         tuple(segments), tuple(points), ())


def segment(source_id, *coordinates, tags=None):
    return Segment(source_id, tuple(coordinates), tags or {})


def analyze(source):
    from tools.a3_audit.topology import analyze_topology

    return analyze_topology(source)


def test_unordered_chain_is_connected():
    source = dataset(segment("third", (2, 0), (3, 0)),
                     segment("first", (0, 0), (1, 0)),
                     segment("second", (2, 0), (1, 0)))
    original = deepcopy(source)
    report = analyze(source)
    assert len(report.components) == 1
    assert report.components[0].segment_indices == (0, 1, 2)
    assert report.components[0].segment_ids == ("third", "first", "second")
    assert report.vertices == ((0, 0), (1, 0), (2, 0), (3, 0))
    assert report.endpoints == ((0, 0), (3, 0))
    assert report.branch_vertices == ()
    assert source == original


def test_gap_is_reported_without_connector():
    source = dataset(segment("right", (2, 0), (3, 0)),
                     segment("left", (0, 0), (1, 0)))
    report = analyze(source)
    assert tuple(c.vertices for c in report.components) == (
        ((0, 0), (1, 0)), ((2, 0), (3, 0)))
    assert tuple(c.segment_ids for c in report.components) == (("left",), ("right",))
    assert report.vertices == ((0, 0), (1, 0), (2, 0), (3, 0))
    assert report.endpoints == report.vertices
    assert "disconnected_components" in report.observations


def test_branch_requires_review():
    report = analyze(dataset(segment("left", (-1, 0), (0, 0)),
                             segment("right", (0, 0), (1, 0)),
                             segment("up", (0, 0), (0, 1))))
    assert len(report.components) == 1
    assert report.branch_vertices == ((0, 0),)
    assert report.endpoints == ((-1, 0), (0, 1), (1, 0))
    assert report.vertices == ((-1, 0), (0, 0), (0, 1), (1, 0))
    assert "branch_vertices_require_review" in report.observations


def test_crossing_without_explicit_shared_vertex_remains_disconnected():
    report = analyze(dataset(segment("horizontal", (-1, 0), (1, 0)),
                             segment("vertical", (0, -1), (0, 1))))
    assert len(report.components) == 2
    assert (0, 0) not in report.vertices
    assert report.branch_vertices == ()


def test_exact_shared_interior_vertex_connects_components():
    report = analyze(dataset(segment("horizontal", (-1, 0), (0, 0), (1, 0)),
                             segment("vertical", (0, -1), (0, 0), (0, 1))))
    assert len(report.components) == 1
    assert report.branch_vertices == ((0, 0),)
    assert report.endpoints == ((-1, 0), (0, -1), (0, 1), (1, 0))


def test_near_vertices_are_not_snapped():
    report = analyze(dataset(segment("a", (0, 0), (1, 0)),
                             segment("b", (1.000000001, 0), (2, 0))))
    assert len(report.components) == 2
    assert report.vertices == ((0, 0), (1, 0), (1.000000001, 0), (2, 0))


def test_duplicate_ids_and_reversed_geometries_preserve_occurrences():
    report = analyze(dataset(segment("same", (0, 0), (1, 0)),
                             segment("same", (1, 0), (2, 0)),
                             segment(7, (1, 0), (0, 0)),
                             segment("7", (0, 0), (1, 0))))
    assert len(report.duplicate_ids) == 1
    assert report.duplicate_ids[0].source_id == "same"
    assert report.duplicate_ids[0].segment_indices == (0, 1)
    assert len(report.duplicate_geometries) == 1
    duplicate = report.duplicate_geometries[0]
    assert duplicate.coordinates == ((0, 0), (1, 0))
    assert duplicate.segment_indices == (0, 2, 3)
    assert duplicate.segment_ids == ("same", 7, "7")
    assert report.components[0].segment_ids == ("same", "same", 7, "7")
    assert report.endpoints == ((0, 0), (2, 0))
    assert report.branch_vertices == ()
    assert "duplicate_ids" in report.observations
    assert "duplicate_geometries" in report.observations


def test_closed_loop_has_no_endpoints_or_inferred_direction():
    source = dataset(segment("loop", (0, 0), (1, 0), (0, 1), (0, 0)))
    report = analyze(source)
    assert len(report.components) == 1
    assert report.endpoints == ()
    assert report.branch_vertices == ()
    assert report.vertices == ((0, 0), (0, 1), (1, 0))
    assert "closed_segments_require_traversal_evidence" in report.observations
    assert source.segments[0].coordinates == ((0, 0), (1, 0), (0, 1), (0, 0))


def test_repeated_vertex_loop_reports_real_branch():
    report = analyze(dataset(segment("two-loops", (0, 0), (-1, 0), (0, 1),
                                     (0, 0), (1, 0), (0, -1), (0, 0))))
    assert report.endpoints == ()
    assert report.branch_vertices == ((0, 0),)


def test_zero_length_edges_do_not_fabricate_branches():
    report = analyze(dataset(segment("a", (0, 0), (0, 0), (1, 0)),
                             segment("collapsed", (3, 0), (3, 0))))
    assert len(report.components) == 2
    assert report.vertices == ((0, 0), (1, 0), (3, 0))
    assert report.endpoints == ((0, 0), (1, 0))
    assert report.branch_vertices == ()
    assert "zero_length_edges" in report.observations


def test_point_features_and_layer_tags_do_not_confirm_topology():
    source = dataset(segment("bridge", (-1, 0), (0, 0), (1, 0),
                             tags={"bridge": "yes", "layer": "1", "oneway": "yes"}),
                     segment("ground", (0, -1), (0, 0), (0, 1), tags={"layer": "0"}),
                     points=(PointFeature("signal", (10, 10), {"highway": "traffic_signals"}),))
    original = deepcopy(source)
    report = analyze(source)
    assert len(report.components) == 1
    assert (10, 10) not in report.vertices
    assert "coordinate_topology_provisional" in report.observations
    assert "missing_osm_node_ids" in report.observations
    assert "layer_bridge_review_required" in report.observations
    assert source == original


def test_empty_dataset_has_empty_graph_and_provisional_observations():
    report = analyze(dataset())
    assert report.components == ()
    assert report.vertices == report.endpoints == report.branch_vertices == ()
    assert report.duplicate_ids == report.duplicate_geometries == ()
    assert "coordinate_topology_provisional" in report.observations


def test_report_is_deterministic_for_same_dataset():
    source = dataset(segment("z", (9, 0), (10, 0)),
                     segment(2, (1, 0), (0, 0)),
                     segment(2, (0, 0), (1, 0)))
    first = analyze(source)
    assert first == analyze(source)
    assert tuple(c.segment_indices for c in first.components) == ((1, 2), (0,))
    assert first.vertices == ((0, 0), (1, 0), (9, 0), (10, 0))
