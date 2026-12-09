import asyncio
import pytest
from rutas_duitama.domain import CatalogSnapshot, DirectQuery, Pattern, Point, StopRule, Walk
from rutas_duitama.geometry import distance_m
from rutas_duitama.planner import DirectPlanner
from rutas_duitama.providers.base import ProviderError
from .fakes import FakeWalking


def pattern(name='a', lat=0, points=None):
    points = points or (Point(lat, 0), Point(lat, .01))
    cumulative = [0.]
    for a, b in zip(points, points[1:]):
        cumulative.append(cumulative[-1] + distance_m(a, b))
    return Pattern(name, name, 1, None, points, tuple(cumulative), 'source', 'geometry')


def catalog(*patterns):
    return CatalogSnapshot(patterns or (pattern(),), 'catalog', 'commit', (-.01, -.01, .02, .01))


def query(origin=Point(.001, .002), destination=Point(.001, .008), limit=500):
    return DirectQuery(origin, destination, limit)


def plan(planner, q=None):
    return asyncio.run(planner.plan(q or query()))


def test_boarding_precedes_alighting():
    result = plan(DirectPlanner(catalog(), FakeWalking()))
    assert result.outcome == 'ready'
    a = result.alternatives[0]
    assert a.alighting.distance_m > a.boarding.distance_m
    assert a.bus_distance_m >= 25
    assert plan(DirectPlanner(catalog(), FakeWalking()), query(Point(0,.008), Point(0,.002))).outcome == 'no_direct'


def test_vertex_only_walk_can_board_corner_for_short_direct_bus():
    origin, corner, destination = Point(.001, .003), Point(0, .004), Point(.0005, .004)
    p = pattern(points=(Point(0, 0), corner, Point(.004, .004)))
    async def vertex_only(start, end):
        if (start, end) not in ((origin, corner), (destination, destination)):
            raise ProviderError('no_path')
        return Walk((start, end), distance_m(start, end), 'fake')
    result = plan(DirectPlanner(catalog(p), FakeWalking(vertex_only)), query(origin, destination))
    assert result.outcome == 'ready'
    alternative = result.alternatives[0]
    assert alternative.boarding.point == corner
    assert alternative.alighting.point == destination
    assert alternative.walk_in.distance_m == pytest.approx(157.3, abs=.1)
    assert alternative.bus_distance_m == pytest.approx(55.6, abs=.1)


def test_flexible_point_not_distant_stop():
    a = plan(DirectPlanner(catalog(), FakeWalking())).alternatives[0]
    assert a.boarding.point.lon == pytest.approx(.002)
    assert a.alighting.point.lon == pytest.approx(.008)
    assert a.bus_points == (a.boarding.point, a.alighting.point)


def test_both_walks_respect_limit():
    async def long_walk(start, end):
        return Walk((start,end), 501, 'fake')
    assert plan(DirectPlanner(catalog(), FakeWalking(long_walk))).outcome == 'no_direct'


def test_max_12_pairs_24_calls_4_concurrent():
    provider = FakeWalking()
    result = plan(DirectPlanner(catalog(*(pattern(str(i)) for i in range(20))), provider))
    assert result.search_limited
    assert len(provider.calls) == 24
    assert provider.peak <= 4
    assert len(result.alternatives) == 3


def test_truncated_empty_is_not_no_transport():
    async def missing(start,end):
        raise ProviderError('no_path')
    result = plan(DirectPlanner(catalog(*(pattern(str(i)) for i in range(20))), FakeWalking(missing)))
    assert result.outcome == 'no_direct' and result.search_limited
    assert not result.provider_incomplete


def test_partial_provider_failure():
    async def partial(start,end):
        if start.lat == .0001 or end.lat == .0001:
            raise ProviderError('unavailable')
        return Walk((start,end), distance_m(start,end), 'fake')
    result = plan(DirectPlanner(catalog(pattern('a'), pattern('b', .0001)), FakeWalking(partial)))
    assert result.outcome == 'ready' and result.provider_incomplete
    async def outage(start,end):
        raise ProviderError('unavailable')
    with pytest.raises(ProviderError, match='unavailable'):
        plan(DirectPlanner(catalog(), FakeWalking(outage)))


def test_invalid_provider_response_without_alternatives_is_unavailable():
    async def invalid(start, end):
        raise ProviderError('invalid_response')
    with pytest.raises(ProviderError, match='unavailable'):
        plan(DirectPlanner(catalog(), FakeWalking(invalid)))


def test_invalid_provider_response_preserves_valid_partial_alternative():
    async def partial(start, end):
        if start.lat == .0001 or end.lat == .0001:
            raise ProviderError('invalid_response')
        return Walk((start, end), distance_m(start, end), 'fake')
    result = plan(DirectPlanner(catalog(pattern('a'), pattern('b', .0001)), FakeWalking(partial)))
    assert result.outcome == 'ready'
    assert result.provider_incomplete
    assert [alternative.pattern_id for alternative in result.alternatives] == ['a']


def test_deadline_returns_verified_results_or_timeout():
    async def stuck(start,end):
        await asyncio.Event().wait()
    provider = FakeWalking(stuck)
    with pytest.raises(ProviderError, match='timeout'):
        plan(DirectPlanner(catalog(), provider, deadline_s=.01))
    assert provider.cancelled == 4 and provider.active == 0
    ticks = [0.]
    async def expires(start,end):
        ticks[0] = 31.
        return Walk((start,end), distance_m(start,end), 'fake')
    result = plan(DirectPlanner(catalog(pattern('a'), pattern('b')), FakeWalking(expires), clock=lambda: ticks[0]))
    assert result.outcome == 'ready' and result.search_limited


def test_prohibited_interval_excludes_endpoint():
    rule = StopRule('a', 0, 400, True, False)
    provider = FakeWalking()
    assert plan(DirectPlanner(catalog(), provider, (rule,))).outcome == 'no_direct'
    assert not provider.calls


def test_deterministic_three_distinct_senses():
    c = catalog(*(pattern(name) for name in ('d','c','b','a')))
    result = plan(DirectPlanner(c, FakeWalking()))
    assert [a.pattern_id for a in result.alternatives] == ['a','b','c']
    assert result == plan(DirectPlanner(c, FakeWalking()))


def test_early_outcomes_do_not_call_provider():
    p = FakeWalking()
    planner = DirectPlanner(catalog(), p)
    assert plan(planner, query(Point(1,1))).outcome == 'outside_coverage'
    assert plan(planner, query(Point(0,0), Point(0,.0001))).outcome == 'points_too_close'
    assert not p.calls


def test_public_place_gap_keeps_walk_geometry_and_counts_toward_limit():
    origin, destination = Point(.001, .002), Point(.001, .008)

    async def walk(start, end):
        if start == origin:
            return Walk((Point(start.lat - .00045, start.lon), end), 270, 'fake')
        return Walk((start, Point(end.lat - .00045, end.lon)), 100, 'fake')

    planner = DirectPlanner(catalog(), FakeWalking(walk))
    result = plan(planner, query(origin, destination))
    assert result.outcome == 'ready'
    assert result.alternatives[0].walk_in.points[0] != origin
    assert result.alternatives[0].walk_out.points[-1] != destination
    assert plan(planner, query(origin, destination, 300)).outcome == 'no_direct'


def test_snap_beyond_limit_discards_pair():
    async def invalid(start,end):
        return Walk((Point(start.lat+.001,start.lon), end), 100, 'fake')
    result = plan(DirectPlanner(catalog(), FakeWalking(invalid)))
    assert result.outcome == 'no_direct' and not result.provider_incomplete


def test_repeated_street_keeps_later_alighting_occurrence():
    p = pattern(points=(Point(0,0),Point(0,.01),Point(0,0),Point(0,.01)))
    rule = StopRule('a', p.cumulative_m[1], p.cumulative_m[-1], True, False)
    result = plan(DirectPlanner(catalog(p), FakeWalking(), (rule,)), query(Point(0,.008),Point(0,.002)))
    a = result.alternatives[0]
    assert a.alighting.distance_m > a.boarding.distance_m
    assert a.bus_points[1] == Point(0,.01)
    assert len(a.bus_points) == 3


def test_caller_cancellation_drains_walks():
    async def scenario():
        started = asyncio.Event()
        async def stuck(start,end):
            started.set()
            await asyncio.Event().wait()
        provider = FakeWalking(stuck)
        task = asyncio.create_task(DirectPlanner(catalog(), provider).plan(query()))
        await asyncio.wait_for(started.wait(), .1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert provider.active == 0
    asyncio.run(scenario())


@pytest.mark.parametrize('bad', [float('nan'), float('inf'), -1, 'bad'])
def test_malformed_walk_distance_is_technical_failure(bad):
    async def invalid(start,end):
        return Walk((start,end), bad, 'fake')
    with pytest.raises(ProviderError, match='unavailable'):
        plan(DirectPlanner(catalog(), FakeWalking(invalid)))


def test_bus_shorter_than_25_never_calls_provider():
    provider = FakeWalking()
    # Query is separated by >25m, while the entire pattern is only 11m.
    q = query(Point(.001,.002),Point(-.001,.0021))
    short = pattern(points=(Point(0, .002), Point(0, .0021)))
    assert plan(DirectPlanner(catalog(short),provider), q).outcome == 'no_direct'
    assert not provider.calls


def test_no_path_and_technical_failure_is_outage():
    async def mixed(start,end):
        raise ProviderError('no_path' if start.lat == .001 else 'unavailable')
    with pytest.raises(ProviderError, match='unavailable'):
        plan(DirectPlanner(catalog(),FakeWalking(mixed)))


def test_provider_internal_cancellation_is_not_absence_of_transport():
    async def cancelled(start,end):
        raise asyncio.CancelledError
    with pytest.raises(ProviderError, match='unavailable'):
        plan(DirectPlanner(catalog(),FakeWalking(cancelled)))


def test_accepted_gap_remains_uncertainty_without_connector():
    async def offset(start,end):
        return Walk((start,Point(end.lat+.00005,end.lon)), 120, 'fake')
    a = plan(DirectPlanner(catalog(),FakeWalking(offset))).alternatives[0]
    assert 0 < a.boarding_gap_m < 15
    assert a.bus_points[0] == a.boarding.point
    assert a.walk_in.points[-1] != a.bus_points[0]


def test_one_best_pair_per_sense_after_verification():
    p = pattern(points=(Point(0,0),Point(0,.01),Point(0,0),Point(0,.01)))
    provider = FakeWalking()
    result = plan(DirectPlanner(catalog(p),provider))
    assert len(provider.calls) == 4
    assert len(result.alternatives) == 1
    assert result.search_limited


@pytest.mark.parametrize('kwargs', [{'max_pairs':13}, {'pairs_per_pattern':3}, {'concurrency':5}, {'deadline_s':31}])
def test_budget_configuration_cannot_exceed_global_caps(kwargs):
    with pytest.raises(ValueError):
        DirectPlanner(catalog(),FakeWalking(),**kwargs)


def test_dominated_journey_is_removed_across_senses():
    far = pattern('far',points=(Point(-.001,0),Point(-.001,.004),Point(-.01,.005),
                               Point(-.001,.006),Point(-.001,.01)))
    result = plan(DirectPlanner(catalog(far,pattern('near')),FakeWalking()))
    assert [a.pattern_id for a in result.alternatives] == ['near']


@pytest.mark.parametrize('long_start', [True, False])
def test_each_extreme_has_its_own_walking_limit(long_start):
    async def asymmetric(start,end):
        incoming = start.lat == .001
        return Walk((start,end),501 if incoming == long_start else 100,'fake')
    assert plan(DirectPlanner(catalog(),FakeWalking(asymmetric))).outcome == 'no_direct'


def test_deadline_preserves_completed_pair_and_cancels_remaining():
    async def delayed(start,end):
        if start.lat == .0001 or end.lat == .0001:
            await asyncio.Event().wait()
        return Walk((start,end),distance_m(start,end),'fake')
    provider = FakeWalking(delayed)
    result = plan(DirectPlanner(catalog(pattern('a'),pattern('b',.0001)),provider,deadline_s=.02))
    assert result.outcome == 'ready' and result.search_limited
    assert [a.pattern_id for a in result.alternatives] == ['a']
    assert provider.active == 0 and provider.cancelled == 4
