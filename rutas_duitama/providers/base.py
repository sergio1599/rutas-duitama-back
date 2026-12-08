"""Framework independent asynchronous provider protocols."""
from contextvars import ContextVar
from typing import Callable, Literal, Protocol
from rutas_duitama.domain import Coverage, Place, Point, Walk

ProviderErrorKind = Literal['unconfigured', 'unavailable', 'rate_limited', 'timeout', 'no_path', 'invalid_response']
walking_request_guard: ContextVar[Callable[[], None] | None] = ContextVar('walking_request_guard', default=None)

class ProviderError(Exception):
    def __init__(self, kind: ProviderErrorKind):
        if kind not in ('unconfigured', 'unavailable', 'rate_limited', 'timeout', 'no_path', 'invalid_response'):
            raise ValueError('unknown provider error kind')
        self.kind = kind
        super().__init__(kind)

class WalkingProvider(Protocol):
    async def walk(self, start: Point, end: Point) -> Walk: ...

class PlacesProvider(Protocol):
    async def search(self, query: str, coverage: Coverage) -> tuple[Place, ...]: ...
