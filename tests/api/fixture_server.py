"""Explicit test-only real HTTP server for the frontend integration smoke.

Run with PYTHONPATH at the repo root:
python -m uvicorn tests.api.fixture_server:app --host 127.0.0.1 --port 8001 --no-access-log
No credentials, external network, production switch, or fallback is installed.
"""
import json
from pathlib import Path
from unicodedata import normalize, combining
from rutas_duitama.api.app import create_app
from rutas_duitama.domain import Place, Point, Walk
from rutas_duitama.geometry import distance_m
from rutas_duitama.settings import Settings

contract = Path(__file__).resolve().parents[2] / 'docs/contracts/direct-planner-v1'
direct_query = json.loads((contract / 'historical-examples.json').read_text())['historical_clip']['query']
options_query = json.loads((contract / 'options-examples.json').read_text())['options_request']


def searchable(value: str) -> str:
    return ''.join(char for char in normalize('NFD', value.casefold()) if not combining(char))


fixture_places = (
    # Public landmarks located by the place-search provider once; no live
    # lookup or walking calls are needed when running this fixture.
    ('Éxito', Point(5.82612, -73.033309)),
    ('Nuevo Terminal', Point(5.807598, -73.032161)),
    ('Origen transbordo', Point(**options_query['origin'])),
    ('Destino transbordo', Point(**options_query['destination'])),
    ('Origen público', Point(**direct_query['origin'])),
    ('Destino público', Point(**direct_query['destination'])),
)


class Walking:
    async def walk(self, start, end):
        return Walk((start, end), distance_m(start, end), 'test-only')


class Places:
    async def reverse(self, point):
        return 'Calle pública de ejemplo'

    async def search(self, query, coverage):
        words = searchable(query).split()
        return tuple(
            Place(label, label, point)
            for label, point in fixture_places
            if words and all(word in searchable(label) for word in words)
        )


app = create_app(Settings(api_allowed_origins=('http://127.0.0.1:4178',)), walking=Walking(), places=Places())
