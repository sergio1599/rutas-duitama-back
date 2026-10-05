"""Explicit test-only real HTTP server for the frontend integration smoke.

Run with PYTHONPATH at the repo root:
python -m uvicorn tests.api.fixture_server:app --host 127.0.0.1 --port 8001 --no-access-log
No credentials, external network, production switch, or fallback is installed.
"""
import json
from pathlib import Path
from rutas_duitama.api.app import create_app
from rutas_duitama.domain import Place, Point, Walk
from rutas_duitama.geometry import distance_m
from rutas_duitama.settings import Settings

fixture = json.loads((Path(__file__).resolve().parents[2] / 'docs/contracts/direct-planner-v1/historical-examples.json').read_text())['historical_clip']


class Walking:
    async def walk(self, start, end):
        return Walk((start, end), distance_m(start, end), 'test-only')


class Places:
    async def reverse(self, point):
        return 'Calle pública de ejemplo'

    async def search(self, query, coverage):
        endpoint = 'origin' if query == 'Origen público' else 'destination'
        return (Place(endpoint, query, Point(**fixture['query'][endpoint])),)


app = create_app(Settings(api_allowed_origins=('http://127.0.0.1:4178',)), walking=Walking(), places=Places())
