"""Bounded direct journeys over immutable historical pattern occurrences."""
import math
import time
from collections.abc import Callable

from rutas_duitama.domain import (
    CandidatePair, CatalogSnapshot, DirectQuery, JourneyAlternative,
    PlanResult, StopRule,
)
from rutas_duitama.geometry import candidate_positions, clip_pattern, distance_m
from rutas_duitama.planning import PlanningBudget, prohibited, query_outcome, verify_candidates, verify_walks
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

    async def plan(
        self, query: DirectQuery, *, budget: PlanningBudget | None = None, diversify_routes: bool = False,
    ) -> PlanResult:
        budget = budget if budget is not None else PlanningBudget(
            self.walking, self.deadline_s, self.concurrency, self.clock,
        )
        if outcome := query_outcome(query, self.catalog):
            return PlanResult(outcome, (), False, False)

        limited = False
        pairs = []
        patterns = {pattern.id: pattern for pattern in self.catalog.patterns}
        for pattern in sorted(self.catalog.patterns, key=lambda item: item.id):
            if budget.remaining <= 0:
                raise ProviderError('timeout')
            starts = candidate_positions(pattern, query.origin, query.max_walk_m)
            ends = candidate_positions(pattern, query.destination, query.max_walk_m)
            limited |= starts.limited or ends.limited
            eligible = [
                CandidatePair(pattern.id, board, alight,
                              distance_m(query.origin, board.point) + distance_m(alight.point, query.destination))
                for board in starts.positions for alight in ends.positions
                if alight.distance_m - board.distance_m >= 25
                and not prohibited(self.rules, pattern.id, board.distance_m, boarding=True)
                and not prohibited(self.rules, pattern.id, alight.distance_m, boarding=False)
            ]
            eligible.sort(key=self._pair_key)
            limited |= len(eligible) > self.pairs_per_pattern
            pairs.extend(eligible[:self.pairs_per_pattern])
        pairs.sort(key=self._pair_key)
        limited |= len(pairs) > self.max_pairs
        pairs = pairs[:self.max_pairs]
        async def verify(pair: CandidatePair):
            walks, failed = await verify_walks(budget, (
                (query.origin, pair.boarding.point, query.max_walk_m, 0),
                (pair.alighting.point, query.destination, query.max_walk_m, 1),
            ))
            if not walks:
                return None, failed
            (walk_in, (_, board_gap)), (walk_out, (alight_gap, _)) = walks
            pattern = patterns[pair.pattern_id]
            identity = f'{pattern.id}:{pair.boarding.segment_index}:{pair.boarding.fraction:.12g}:{pair.alighting.segment_index}:{pair.alighting.fraction:.12g}'
            return JourneyAlternative(
                identity, pattern.id, pattern.route_code, pattern.direction, pattern.operator,
                pair.boarding, pair.alighting, walk_in,
                clip_pattern(pattern, pair.boarding, pair.alighting),
                pair.alighting.distance_m - pair.boarding.distance_m, walk_out,
                board_gap, alight_gap, pattern.source_sha256, pattern.geometry_sha256,
            ), False

        verified, incomplete, expired = await verify_candidates(budget, (verify(pair) for pair in pairs))
        limited |= expired
        ranked = sorted(verified, key=self._journey_key)
        if diversify_routes:
            best = {}
            for alternative in ranked:
                best.setdefault(alternative.route_code, alternative)
            alternatives = tuple(list(best.values())[:6])
        else:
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
