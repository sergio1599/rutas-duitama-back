"""Common coverage, walking validation and bounded candidate verification."""
import asyncio
from contextlib import nullcontext
import math
import time

from rutas_duitama.domain import Point, Walk
from rutas_duitama.geometry import distance_m
from rutas_duitama.providers.base import ProviderError, walking_request_guard


PLACE_SNAP_LIMIT_M = 75


def query_outcome(query, catalog):
    separation = distance_m(query.origin, query.destination)
    if type(query.max_walk_m) is not int or query.max_walk_m not in (300, 500, 800):
        raise ValueError('invalid walking limit')
    if separation < 25:
        return 'points_too_close'

    west, south, east, north = catalog.coverage
    for point in (query.origin, query.destination):
        nearest = Point(min(max(point.lat, south), north), min(max(point.lon, west), east))
        if distance_m(point, nearest) > 800:
            return 'outside_coverage'
    return None


def prohibited(rules, pattern_id, chainage, *, boarding):
    return any(
        rule.pattern_id == pattern_id and rule.start_m <= chainage <= rule.end_m
        and (rule.boarding_prohibited if boarding else rule.alighting_prohibited)
        for rule in rules
    )


def walk_gaps(walk: Walk, start: Point, end: Point) -> tuple[float, float]:
    if (not isinstance(walk, Walk) or not isinstance(walk.points, tuple)
            or len(walk.points) < 2
            or not isinstance(walk.provider, str)
            or type(walk.distance_m) not in (int, float)
            or not math.isfinite(walk.distance_m) or walk.distance_m < 0):
        raise ProviderError('invalid_response')
    try:
        for point in walk.points:
            distance_m(point, point)
        return distance_m(start, walk.points[0]), distance_m(end, walk.points[-1])
    except (ValueError, TypeError, AttributeError):
        raise ProviderError('invalid_response') from None


class PlanningBudget:
    """Share a deadline, concurrency limit and provider cutoff for one request."""

    def __init__(self, provider, deadline_s=30, concurrency=4, clock=time.monotonic, *, shared=None):
        self.provider = provider
        self.clock = clock if shared is None else shared.clock
        self.deadline = clock() + deadline_s if shared is None else shared.deadline
        self.semaphore = asyncio.Semaphore(concurrency) if shared is None else shared.semaphore
        self.search_slots = nullcontext() if shared is None else asyncio.Semaphore(3)
        self._root = self if shared is None else shared._root
        if shared is None:
            self._rate_limited = False

    def for_search(self):
        # Leave a slot for the other mode even if this mode's provider calls stall.
        return PlanningBudget(self.provider, shared=self)

    @property
    def remaining(self):
        return self.deadline - self.clock()

    @property
    def rate_limited(self):
        return self._root._rate_limited

    def _check_walk_allowed(self):
        if self.rate_limited:
            raise ProviderError('rate_limited')
        if self.remaining <= 0:
            raise ProviderError('timeout')

    async def walk(self, start, end):
        async with self.search_slots, self.semaphore:
            self._check_walk_allowed()
            token = walking_request_guard.set(self._check_walk_allowed)
            try:
                return await self.provider.walk(start, end)
            except ProviderError as error:
                if error.kind == 'rate_limited':
                    self._root._rate_limited = True
                raise
            finally:
                walking_request_guard.reset(token)


async def verify_walks(budget, legs):
    """Return each validated walk and its endpoint gaps, plus failure status."""
    walks = await asyncio.gather(
        *(budget.walk(start, end) for start, end, _, _ in legs), return_exceptions=True,
    )
    verified = []
    technical = False
    for walk, (start, end, limit, place_endpoint) in zip(walks, legs):
        if isinstance(walk, BaseException):
            technical |= not isinstance(walk, ProviderError) or walk.kind != 'no_path'
            continue
        try:
            gaps = walk_gaps(walk, start, end)
        except ProviderError:
            technical = True
            continue
        limits = [15, 15]
        if place_endpoint is not None:
            limits[place_endpoint] = PLACE_SNAP_LIMIT_M
        place_gap = gaps[place_endpoint] if place_endpoint is not None else 0
        if all(gap <= maximum for gap, maximum in zip(gaps, limits)) and walk.distance_m + place_gap <= limit:
            verified.append((walk, gaps))
    return (verified if len(verified) == len(legs) else []), technical


async def verify_candidates(budget, candidates):
    tasks = {asyncio.create_task(candidate) for candidate in candidates}
    pending = tasks.copy()
    verified = []
    incomplete = False
    try:
        while pending:
            done = {task for task in pending if task.done()}
            if done:
                pending -= done
            elif budget.remaining > 0:
                done, pending = await asyncio.wait(
                    pending, timeout=max(0, budget.remaining),
                    return_when=asyncio.FIRST_COMPLETED,
                )
            if not done:
                break
            for task in done:
                alternative, failed = task.result()
                incomplete |= failed
                if alternative is not None:
                    verified.append(alternative)
        return verified, incomplete, bool(pending) or budget.remaining <= 0
    finally:
        for task in pending:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
