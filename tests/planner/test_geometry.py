import math
from pathlib import Path

import pytest

from rutas_duitama.catalog import load_catalog
from rutas_duitama.domain import Pattern, Point, Position
from rutas_duitama.geometry import candidate_positions, clip_pattern, distance_m


def pattern(*coordinates):
    points = tuple(Point(*p) for p in coordinates)
    # Equatorial fixture lengths derived independently from radians * Earth radius.
    cumulative = [0.0]
    for a, b in zip(points, points[1:]):
        cumulative.append(cumulative[-1] + abs(b.lon-a.lon)*math.pi/180*6371008.8)
    return Pattern('test', 'test', 1, None, points, tuple(cumulative), 's', 'g')


def position(p, index, fraction):
    a, b = p.points[index:index+2]
    return Position(index, fraction, p.cumulative_m[index] + fraction*(p.cumulative_m[index+1]-p.cumulative_m[index]), Point(a.lat+(b.lat-a.lat)*fraction, a.lon+(b.lon-a.lon)*fraction))


def test_same_coordinate_distinct_occurrences():
    p = pattern((0, 0), (0, .01), (0, 0), (0, -.01))
    result = candidate_positions(p, Point(0, 0), 0)
    assert [(x.segment_index, x.fraction) for x in result.positions] == [(0, 0), (2, 0)]
    assert result.positions[1].distance_m > result.positions[0].distance_m


def test_corner_vertex_survives_interior_segment_projections():
    points = (Point(0, 0), Point(0, .004), Point(.004, .004))
    p = Pattern('corner', 'corner', 1, None, points,
                (0, distance_m(points[0], points[1]),
                 distance_m(points[0], points[1]) + distance_m(points[1], points[2])), 's', 'g')
    result = candidate_positions(p, Point(.001, .003), 500)
    corner = next(x for x in result.positions if x.point == points[1])
    assert (corner.segment_index, corner.fraction) == (1, 0)
    assert distance_m(Point(.001, .003), corner.point) == pytest.approx(157.3, abs=.1)
    assert not result.limited


def test_vertices_and_projections_share_ranking_and_cap():
    p = pattern((0, 0), (0, .001), (0, .002), (0, .003), (0, .004), (0, .005))
    result = candidate_positions(p, Point(.001, .0025), 500)
    assert result.limited  # six vertices plus an interior projection
    assert len(result.positions) == 6
    assert result.positions[0].fraction == pytest.approx(.5)
    assert len({(x.segment_index, x.fraction) for x in result.positions}) == 6


def test_shared_endpoint_and_final_vertex_are_deduplicated():
    p = pattern((0, 0), (0, .001), (0, .002))
    result = candidate_positions(p, Point(0, .001), 500)
    assert [(x.segment_index, x.fraction) for x in result.positions] == [(1, 0), (0, 0), (1, 1)]
    assert not result.limited


def test_clip_interpolates_both_ends():
    p = pattern((0, 0), (0, .01), (0, .02), (0, .03))
    assert clip_pattern(p, position(p, 0, .25), position(p, 2, .75)) == (Point(0, .0025), p.points[1], p.points[2], Point(0, .0275))
    assert clip_pattern(p, position(p, 1, .2), position(p, 1, .8)) == (Point(0, .012), Point(0, .018000000000000002))


def test_reverse_and_zero_length_rejected():
    p = pattern((0, 0), (0, .01))
    for start, end in [(position(p, 0, .8), position(p, 0, .2)), (position(p, 0, .5), position(p, 0, .5))]:
        with pytest.raises(ValueError):
            clip_pattern(p, start, end)


def test_candidate_limit_sets_truncation():
    p = pattern(*[(0, .01 if i % 2 else 0) for i in range(10)])
    result = candidate_positions(p, Point(0, .005), 0)
    assert len(result.positions) == 6
    assert result.limited
    assert [x.segment_index for x in result.positions] == list(range(6))


def test_repeated_vertex_not_a_new_connection():
    p = pattern((0, 0), (0, .01), (0, .01), (0, .02), (0, 0), (0, .03))
    assert clip_pattern(p, position(p, 0, .5), position(p, 4, .5)) == (Point(0, .005), *p.points[1:5], Point(0, .015))
    result = candidate_positions(p, Point(0, .01), 0)
    assert [(x.segment_index, x.fraction) for x in result.positions] == [(1, 0), (2, 0), (3, .5), (4, pytest.approx(1/3))]


def test_distance_and_geodesic_radius():
    assert distance_m(Point(0, 0), Point(0, 1)) == pytest.approx(111195.0802335329)
    p = pattern((0, 0), (0, .01))
    assert not candidate_positions(p, Point(.001, .005), 111).positions
    assert candidate_positions(p, Point(.001, .005), 112).positions[0].fraction == pytest.approx(.5)


@pytest.mark.parametrize('bad', [float('nan'), float('inf'), -float('inf')])
def test_nonfinite_rejected(bad):
    p = pattern((0, 0), (0, .01))
    with pytest.raises(ValueError):
        distance_m(Point(bad, 0), Point(0, 0))
    with pytest.raises(ValueError):
        candidate_positions(p, Point(0, bad), 500)
    with pytest.raises(ValueError):
        clip_pattern(p, Position(0, bad, 0, Point(0, 0)), position(p, 0, 1))


def test_invalid_or_inconsistent_positions_rejected():
    p = pattern((0, 0), (0, .01))
    for bad in [Position(-1, 0, 0, p.points[0]), Position(0, 2, 0, p.points[0]), Position(0, 0, 12, p.points[0]), Position(0, 0, 0, Point(0, .005))]:
        with pytest.raises(ValueError):
            clip_pattern(p, bad, position(p, 0, 1))


def test_all_real_patterns_clip_preserves_audited_vertices():
    snapshot = load_catalog(Path(__file__).resolve().parents[2] / 'data/derived/catalog')
    for p in snapshot.patterns:
        assert clip_pattern(p, position(p, 0, 0), position(p, len(p.points)-2, 1)) == p.points
        assert clip_pattern(p, position(p, 0, .25), position(p, len(p.points)-2, .75)) == (position(p, 0, .25).point, *p.points[1:-1], position(p, len(p.points)-2, .75).point)
    for name in ('B2-1', 'A6-1'):
        p = next(p for p in snapshot.patterns if p.id == name)
        indexes = next([i for i, point in enumerate(p.points) if point == repeated] for repeated in p.points if p.points.count(repeated) > 1)
        first, last = indexes[0], indexes[-1]
        candidates = candidate_positions(p, p.points[first], 0)
        assert any(x.distance_m == pytest.approx(p.cumulative_m[first]) for x in candidates.positions)
        assert any(x.distance_m == pytest.approx(p.cumulative_m[last]) for x in candidates.positions)
        start = position(p, first, 0)
        end = position(p, last if last < len(p.points)-1 else last-1, 0 if last < len(p.points)-1 else 1)
        assert clip_pattern(p, start, end) == p.points[first:last+1]
