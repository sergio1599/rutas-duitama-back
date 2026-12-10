"""AWS Lambda entry point for the existing FastAPI application."""

from fastapi import FastAPI
from mangum import Mangum

from rutas_duitama.api.app import create_app
from rutas_duitama.catalog import load_catalog
from rutas_duitama.providers.valhalla import ValhallaWalkingProvider
from rutas_duitama.settings import Settings


def build_handler(app: FastAPI) -> Mangum:
    """Adapt an ASGI app to Lambda Function URL and API Gateway events."""
    return Mangum(app, lifespan="auto")


def _create_lambda_app() -> FastAPI:
    """Load immutable local data/providers once per Lambda execution environment."""
    settings = Settings.from_env()
    catalog = load_catalog(settings.catalog_directory)
    walking = (
        ValhallaWalkingProvider(settings.valhalla_config)
        if settings.valhalla_config is not None
        else None
    )
    return create_app(settings, catalog_loader=lambda _directory: catalog, walking=walking)


app = _create_lambda_app()
handler = build_handler(app)
