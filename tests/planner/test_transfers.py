import asyncio
from dataclasses import replace

import pytest

from rutas_duitama.domain import Point, StopRule, Walk
from rutas_duitama.geometry import distance_m
from rutas_duitama.providers.base import ProviderError
from rutas_duitama.transfers import TransferPlanner, build_transfer_index
from .fakes import FakeWalking
from .test_planner import catalog, pattern, query


ORIGIN = Point(0, 0)
FIRST_STOP = Point(0, .008)
SECOND_STOP = Point(.001, .008)
DESTINATION = Point(.001, .016)


def transfer_catalog():
    return catalog(
        replace(pattern('A1-1', points=(ORIGIN, FIRST_STOP)), route_code='A1',
                operator='Operador A', source_sha256='a'*64, geometry_sha256='b'*64),
        replace(pattern('B2-2', points=(SECOND_STOP, DESTINATION)), route_code='B2',
                direction=2, operator='Operador B', source_sha256='c'*64, geometry_sha256='d'*64),
    )


def plan(snapshot, response=None, rules=()):
    provider = FakeWalking(response)
    planner = TransferPlanner(build_transfer_index(snapshot), provider, rules)
    return asyncio.run(planner.plan(query(ORIGIN, DESTINATION, 300))), provider


async def walk_with_middle_distance(start, end):
    distance = 120 if (start, end) == (FIRST_STOP, SECOND_STOP) else distance_m(start, end) + 120
    return Walk((start, end), distance, 'fixture')


def test_two_forward_sections_joined_by_a_verified_walk():
    result, provider = plan(transfer_catalog(), walk_with_middle_distance)
    assert result.outcome == 'ready'
    best = result.alternatives[0]
    assert best.first.points == (ORIGIN, FIRST_STOP)
    assert best.second.points == (SECOND_STOP, DESTINATION)
    assert best.walk_transfer == Walk((FIRST_STOP, SECOND_STOP), 120, 'fixture')
    assert result.search_limited and not result.provider_incomplete
    assert len(provider.calls) == 12 and provider.peak == 4


@pytest.mark.parametrize('rejection', ['no_path', '301_m', 'start_gap', 'end_gap'])
def test_geometric_link_must_have_an_acceptable_pedestrian_path(rejection):
    async def walk(start, end):
        if start.lat == 0 and end.lat == .001:
            if rejection == 'no_path':
                raise ProviderError('no_path')
            if rejection == '301_m':
                return Walk((start, end), 301, 'fixture')
            if rejection == 'start_gap':
                return Walk((Point(-.0002, start.lon), end), 120, 'fixture')
            return Walk((start, Point(.0012, end.lon)), 120, 'fixture')
        return Walk((start, end), distance_m(start, end), 'fixture')

    result, _ = plan(transfer_catalog(), walk)
    assert result.outcome == 'no_transfer'
    assert not result.alternatives and not result.provider_incomplete


def test_opposite_senses_of_the_same_route_do_not_form_a_transfer():
    first, second = transfer_catalog().patterns
    result, provider = plan(catalog(first, replace(second, route_code=first.route_code)))
    assert result.outcome == 'no_transfer'
    assert not provider.calls


@pytest.mark.parametrize('section,boarding', [(0, True), (0, False), (1, True), (1, False)])
def test_exclusions_apply_to_all_four_bus_stops(section, boarding):
    snapshot = transfer_catalog()
    selected = snapshot.patterns[section]
    rule = StopRule(selected.id, 0, selected.cumulative_m[-1], boarding, not boarding)
    result, provider = plan(snapshot, rules=(rule,))
    assert result.outcome == 'no_transfer'
    assert not provider.calls


def test_a_loop_can_alight_at_the_later_occurrence_of_the_same_point():
    first, second = transfer_catalog().patterns
    route = pattern(first.id, points=(FIRST_STOP, ORIGIN, FIRST_STOP))
    route = replace(route, route_code=first.route_code)
    rule = StopRule(first.id, 0, route.cumulative_m[1], True, False)

    async def walk(start, end):
        if (start, end) not in ((ORIGIN, ORIGIN), (FIRST_STOP, SECOND_STOP),
                                (DESTINATION, DESTINATION)):
            raise ProviderError('no_path')
        return Walk((start, end), distance_m(start, end), 'fixture')

    # Put the rule endpoint just before the boarding occurrence at the loop.
    rule = replace(rule, end_m=rule.end_m - 1)
    result, _ = plan(catalog(route, second), walk, (rule,))
    best = result.alternatives[0]
    assert best.first.boarding.segment_index == 1
    assert best.first.alighting.distance_m == route.cumulative_m[2]
    assert best.second.boarding.distance_m < best.second.alighting.distance_m


def test_technical_failure_at_a_crossing_is_not_absence_of_transport():
    async def walk(start, end):
        if start.lat != end.lat:
            raise ProviderError('unavailable')
        return Walk((start, end), distance_m(start, end), 'fixture')

    with pytest.raises(ProviderError, match='unavailable'):
        plan(transfer_catalog(), walk)


def test_backup_tries_a_different_transfer_when_the_closest_crossing_has_no_path():
    async def walk(start, end):
        if (start.lat == 0 and end.lat == .001
                and max(distance_m(start, FIRST_STOP), distance_m(end, SECOND_STOP)) < 90):
            raise ProviderError('no_path')
        return Walk((start, end), distance_m(start, end), 'fixture')

    result, _ = plan(transfer_catalog(), walk)
    assert result.outcome == 'ready'
    option = result.alternatives[0]
    assert max(distance_m(option.first.alighting.point, FIRST_STOP),
               distance_m(option.second.boarding.point, SECOND_STOP)) >= 90
