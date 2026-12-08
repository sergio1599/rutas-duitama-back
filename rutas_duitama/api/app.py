"""Version-one direct planner API; historical catalog and private providers."""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import asdict
import logging
import time

import httpx
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from rutas_duitama.catalog import load_catalog
from rutas_duitama.domain import DirectQuery, Point
from rutas_duitama.planner import DirectPlanner
from rutas_duitama.providers.base import ProviderError
from rutas_duitama.providers.ors import OrsPlacesProvider, OrsWalkingProvider
from rutas_duitama.settings import Settings
from .schemas import DirectRequest, DirectResponse, ErrorResponse, HealthResponse, PlacesRequest, PlacesResponse, ReverseRequest, ReverseResponse

logger = logging.getLogger(__name__)

class _PrivateTransportLogs(logging.Filter):
    def filter(self, record):
        record.msg = 'HTTP transport activity'
        record.args = ()
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        return True

def _private_logging():
    # HTTPX records full URLs; httpcore DEBUG records headers and request data.
    private_filter = _PrivateTransportLogs()
    loggers = [logging.getLogger(name) for name in ('httpx', 'httpcore', 'httpcore.connection', 'httpcore.http11', 'httpcore.http2', 'httpcore.proxy', 'uvicorn.access')]
    for transport_logger in loggers:
        transport_logger.addFilter(private_filter)
    return loggers, private_filter

def _error(code):
    status, message = {
        'invalid_input': (422, 'Invalid request.'),
        'provider_unavailable': (503, 'Provider unavailable.'),
        'planning_timeout': (504, 'Planning deadline exceeded.'),
    }[code]
    return JSONResponse(status_code=status, content={'code':code,'message':message})

def _provider_error(error):
    return _error('planning_timeout' if isinstance(error, (asyncio.TimeoutError, ProviderError)) and
                  (not isinstance(error, ProviderError) or error.kind == 'timeout') else 'provider_unavailable')

def _line(points):
    return {'type':'LineString','coordinates':[[point.lon,point.lat] for point in points]}

def _alternative(a):
    def suggested(position, gap, endpoint):
        return {'kind':'suggested','position':asdict(position),'gap_m':gap,
                'walking_endpoint':asdict(endpoint),'stopping_validity':'unverified','access_validity':'unverified'}
    def walk(value):
        return {'kind':'walk','distance_m':value.distance_m,'geometry':_line(value.points),'provenance':{'provider':value.provider}}
    return {'id':a.id,'pattern_id':a.pattern_id,'route_code':a.route_code,'direction':a.direction,'operator':a.operator,
            'boarding':suggested(a.boarding,a.boarding_gap_m,a.walk_in.points[-1]),
            'alighting':suggested(a.alighting,a.alighting_gap_m,a.walk_out.points[0]),
            'legs':[walk(a.walk_in),{'kind':'bus','distance_m':a.bus_distance_m,'geometry':_line(a.bus_points),
                                    'provenance':{'pattern_id':a.pattern_id,'source_sha256':a.source_sha256,'geometry_sha256':a.geometry_sha256}},walk(a.walk_out)],
            'operational_validity':'unverified'}

def create_app(settings: Settings | None = None, *, catalog_loader=load_catalog, walking=None, places=None) -> FastAPI:
    settings = settings if settings is not None else Settings.from_env()

    @asynccontextmanager
    async def lifespan(app):
        app.state.catalog = catalog_loader(settings.catalog_directory)
        # Share one bounded client; no redirects or automatic retries.
        limits = httpx.Limits(max_connections=4, max_keepalive_connections=4)
        async with httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(retries=0, limits=limits),
            follow_redirects=False, timeout=8.0,
        ) as transport:
            app.state.walking = walking if walking is not None else (OrsWalkingProvider(transport,settings.ors_api_key) if settings.ors_api_key else None)
            app.state.places = places if places is not None else (OrsPlacesProvider(transport,settings.ors_api_key) if settings.ors_api_key else None)
            loggers, private_filter = _private_logging()
            try:
                yield
            finally:
                for transport_logger in loggers:
                    transport_logger.removeFilter(private_filter)

    app = FastAPI(title='Duitama direct planner',version='1',lifespan=lifespan)
    app.add_middleware(CORSMiddleware,allow_origins=list(settings.api_allowed_origins),allow_methods=['GET','POST'],allow_headers=['Content-Type'])

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        return _error('invalid_input')

    @app.middleware('http')
    async def safe_records(request, call_next):
        started = time.monotonic()
        try:
            response = await call_next(request)
        except Exception:
            # Do not attach raw exceptions, request bodies, paths or queries.
            response = _error('provider_unavailable')
        logger.info('API response status=%s duration_ms=%.1f',response.status_code,(time.monotonic()-started)*1000)
        return response

    def catalog_version():
        snapshot = app.state.catalog
        return {'sha256':snapshot.catalog_sha256,'source_commit':snapshot.source_commit}

    errors = {status:{'model':ErrorResponse} for status in (422,503,504)}
    # Keep the published description stable across Python HTTP status phrases.
    errors[422]['description'] = 'Unprocessable Content'

    @app.get('/api/v1/health',response_model=HealthResponse)
    async def health():
        return HealthResponse(catalog=catalog_version(),providers={'places':app.state.places is not None,'walking':app.state.walking is not None})

    @app.post('/api/v1/places/search',response_model=PlacesResponse,responses=errors)
    async def search(body: PlacesRequest):
        if app.state.places is None: return _error('provider_unavailable')
        try:
            result = await asyncio.wait_for(app.state.places.search(body.query,app.state.catalog.coverage),timeout=30)
            return PlacesResponse(places=[asdict(place) for place in result])
        except Exception as error:
            return _provider_error(error)

    @app.post('/api/v1/places/reverse',response_model=ReverseResponse,responses=errors)
    async def reverse(body: ReverseRequest):
        provider = app.state.places
        if provider is None or not callable(getattr(provider, 'reverse', None)):
            return _error('provider_unavailable')
        try:
            label = await asyncio.wait_for(provider.reverse(Point(**body.point.model_dump())), timeout=30)
            return ReverseResponse(label=label)
        except Exception as error:
            return _provider_error(error)

    @app.post('/api/v1/journeys/direct',response_model=DirectResponse,responses=errors)
    async def direct(body: DirectRequest):
        if app.state.walking is None: return _error('provider_unavailable')
        try:
            result = await DirectPlanner(app.state.catalog,app.state.walking).plan(
                DirectQuery(Point(**body.origin.model_dump()),Point(**body.destination.model_dump()),body.max_walk_m))
            return DirectResponse(catalog=catalog_version(),outcome=result.outcome,
                                  alternatives=[_alternative(a) for a in result.alternatives],
                                  search_limited=result.search_limited,provider_incomplete=result.provider_incomplete)
        except Exception as error:
            return _provider_error(error)
    return app
