"""Bounded one-transfer journeys over the historical catalog."""
import asyncio
from bisect import insort
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import product
import math
from types import MappingProxyType
from typing import Literal

from rutas_duitama.domain import CatalogSnapshot, DirectQuery, Pattern, Point, Position, StopRule, Walk
from rutas_duitama.geometry import EARTH_RADIUS_M, candidate_positions, clip_pattern, distance_m, position_at
from rutas_duitama.planning import PlanningBudget, prohibited, query_outcome, verify_candidates, verify_walks
from rutas_duitama.providers.base import ProviderError, WalkingProvider


_TRANSFER_LIMIT_M = 300
_SAMPLE_STEP_M = 40
_MAX_SAMPLES = 100_000
_MAX_LINK_CHECKS = 500_000
_MAX_CANDIDATES = 4
_NEIGHBORS = tuple(product((-1, 0, 1), repeat=3))
# A chord cannot be longer than the corresponding arc.
_MAX_CHORD_M = 2 * EARTH_RADIUS_M * math.sin(_TRANSFER_LIMIT_M / (2 * EARTH_RADIUS_M))
XYZ = tuple[float, float, float]
Cell = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class _Sample:
    pattern: Pattern
    position: Position
    xyz: XYZ
    cell: Cell


@dataclass(frozen=True)
class TransferIndex:
    catalog: CatalogSnapshot
    cells: Mapping[Cell, tuple[_Sample, ...]]
    by_pattern: Mapping[str, tuple[_Sample, ...]]


@dataclass(frozen=True)
class BusSection:
    pattern: Pattern
    boarding: Position
    alighting: Position
    points: tuple[Point, ...]
    boarding_gap_m: float
    alighting_gap_m: float

    @property
    def distance_m(self):
        return self.alighting.distance_m - self.boarding.distance_m


@dataclass(frozen=True)
class TransferAlternative:
    id: str
    first: BusSection
    second: BusSection
    walk_in: Walk
    walk_transfer: Walk
    walk_out: Walk

    @property
    def walking_distance_m(self):
        return self.walk_in.distance_m + self.walk_transfer.distance_m + self.walk_out.distance_m

    @property
    def bus_distance_m(self):
        return self.first.distance_m + self.second.distance_m


@dataclass(frozen=True)
class TransferPlanResult:
    outcome: Literal['ready', 'no_transfer', 'outside_coverage', 'points_too_close']
    alternatives: tuple[TransferAlternative, ...]
    search_limited: bool
    provider_incomplete: bool


@dataclass(frozen=True)
class _Candidate:
    first: Pattern
    second: Pattern
    boarding: Position
    transfer_out: Position
    transfer_in: Position
    alighting: Position

    def near(self, other):
        return (self.first.id == other.first.id and self.second.id == other.second.id
                and abs(self.transfer_out.distance_m - other.transfer_out.distance_m) < _SAMPLE_STEP_M
                and abs(self.transfer_in.distance_m - other.transfer_in.distance_m) < _SAMPLE_STEP_M)


class _PairCandidates:
    def __init__(self):
        self.closest = []
        self.diverse = []

    def add(self, rank, candidate):
        if len(self.closest) < _MAX_CANDIDATES or rank < self.closest[-1][0]:
            insort(self.closest, (rank, candidate), key=lambda row: row[0])
            del self.closest[_MAX_CANDIDATES:]
        if len(self.diverse) >= _MAX_CANDIDATES and rank >= self.diverse[-1][0]:
            return
        neighbors = [row for row in self.diverse if candidate.near(row[1])]
        if any(rank >= row[0] for row in neighbors):
            return
        self.diverse = [row for row in self.diverse if row not in neighbors]
        insort(self.diverse, (rank, candidate), key=lambda row: row[0])
        del self.diverse[_MAX_CANDIDATES:]


def _samples(pattern):
    last_segment = len(pattern.points) - 2
    for index in range(last_segment + 1):
        segment_m = pattern.cumulative_m[index + 1] - pattern.cumulative_m[index]
        intervals = max(1, math.ceil(segment_m / _SAMPLE_STEP_M))
        for i in range(intervals):
            yield position_at(pattern, index, i / intervals)
    yield position_at(pattern, last_segment, 1.0)


def _earth_xyz(point):
    lat, lon = math.radians(point.lat), math.radians(point.lon)
    horizontal = EARTH_RADIUS_M * math.cos(lat)
    return horizontal * math.cos(lon), horizontal * math.sin(lon), EARTH_RADIUS_M * math.sin(lat)


def build_transfer_index(catalog: CatalogSnapshot) -> TransferIndex:
    cells = defaultdict(list)
    by_pattern = defaultdict(list)
    remaining = _MAX_SAMPLES
    for pattern in sorted(catalog.patterns, key=lambda item: item.id):
        if not remaining:
            break
        for position in _samples(pattern):
            xyz = _earth_xyz(position.point)
            cell = tuple(math.floor(coord / _TRANSFER_LIMIT_M) for coord in xyz)
            sample = _Sample(pattern, position, xyz, cell)
            cells[cell].append(sample)
            by_pattern[pattern.id].append(sample)
            remaining -= 1
            if not remaining:
                break
    return TransferIndex(catalog,
                         MappingProxyType({cell: tuple(rows) for cell, rows in cells.items()}),
                         MappingProxyType({pattern: tuple(rows) for pattern, rows in by_pattern.items()}))


def _position_key(position):
    return position.distance_m, position.segment_index, position.fraction


def _identity(pattern, boarding, alighting):
    return (f'{pattern.id}:{boarding.segment_index}:{boarding.fraction:.12g}'
            f':{alighting.segment_index}:{alighting.fraction:.12g}')


class TransferPlanner:
    def __init__(self, index: TransferIndex, walking: WalkingProvider, rules: tuple[StopRule, ...] = ()):
        self.index = index
        self.walking = walking
        self.rules = rules

    async def _outer_stops(self, point, limit, budget, *, at_origin):
        stops = {}
        for pattern in self.index.catalog.patterns:
            await asyncio.sleep(0)
            if budget.remaining <= 0:
                raise ProviderError('timeout')
            positions = candidate_positions(pattern, point, limit).positions
            ranked = sorted(
                ((distance_m(point, p.point), p) for p in positions
                 if not prohibited(self.rules, pattern.id, p.distance_m, boarding=at_origin)),
                key=lambda item: (item[0], _outer_position_key(item[1], at_origin)),
            )
            if not ranked:
                continue
            for i, sample in enumerate(self.index.by_pattern.get(pattern.id, ())):
                if i % 128 == 0:
                    await asyncio.sleep(0)
                    if budget.remaining <= 0:
                        raise ProviderError('timeout')
                chainage = sample.position.distance_m
                if prohibited(self.rules, pattern.id, chainage, boarding=not at_origin):
                    continue
                for gap, position in ranked:
                    travel = chainage - position.distance_m if at_origin else position.distance_m - chainage
                    if travel >= 25:
                        stops[id(sample)] = (gap, position, travel)
                        break
        return stops

    async def _candidates(self, query, budget):
        starts = await self._outer_stops(query.origin, query.max_walk_m, budget, at_origin=True)
        ends = await self._outer_stops(query.destination, query.max_walk_m, budget, at_origin=False)
        by_route_pair = {}
        checks = 0
        for first in self.index.by_pattern.values():
            for j, out_sample in enumerate(first):
                if j % 64 == 0:
                    await asyncio.sleep(0)
                    if budget.remaining <= 0:
                        raise ProviderError('timeout')
                start = starts.get(id(out_sample))
                if start is None:
                    continue
                x, y, z = out_sample.cell
                first_pattern = out_sample.pattern
                transfer_out = out_sample.position
                for dx, dy, dz in _NEIGHBORS:
                    for in_sample in self.index.cells.get((x + dx, y + dy, z + dz), ()):
                        checks += 1
                        if checks > _MAX_LINK_CHECKS:
                            return _shortlist(by_route_pair)
                        if checks % 1024 == 0:
                            await asyncio.sleep(0)
                            if budget.remaining <= 0:
                                raise ProviderError('timeout')
                        end = ends.get(id(in_sample))
                        second_pattern = in_sample.pattern
                        if end is None or first_pattern.route_code == second_pattern.route_code:
                            continue
                        chord = math.dist(out_sample.xyz, in_sample.xyz)
                        if chord > _MAX_CHORD_M:
                            continue
                        # Great-circle distance on the same sphere as distance_m.
                        middle_gap = 2 * EARTH_RADIUS_M * math.asin(chord / (2 * EARTH_RADIUS_M))
                        access_gap, boarding, first_m = start
                        egress_gap, alighting, second_m = end
                        transfer_in = in_sample.position
                        rank = (access_gap + middle_gap + egress_gap, first_m + second_m,
                                first_pattern.id, second_pattern.id, _position_key(boarding),
                                _position_key(transfer_out), _position_key(transfer_in),
                                _position_key(alighting))
                        pair = (first_pattern.route_code, second_pattern.route_code)
                        if pair not in by_route_pair:
                            if len(by_route_pair) == _MAX_CANDIDATES:
                                worst_pair = max(by_route_pair, key=lambda key: by_route_pair[key].closest[0][0])
                                if rank >= by_route_pair[worst_pair].closest[0][0]:
                                    continue
                                # Only the four best route pairs can reach the provider.
                                del by_route_pair[worst_pair]
                            by_route_pair[pair] = _PairCandidates()
                        candidates = by_route_pair[pair]
                        if (len(candidates.closest) < _MAX_CANDIDATES or rank < candidates.closest[-1][0]
                                or len(candidates.diverse) < _MAX_CANDIDATES or rank < candidates.diverse[-1][0]):
                            candidates.add(rank, _Candidate(first_pattern, second_pattern, boarding,
                                                            transfer_out, transfer_in, alighting))
        return _shortlist(by_route_pair)

    async def plan(self, query: DirectQuery, *, budget: PlanningBudget | None = None) -> TransferPlanResult:
        budget = budget if budget is not None else PlanningBudget(self.walking)
        if outcome := query_outcome(query, self.index.catalog):
            return TransferPlanResult(outcome, (), False, False)
        candidates = await self._candidates(query, budget)

        async def verify(candidate):
            a, b, c, d = (candidate.boarding, candidate.transfer_out,
                          candidate.transfer_in, candidate.alighting)
            walks, failed = await verify_walks(budget, (
                (query.origin, a.point, query.max_walk_m, 0),
                (b.point, c.point, _TRANSFER_LIMIT_M, None),
                (d.point, query.destination, query.max_walk_m, 1),
            ))
            if not walks:
                return None, failed
            (walk_in, (_, board_gap)), (middle, (out_gap, in_gap)), (walk_out, (alight_gap, _)) = walks
            first = BusSection(candidate.first, a, b, clip_pattern(candidate.first, a, b), board_gap, out_gap)
            second = BusSection(candidate.second, c, d, clip_pattern(candidate.second, c, d), in_gap, alight_gap)
            identity = f'{_identity(candidate.first, a, b)}|{_identity(candidate.second, c, d)}'
            return TransferAlternative(identity, first, second, walk_in, middle, walk_out), False

        verified, incomplete, expired = await verify_candidates(
            budget, (verify(candidate) for candidate in candidates),
        )
        best = {}
        for option in sorted(verified, key=lambda a: (a.walking_distance_m, a.bus_distance_m, a.id)):
            best.setdefault((option.first.pattern.id, option.second.pattern.id), option)
        alternatives = tuple(list(best.values())[:3])
        if not alternatives:
            if expired:
                raise ProviderError('timeout')
            if incomplete:
                raise ProviderError('unavailable')
        # Transfer links are sampled and candidate verification is bounded.
        return TransferPlanResult('ready' if alternatives else 'no_transfer', alternatives, True, incomplete)


def _outer_position_key(position, at_origin):
    return (-position.distance_m if at_origin else position.distance_m,
            position.segment_index, position.fraction)


def _shortlist(by_route_pair):
    preferred = sorted(pair.closest[0] for pair in by_route_pair.values())
    diverse = sorted(row for pair in by_route_pair.values() for row in pair.diverse[1:])
    remaining = sorted(row for pair in by_route_pair.values() for row in pair.closest[1:])
    unique = {rank: candidate for rank, candidate in preferred + diverse + remaining}
    return tuple(list(unique.values())[:_MAX_CANDIDATES])
