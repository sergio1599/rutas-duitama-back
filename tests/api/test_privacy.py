import logging
import pytest
from test_app import client, Walking, PREFIX, QUERY

def test_invalid_body_does_not_echo_input(caplog):
    secret = 'PRIVATE_ADDRESS_API_KEY'
    with client() as c, caplog.at_level(logging.DEBUG):
        response = c.post(PREFIX+'/journeys/direct',json={'origin':secret})
    assert response.status_code == 422
    assert response.json()['code'] == 'invalid_input'
    assert secret not in response.text + caplog.text

def test_queries_not_in_access_logs(caplog):
    secret = 'PRIVATE_COORDINATES_KEY'
    with client(walking=Walking(RuntimeError(secret))) as c, caplog.at_level(logging.DEBUG):
        response = c.post(PREFIX+'/journeys/direct?query='+secret,json=QUERY)
    assert response.status_code == 503
    assert secret not in response.text + caplog.text

@pytest.mark.parametrize('name',['httpx','httpcore.connection','httpcore.http11','uvicorn.access'])
def test_transport_and_access_debug_records_are_sanitized(caplog,name):
    secret = 'PRIVATE_ADDRESS_API_KEY'
    with client(), caplog.at_level(logging.DEBUG):
        try: raise RuntimeError(secret)
        except RuntimeError: logging.getLogger(name).debug('Request %s',secret,exc_info=True)
    assert secret not in caplog.text

def test_unexpected_places_error_does_not_echo_input(caplog):
    class BrokenPlaces:
        async def search(self,query,coverage): raise RuntimeError(query)
    secret = 'PRIVATE_ADDRESS_API_KEY'
    with client(places=BrokenPlaces()) as c,caplog.at_level(logging.DEBUG):
        response = c.post(PREFIX+'/places/search',json={'query':secret})
    assert response.status_code == 503
    assert secret not in response.text+caplog.text
