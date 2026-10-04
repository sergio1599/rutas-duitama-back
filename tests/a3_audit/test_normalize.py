"""Traversal requires version-bound evidence, never GeoJSON feature order."""

from pathlib import Path

import pytest

from tools.a3_audit.models import Segment, SourceDataset


SHA256 = "a" * 64
A = (-73.0, 5.0)
B = (-72.0, 5.0)
C = (-71.0, 5.0)


def dataset(*segments):
    return SourceDataset(Path("historical.geojson"), SHA256, None, None, segments, (), ())


def evidence(*occurrences, source_ref="documented-review#A3", source_sha256=SHA256):
    from tools.a3_audit.models import OrderedOccurrence, OrderEvidence

    return OrderEvidence(
        source_ref, source_sha256,
        tuple(OrderedOccurrence(source_id, reverse) for source_id, reverse in occurrences),
    )


def normalize(source, order):
    from tools.a3_audit.normalize import normalize as normalize_dataset

    return normalize_dataset(source, order)


def assert_review(result, incident):
    assert result.status == "needs_review"
    assert incident in result.incidents
    assert result.coordinates is None


def test_missing_order_requires_review():
    # A contiguous feature sequence is insufficient to establish traversal.
    source = dataset(Segment("a", (A, B), {}), Segment("b", (B, C), {}))
    result = normalize(source, None)
    assert_review(result, "missing_order_evidence")
    assert result.occurrences == ()


def test_reversed_segment_joins():
    # Evidence deliberately contradicts feature order and flips the second way.
    source = dataset(Segment("b", (C, B), {}), Segment("a", (A, B), {}))
    order = evidence(("a", False), ("b", True))
    result = normalize(source, order)
    assert result.status == "candidate"
    assert result.incidents == ()
    assert result.coordinates == (A, B, C)
    assert result.occurrences == order.occurrences
    assert source.segments[0].coordinates == (C, B)


def test_repeated_way_preserves_occurrences():
    source = dataset(Segment("a", (A, B), {}), Segment("b", (A, C), {}))
    order = evidence(("a", False), ("a", True), ("b", False))
    result = normalize(source, order)
    assert result.status == "candidate"
    assert result.coordinates == (A, B, A, C)
    assert [(item.source_id, item.reverse) for item in result.occurrences] == [
        ("a", False), ("a", True), ("b", False),
    ]


def test_gap_blocks_continuous_geometry():
    source = dataset(Segment("a", (A, B), {}), Segment("b", (C, A), {}))
    order = evidence(("a", False), ("b", False))
    result = normalize(source, order)
    assert_review(result, "discontinuous_join")
    assert result.occurrences == order.occurrences


def test_almost_equal_endpoints_do_not_join():
    source = dataset(Segment("a", (A, B), {}), Segment("b", ((-72.000000001, 5.0), C), {}))
    assert_review(normalize(source, evidence(("a", False), ("b", False))), "discontinuous_join")


def test_wrong_hash_blocks_candidate():
    source = dataset(Segment("a", (A, B), {}))
    assert_review(normalize(source, evidence(("a", False), source_sha256="b" * 64)), "source_hash_mismatch")


@pytest.mark.parametrize("source_ref", ["", "  ", None])
def test_missing_source_reference_blocks_candidate(source_ref):
    source = dataset(Segment("a", (A, B), {}))
    assert_review(normalize(source, evidence(("a", False), source_ref=source_ref)), "source_reference_missing")


def test_incomplete_coverage_blocks_candidate():
    source = dataset(Segment("a", (A, B), {}), Segment("b", (B, C), {}))
    assert_review(normalize(source, evidence(("a", False))), "incomplete_coverage")


def test_unknown_id_blocks_candidate_even_when_coverage_is_complete():
    source = dataset(Segment("a", (A, B), {}))
    assert_review(normalize(source, evidence(("a", False), ("unknown", True))), "unknown_source_id")


def test_duplicate_dataset_id_is_ambiguous():
    source = dataset(Segment("a", (A, B), {}), Segment("a", (B, C), {}))
    assert_review(normalize(source, evidence(("a", False), ("a", False))), "duplicate_source_id")


@pytest.mark.parametrize("reverse", [0, 1, "false", None])
def test_invalid_reversal_blocks_candidate(reverse):
    source = dataset(Segment("a", (A, B), {}))
    assert_review(normalize(source, evidence(("a", reverse))), "invalid_reversal")


@pytest.mark.parametrize("source_id", [True, "", None])
def test_invalid_occurrence_id_blocks_candidate(source_id):
    source = dataset(Segment(1, (A, B), {}))
    assert_review(normalize(source, evidence((source_id, False))), "invalid_source_id")


def test_loop_retains_interior_and_closing_coordinates():
    source = dataset(Segment("loop", (A, B, C, A), {}))
    result = normalize(source, evidence(("loop", True), ("loop", False)))
    assert result.status == "candidate"
    assert result.coordinates == (A, C, B, A, B, C, A)
    assert len(result.occurrences) == 2


def test_loop_does_not_excuse_incomplete_coverage():
    source = dataset(Segment("loop", (A, B, A), {}), Segment("b", (A, C), {}))
    assert_review(normalize(source, evidence(("loop", False), ("loop", False))), "incomplete_coverage")


def test_empty_evidence_cannot_cover_dataset():
    source = dataset(Segment("a", (A, B), {}))
    assert_review(normalize(source, evidence()), "incomplete_coverage")


def test_empty_dataset_has_no_candidate_geometry():
    assert_review(normalize(dataset(), evidence()), "no_segments")


@pytest.mark.parametrize("oneway, reverse", [("yes", True), ("1", True), ("true", True), (True, True), ("-1", False)])
def test_known_oneway_conflict_requires_review(oneway, reverse):
    source = dataset(Segment("a", (A, B), {"oneway": oneway}))
    assert_review(normalize(source, evidence(("a", reverse))), "oneway_conflict")


@pytest.mark.parametrize("oneway, reverse, coordinates", [
    ("yes", False, (A, B)), ("-1", True, (B, A)), ("no", True, (B, A)),
])
def test_known_oneway_compatible_orientation(oneway, reverse, coordinates):
    source = dataset(Segment("a", (A, B), {"oneway": oneway}))
    result = normalize(source, evidence(("a", reverse)))
    assert result.status == "candidate"
    assert result.coordinates == coordinates


def test_malformed_evidence_container_is_explicit_input_error():
    from tools.a3_audit.models import OrderEvidence

    source = dataset(Segment("a", (A, B), {}))
    with pytest.raises(ValueError, match="occurrences"):
        normalize(source, OrderEvidence("review", SHA256, ("a",)))
