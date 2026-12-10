import json

from rutas_duitama.api.app import create_app
from rutas_duitama.domain import CatalogSnapshot, Pattern, Point
from rutas_duitama.lambda_handler import build_handler
from rutas_duitama.settings import Settings


def _catalog(_):
    points = (Point(0, 0), Point(0, 0.01))
    pattern = Pattern("fixture", "T", 1, None, points, (0.0, 1111.95), "a" * 64, "b" * 64)
    return CatalogSnapshot((pattern,), "c" * 64, "d" * 40, (-0.01, -0.01, 0.02, 0.01))


def test_function_url_event_reaches_health_endpoint_with_catalog_metadata():
    app = create_app(Settings(), catalog_loader=_catalog)
    handler = build_handler(app)
    event = {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": "/api/v1/health",
        "rawQueryString": "",
        "headers": {"host": "example.lambda-url.us-east-2.on.aws"},
        "requestContext": {
            "http": {
                "method": "GET",
                "path": "/api/v1/health",
                "sourceIp": "192.0.2.1",
                "userAgent": "test-client",
            }
        },
        "isBase64Encoded": False,
    }

    response = handler(event, object())

    assert response["statusCode"] == 200
    body = json.loads(response["body"])
    assert body["catalog"] == {"sha256": "c" * 64, "source_commit": "d" * 40}
    assert body["providers"] == {"places": False, "walking": False}
