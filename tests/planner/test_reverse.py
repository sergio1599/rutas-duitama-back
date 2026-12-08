import asyncio
import httpx
import pytest
from rutas_duitama.domain import Point
from rutas_duitama.providers.ors import OrsPlacesProvider
from rutas_duitama.providers.base import ProviderError

@pytest.mark.parametrize('layer,coordinates,want', [
    ('address', [-73.03, 5.8201], 'Calle ejemplo'),
    ('street', [-73.03, 5.8208], 'Calle ejemplo'),
    ('street', [-73.03, 5.821], None),
    ('locality', [-73.03, 5.82], None),
])
def test_reverse_accepts_only_address_or_street_within_100_metres(layer, coordinates, want):
    def handler(request):
        assert request.url.path == '/pelias/v1/reverse'
        assert request.url.params['point.lat'] == '5.82'
        assert request.url.params['point.lon'] == '-73.03'
        assert request.url.params['layers'] == 'address,street'
        assert request.url.params['boundary.circle.radius'] == '0.1'
        assert request.headers['Authorization'] == 'test-key'
        return httpx.Response(200, json={'type':'FeatureCollection','features':[{'geometry':{'type':'Point','coordinates':coordinates},'properties':{'layer':layer,'label':'Calle ejemplo','distance':0}}]})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await OrsPlacesProvider(client, 'test-key').reverse(Point(5.82, -73.03))
    assert asyncio.run(run()) == want

def test_reverse_rejects_malformed_geometry():
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200,json={'type':'FeatureCollection','features':[{'geometry':{'type':'Point','coordinates':[True,5.82]},'properties':{'layer':'address','label':'Place'}}]}))) as client:
            with pytest.raises(ProviderError, match='invalid_response'):
                await OrsPlacesProvider(client, 'test-key').reverse(Point(5.82,-73.03))
    asyncio.run(run())
