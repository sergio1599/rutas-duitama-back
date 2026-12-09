"""Smoke-test the packaged Valhalla graph through the journey API."""
import asyncio
from pathlib import Path

import httpx

from rutas_duitama.api.app import create_app
from rutas_duitama.settings import Settings


async def main():
    app = create_app(Settings(valhalla_config=Path('data/walking/valhalla.json')))
    origin = {'lat': 5.82612, 'lon': -73.033309}
    destination = {'lat': 5.807598, 'lon': -73.032161}
    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url='http://local',
    ) as client:
        for start, end in ((origin, destination), (destination, origin)):
            response = await client.post('/api/v1/journeys/options', json={
                'origin': start, 'destination': end, 'max_walk_m': 800,
            })
            response.raise_for_status()
            result = response.json()
            assert result['outcome'] == 'ready' and not result['provider_incomplete']
            walks = [
                leg for option in result['alternatives']
                for leg in option.get('journey', option)['legs'] if leg['kind'] == 'walk'
            ]
            assert walks and all(leg['provenance']['provider'] == 'valhalla' for leg in walks)


if __name__ == '__main__':
    asyncio.run(main())
