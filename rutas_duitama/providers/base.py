"""Framework independent asynchronous provider protocols."""
from typing import Literal, Protocol
from rutas_duitama.domain import Coverage, Place, Point, Walk

ProviderErrorKind = Literal['unconfigured', 'unavailable', 'timeout', 'no_path', 'invalid_response']

class ProviderError(Exception):
    def __init__(self, kind: ProviderErrorKind):
        if kind not in ('unconfigured', 'unavailable', 'timeout', 'no_path', 'invalid_response'):
            raise ValueError('unknown provider error kind')
        self.kind = kind
        super().__init__(kind)

class WalkingProvider(Protocol):
    async def walk(self, start: Point, end: Point) -> Walk: ...

class PlacesProvider(Protocol):
    async def search(self, query: str, coverage: Coverage) -> tuple[Place, ...]: ...
