"""Bounded direct journeys over immutable historical pattern occurrences."""
import asyncio
import math
import time
from collections.abc import Callable

from rutas_duitama.domain import (
    CandidatePair, CatalogSnapshot, DirectQuery, JourneyAlternative,
    PlanResult, Point, StopRule, Walk,
)
from rutas_duitama.geometry import candidate_positions, clip_pattern, distance_m
from rutas_duitama.providers.base import ProviderError, WalkingProvider


class DirectPlanner:
    def __init__(
        self, catalog: CatalogSnapshot, walking: WalkingProvider,
        rules: tuple[StopRule, ...] = (), *, max_pairs: int = 12,
        pairs_per_pattern: int = 2, concurrency: int = 4,
        deadline_s: float = 30, clock: Callable[[], float] = time.monotonic,
    ):
        for value, maximum in ((max_pairs, 12), (pairs_per_pattern, 2), (concurrency, 4)):
            if type(value) is not int or not 1 <= value <= maximum:
                raise ValueError('invalid planner budget')
        if isinstance(deadline_s, bool) or not math.isfinite(deadline_s) or not 0 < deadline_s <= 30:
            raise ValueError('invalid planner deadline')
        self.catalog = catalog
        self.walking = walking
        self.rules = rules
        self.max_pairs = max_pairs
        self.pairs_per_pattern = pairs_per_pattern
        self.concurrency = concurrency
        self.deadline_s = deadline_s
        self.clock = clock

    def _covered(self, point: Point) -> bool:
        west, south, east, north = self.catalog.coverage
        nearest = Point(min(max(point.lat, south), north), min(max(point.lon, west), east))
        return distance_m(point, nearest) <= 800

    def _prohibited(self, pattern_id: str, chainage: float, boarding: bool) -> bool:
        return any(
            rule.pattern_id == pattern_id and rule.start_m <= chainage <= rule.end_m
            and (rule.boarding_prohibited if boarding else rule.alighting_prohibited)
            for rule in self.rules
        )

    @staticmethod
    def _pair_key(pair: CandidatePair):
        return (pair.lower_walk_m, pair.alighting.distance_m - pair.boarding.distance_m,
                pair.pattern_id, pair.boarding.distance_m, pair.alighting.distance_m,
                pair.boarding.segment_index, pair.alighting.segment_index)

    @staticmethod
    def _journey_key(journey: JourneyAlternative):
        return (journey.walk_in.distance_m + journey.walk_out.distance_m,
                journey.bus_distance_m, journey.pattern_id,
                journey.boarding.distance_m, journey.alighting.distance_m, journey.id)

    @staticmethod
    def _walk_gap(walk: Walk, start: Point, end: Point) -> tuple[float, float]:
        if (not isinstance(walk, Walk) or not isinstance(walk.points, tuple)
                or len(walk.points) < 2
                or type(walk.distance_m) not in (int, float)
                or not math.isfinite(walk.distance_m) or walk.distance_m < 0):
            raise ProviderError('invalid_response')
        try:
            for point in walk.points:
                distance_m(point, point)
            gaps = distance_m(start, walk.points[0]), distance_m(end, walk.points[-1])
        except (ValueError, TypeError, AttributeError):
            raise ProviderError('invalid_response') from None
        return gaps

    async def plan(self, query: DirectQuery) -> PlanResult:
        started = self.clock()
        # Validate even early outcomes, independent of HTTP input validation.
        separation = distance_m(query.origin, query.destination)
        if type(query.max_walk_m) is not int or query.max_walk_m not in (300, 500, 800):
            raise ValueError('invalid walking limit')
        if separation < 25:
            return PlanResult('points_too_close', (), False, False)
        if not self._covered(query.origin) or not self._covered(query.destination):
            return PlanResult('outside_coverage', (), False, False)

        limited = False
        pairs = []
        patterns = {pattern.id: pattern for pattern in self.catalog.patterns}
        for pattern in sorted(self.catalog.patterns, key=lambda item: item.id):
            if self.clock() - started >= self.deadline_s:
                raise ProviderError('timeout')
            starts = candidate_positions(pattern, query.origin, query.max_walk_m)
            ends = candidate_positions(pattern, query.destination, query.max_walk_m)
            limited |= starts.limited or ends.limited
            eligible = [
                CandidatePair(pattern.id, board, alight,
                              distance_m(query.origin, board.point) + distance_m(alight.point, query.destination))
                for board in starts.positions for alight in ends.positions
                if alight.distance_m - board.distance_m >= 25
                and not self._prohibited(pattern.id, board.distance_m, True)
                and not self._prohibited(pattern.id, alight.distance_m, False)
            ]
            eligible.sort(key=self._pair_key)
            limited |= len(eligible) > self.pairs_per_pattern
            pairs.extend(eligible[:self.pairs_per_pattern])
        pairs.sort(key=self._pair_key)
        limited |= len(pairs) > self.max_pairs
        pairs = pairs[:self.max_pairs]
        semaphore = asyncio.Semaphore(self.concurrency)

        async def walk(start: Point, end: Point):
            async with semaphore:
                if self.clock() - started >= self.deadline_s:
                    raise ProviderError('timeout')
                return await self.walking.walk(start, end)

        async def verify(pair: CandidatePair):
            results = await asyncio.gather(
                walk(query.origin, pair.boarding.point),
                walk(pair.alighting.point, query.destination), return_exceptions=True,
            )
            technical = any(isinstance(result, BaseException) and
                            (not isinstance(result, ProviderError) or result.kind != 'no_path')
                            for result in results)
            if any(isinstance(result, BaseException) for result in results):
                return None, technical
            walk_in, walk_out = results
            try:
                origin_gap, board_gap = self._walk_gap(walk_in, query.origin, pair.boarding.point)
                alight_gap, destination_gap = self._walk_gap(walk_out, pair.alighting.point, query.destination)
            except ProviderError:
                return None, True
            if (max(origin_gap, board_gap, alight_gap, destination_gap) > 15
                    or max(walk_in.distance_m, walk_out.distance_m) > query.max_walk_m):
                return None, False
            pattern = patterns[pair.pattern_id]
            identity = f'{pattern.id}:{pair.boarding.segment_index}:{pair.boarding.fraction:.12g}:{pair.alighting.segment_index}:{pair.alighting.fraction:.12g}'
            return JourneyAlternative(
                identity, pattern.id, pattern.route_code, pattern.direction, pattern.operator,
                pair.boarding, pair.alighting, walk_in,
                clip_pattern(pattern, pair.boarding, pair.alighting),
                pair.alighting.distance_m - pair.boarding.distance_m, walk_out,
                board_gap, alight_gap, pattern.source_sha256, pattern.geometry_sha256,
            ), False

        tasks = {asyncio.create_task(verify(pair)) for pair in pairs}
        pending = tasks.copy()
        verified = []
        incomplete = False
        expired = False
        try:
            while pending:
                remaining = self.deadline_s - (self.clock() - started)
                if remaining <= 0:
                    expired = True
                    break
                done, pending = await asyncio.wait(pending, timeout=remaining,
                                                   return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    alternative, failed = task.result()
                    incomplete |= failed
                    if alternative is not None:
                        verified.append(alternative)
                if not done:
                    expired = True
                    break
            expired |= self.clock() - started >= self.deadline_s
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        limited |= expired
        ranked = sorted(verified, key=self._journey_key)
        nondominated = []
        for alternative in ranked:
            walking, bus = self._journey_key(alternative)[:2]
            if any(
                self._journey_key(other)[0] <= walking and other.bus_distance_m <= bus
                and (self._journey_key(other)[0] < walking or other.bus_distance_m < bus)
                for other in ranked
            ):
                continue
            nondominated.append(alternative)
        best = {}
        for alternative in nondominated:
            best.setdefault(alternative.pattern_id, alternative)
        alternatives = tuple(list(best.values())[:3])
        if not alternatives:
            if expired:
                raise ProviderError('timeout')
            if incomplete:
                raise ProviderError('unavailable')
        return PlanResult('ready' if alternatives else 'no_direct', alternatives, limited, incomplete)
