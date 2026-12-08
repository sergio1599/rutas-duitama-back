import asyncio
import pytest
from rutas_duitama.providers.cache import TTLCache


def test_cache_expires_and_evicts():
    now = [0.]
    cache = TTLCache(max_entries=2, ttl_seconds=300, clock=lambda: now[0])
    cache.set('a', 1)
    cache.set('b', 2)
    assert cache.get('a') == 1
    cache.set('c', 3)
    assert cache.get('b') is None
    now[0] = 300
    assert cache.get('a') is None
    assert cache.get('c') is None


def test_cache_concurrent_success_only():
    async def exercise():
        cache = TTLCache()
        calls = []
        async def load():
            calls.append(1)
            await asyncio.sleep(0)
            return 'ok'
        assert await asyncio.gather(*(cache.get_or_create('a', load) for _ in range(20))) == ['ok'] * 20
        assert len(calls) == 1
        async def fail():
            raise ValueError('failed')
        for _ in range(2):
            with pytest.raises(ValueError):
                await cache.get_or_create('b', fail)
        assert cache.get('b') is None
    asyncio.run(exercise())


@pytest.mark.parametrize('kwargs', [{'max_entries': 0}, {'ttl_seconds': 0}, {'ttl_seconds': float('nan')}])
def test_invalid_cache_limits(kwargs):
    with pytest.raises(ValueError):
        TTLCache(**kwargs)
