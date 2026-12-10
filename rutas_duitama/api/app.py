"""Version-one journey planner API over the historical catalog."""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import asdict
import logging
import time

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from rutas_duitama.catalog import load_catalog
from rutas_duitama.domain import DirectQuery, JourneyAlternative, Point
from rutas_duitama.planner import DirectPlanner
from rutas_duitama.planning import PLACE_SNAP_LIMIT_M, PlanningBudget, query_outcome
from rutas_duitama.providers.base import ProviderError
from rutas_duitama.providers.ors import OrsPlacesProvider, OrsWalkingProvider
from rutas_duitama.providers.valhalla import ValhallaWalkingProvider
from rutas_duitama.settings import Settings
from rutas_duitama.transfers import TransferPlanner, build_transfer_index
from .schemas import DirectRequest, DirectResponse, ErrorResponse, HealthResponse, OptionsResponse, PlacesRequest, PlacesResponse, ReverseRequest, ReverseResponse

logger = logging.getLogger(__name__)
OPTIONS_DEADLINE_S = 30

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
        'provider_rate_limited': (429, 'Provider rate limited.'),
        'provider_unavailable': (503, 'Provider unavailable.'),
        'planning_timeout': (504, 'Planning deadline exceeded.'),
    }[code]
    return JSONResponse(status_code=status, content={'code':code,'message':message})

def _provider_error(error):
    return _error('planning_timeout' if isinstance(error, (asyncio.TimeoutError, ProviderError)) and
                  (not isinstance(error, ProviderError) or error.kind == 'timeout') else 'provider_unavailable')

def _line(points):
    return {'type':'LineString','coordinates':[[point.lon,point.lat] for point in points]}

def _suggested(position, gap, endpoint):
    return {'kind':'suggested','position':asdict(position),'gap_m':gap,
            'walking_endpoint':asdict(endpoint),'stopping_validity':'unverified','access_validity':'unverified'}

def _walk_leg(walk):
    return {'kind':'walk','distance_m':walk.distance_m,'geometry':_line(walk.points),
            'provenance':{'provider':walk.provider}}

def _bus_leg(pattern_id, distance, points, source_hash, geometry_hash):
    return {'kind':'bus','distance_m':distance,'geometry':_line(points),
            'provenance':{'pattern_id':pattern_id,'source_sha256':source_hash,'geometry_sha256':geometry_hash}}

def _alternative(a):
    return {'id':a.id,'pattern_id':a.pattern_id,'route_code':a.route_code,'direction':a.direction,'operator':a.operator,
            'boarding':_suggested(a.boarding,a.boarding_gap_m,a.walk_in.points[-1]),
            'alighting':_suggested(a.alighting,a.alighting_gap_m,a.walk_out.points[0]),
            'legs':[_walk_leg(a.walk_in),_bus_leg(a.pattern_id,a.bus_distance_m,a.bus_points,
                                                a.source_sha256,a.geometry_sha256),_walk_leg(a.walk_out)],
            'operational_validity':'unverified'}

def _transfer(a):
    def section(bus, arriving, leaving):
        pattern = bus.pattern
        return {
            'pattern_id': pattern.id, 'route_code': pattern.route_code,
            'direction': pattern.direction, 'operator': pattern.operator,
            'boarding': _suggested(bus.boarding, bus.boarding_gap_m, arriving.points[-1]),
            'alighting': _suggested(bus.alighting, bus.alighting_gap_m, leaving.points[0]),
            'operational_validity': 'unverified',
        }

    def bus_leg(bus):
        pattern = bus.pattern
        return _bus_leg(pattern.id, bus.distance_m, bus.points, pattern.source_sha256, pattern.geometry_sha256)

    return {
        'kind': 'transfer', 'id': a.id,
        'first': section(a.first, a.walk_in, a.walk_transfer),
        'second': section(a.second, a.walk_transfer, a.walk_out),
        'legs': [_walk_leg(a.walk_in), bus_leg(a.first), _walk_leg(a.walk_transfer),
                 bus_leg(a.second), _walk_leg(a.walk_out)],
    }

def _rank(a):
    if isinstance(a, JourneyAlternative):
        return 0, a.walk_in.distance_m + a.walk_out.distance_m, a.bus_distance_m, a.id
    return 1, a.walking_distance_m, a.bus_distance_m, a.id

def _combined_alternatives(direct, transfer):
    return [
        {'kind': 'direct', 'journey': _alternative(a)} if isinstance(a, JourneyAlternative) else _transfer(a)
        for a in sorted((*direct, *transfer), key=_rank)
    ]

async def _wait_for_disconnect(request):
    while (await request.receive())['type'] != 'http.disconnect':
        pass

def create_app(settings: Settings | None = None, *, catalog_loader=load_catalog, walking=None, places=None) -> FastAPI:
    settings = settings if settings is not None else Settings.from_env()

    @asynccontextmanager
    async def lifespan(app):
        app.state.catalog = catalog_loader(settings.catalog_directory)
        app.state.transfer_index = build_transfer_index(app.state.catalog)
        # Share one bounded client; no redirects or automatic retries.
        limits = httpx.Limits(max_connections=4, max_keepalive_connections=4)
        async with httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(retries=0, limits=limits),
            follow_redirects=False, timeout=8.0,
        ) as transport:
            local_walking = None
            if walking is None and settings.valhalla_config is not None:
                local_walking = ValhallaWalkingProvider(settings.valhalla_config)
            app.state.walking = walking if walking is not None else local_walking
            if app.state.walking is None and settings.ors_api_key:
                app.state.walking = OrsWalkingProvider(transport, settings.ors_api_key, max_snap_m=PLACE_SNAP_LIMIT_M)
            app.state.places = places if places is not None else (OrsPlacesProvider(transport,settings.ors_api_key) if settings.ors_api_key else None)
            loggers, private_filter = _private_logging()
            try:
                yield
            finally:
                if local_walking is not None:
                    local_walking.close()
                for transport_logger in loggers:
                    transport_logger.removeFilter(private_filter)

    app = FastAPI(title='Duitama direct planner',version='1',lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.api_allowed_origins),
        allow_origin_regex=settings.api_allowed_origin_regex,
        allow_methods=['GET', 'POST'],
        allow_headers=['Content-Type'],
    )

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

    @app.post('/api/v1/journeys/options', response_model=OptionsResponse,
              responses={**errors, 429: {'model': ErrorResponse}})
    async def options(body: DirectRequest, request: Request):
        provider = app.state.walking
        if provider is None:
            return _error('provider_unavailable')
        budget = PlanningBudget(provider, OPTIONS_DEADLINE_S)
        catalog = app.state.catalog
        query = DirectQuery(Point(**body.origin.model_dump()), Point(**body.destination.model_dump()), body.max_walk_m)
        version = catalog_version()
        if outcome := query_outcome(query, catalog):
            return OptionsResponse(catalog=version, outcome=outcome, alternatives=[],
                                   search_limited=False, provider_incomplete=False)

        plans = asyncio.gather(
            DirectPlanner(catalog, provider).plan(query, budget=budget.for_search(), diversify_routes=True),
            TransferPlanner(app.state.transfer_index, provider).plan(query, budget=budget.for_search()),
            return_exceptions=True,
        )
        disconnect = asyncio.create_task(_wait_for_disconnect(request))
        try:
            done, _ = await asyncio.wait((plans, disconnect), return_when=asyncio.FIRST_COMPLETED)
            if plans not in done:
                return Response(status_code=499)
            direct_result, transfer_result = plans.result()
        finally:
            for task in (plans, disconnect):
                if not task.done():
                    task.cancel()
            await asyncio.gather(plans, disconnect, return_exceptions=True)

        results = (direct_result, transfer_result)
        failures = [result for result in results if isinstance(result, BaseException)]
        completed = [result for result in results if not isinstance(result, BaseException)]
        expired = budget.remaining <= 0 or any(
            isinstance(error, ProviderError) and error.kind == 'timeout' for error in failures
        )
        alternatives = _combined_alternatives(
            () if isinstance(direct_result, BaseException) else direct_result.alternatives,
            () if isinstance(transfer_result, BaseException) else transfer_result.alternatives,
        )
        if not alternatives:
            if budget.rate_limited:
                return _error('provider_rate_limited')
            if expired:
                return _error('planning_timeout')
            if failures:
                return _error('provider_unavailable')
        provider_incomplete = budget.rate_limited or expired or bool(failures) or any(
            result.provider_incomplete for result in completed
        )
        return OptionsResponse(
            catalog=version, outcome='ready' if alternatives else 'no_journey', alternatives=alternatives,
            search_limited=expired or any(result.search_limited for result in completed),
            provider_incomplete=provider_incomplete,
        )
    return app
