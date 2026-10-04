"""Read historical GeoJSON atomically without inferring stops or route order."""

import hashlib
import json
import math
from pathlib import Path
from typing import Any

from .models import Coordinate, PointFeature, Segment, SourceDataset, SourceId


class SourceError(ValueError):
    """Invalid/unreadable input, including its path and feature context."""

    def __init__(self, path: Path, context: str, message: str):
        self.path = path
        self.context = context
        super().__init__(f"{path}: {context}: {message}")


class _InvalidConstant:
    """Retain invalid JSON tokens until their feature context is available."""

    def __init__(self, token: str):
        self.token = token


def _reject_constants(value: Any, path: Path, context: str) -> None:
    if isinstance(value, _InvalidConstant):
        raise SourceError(path, context, f"invalid JSON numeric constant: {value.token}")
    if isinstance(value, float) and not math.isfinite(value):
        raise SourceError(path, context, "JSON numbers must be finite")
    if isinstance(value, dict):
        if value.get("type") == "Feature":
            tags = value.get("properties")
            source_id = value.get("id", tags.get("@id") if isinstance(tags, dict) else None)
            if isinstance(source_id, (str, int)) and not isinstance(source_id, bool):
                context += f" ({source_id})"
        for key, member in value.items():
            _reject_constants(member, path, f"{context}.{key}")
    elif isinstance(value, list):
        for index, member in enumerate(value):
            _reject_constants(member, path, f"{context}[{index}]")


def _source_id(value: Any, path: Path, context: str) -> SourceId:
    if isinstance(value, bool) or not isinstance(value, (str, int)) or value == "":
        raise SourceError(path, context, "source id must be a nonempty string or integer")
    return value


def _coordinate(value: Any, path: Path, context: str) -> Coordinate:
    if not isinstance(value, list) or len(value) != 2:
        raise SourceError(path, context, "coordinate must contain exactly (lon, lat)")
    for component, bound, name in zip(value, (180, 90), ("longitude", "latitude")):
        if isinstance(component, bool) or not isinstance(component, (int, float)):
            raise SourceError(path, context, f"{name} must be numeric, excluding booleans")
        if isinstance(component, float) and not math.isfinite(component):
            raise SourceError(path, context, f"{name} must be finite")
        if not -bound <= component <= bound:
            raise SourceError(path, context, f"{name} outside [-{bound}, {bound}]")
    return (float(value[0]), float(value[1]))


def _relations(tags: dict[str, Any], path: Path, context: str) -> list[dict[str, Any]]:
    relations = tags.get("@relations", [])
    if not isinstance(relations, list):
        raise SourceError(path, context, "@relations must be an array")
    for index, relation in enumerate(relations):
        member_context = f"{context} @relations[{index}]"
        if not isinstance(relation, dict):
            raise SourceError(path, member_context, "relation must be an object")
        _source_id(relation.get("rel"), path, member_context)
        if not isinstance(relation.get("role"), str):
            raise SourceError(path, member_context, "relation role must be a string")
        if not isinstance(relation.get("reltags"), dict):
            raise SourceError(path, member_context, "relation reltags must be an object")
    return relations


def read_source(path: Path) -> SourceDataset:
    """Validate every feature before returning an inventory of the exact bytes.

    Only the LineString and Point geometries used by A3 are supported. Other
    geometries fail explicitly rather than disappearing from an audit. Missing
    optional timestamp/license declarations stay unknown. This function never
    writes the source and never interprets point tags as official bus stops.
    """
    path = Path(path)
    try:
        raw = path.read_bytes()
        document = json.loads(raw.decode("utf-8-sig"), parse_constant=_InvalidConstant)
    except (OSError, UnicodeError, ValueError) as error:
        raise SourceError(path, "collection", f"cannot read GeoJSON: {error}") from error

    _reject_constants(document, path, "collection")
    if not isinstance(document, dict) or document.get("type") != "FeatureCollection":
        raise SourceError(path, "collection", "expected a FeatureCollection object")
    features = document.get("features")
    if not isinstance(features, list):
        raise SourceError(path, "collection", "features must be an array")
    for field in ("timestamp", "copyright"):
        if field in document and not isinstance(document[field], str):
            raise SourceError(path, "collection", f"{field} must be a string when present")

    segments: list[Segment] = []
    points: list[PointFeature] = []
    relations: list[dict[str, Any]] = []
    for index, feature in enumerate(features):
        context = f"features[{index}]"
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            raise SourceError(path, context, "expected a Feature object")
        if "id" in feature:
            source_id = _source_id(feature["id"], path, context)
            context += f" ({source_id})"
        tags = feature.get("properties")
        if not isinstance(tags, dict):
            raise SourceError(path, context, "properties must be an object")
        if "id" not in feature:
            source_id = _source_id(tags.get("@id", context), path, context)
            context += f" ({source_id})"
        feature_relations = _relations(tags, path, context)
        geometry = feature.get("geometry")
        if not isinstance(geometry, dict):
            raise SourceError(path, context, "geometry must be an object")
        coordinates = geometry.get("coordinates")
        kind = geometry.get("type")
        if kind == "LineString":
            if not isinstance(coordinates, list) or len(coordinates) < 2:
                raise SourceError(path, context, "LineString requires at least two coordinates")
            line = tuple(
                _coordinate(coordinate, path, f"{context} coordinates[{position}]")
                for position, coordinate in enumerate(coordinates)
            )
            segments.append(Segment(source_id, line, tags))
        elif kind == "Point":
            points.append(PointFeature(source_id, _coordinate(coordinates, path, context), tags))
        else:
            raise SourceError(path, context, f"unsupported geometry type: {kind!r}")
        for relation in feature_relations:
            if relation not in relations:
                relations.append(relation)

    return SourceDataset(
        path=path,
        sha256=hashlib.sha256(raw).hexdigest(),
        timestamp=document.get("timestamp"),
        license=document.get("copyright"),
        segments=tuple(segments),
        points=tuple(points),
        relations=tuple(relations),
    )
