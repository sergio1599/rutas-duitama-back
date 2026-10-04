"""Serializable historical audit output, without operational endorsement."""

import json
from dataclasses import asdict

from .models import NormalizationResult, SourceDataset, TopologyReport


def build_report(dataset: SourceDataset, topology: TopologyReport,
                 normalization: NormalizationResult) -> dict:
    """Retain provenance, all topology observations and normalization incidents."""
    document = {
        "source": {
            "name": dataset.path.name, "sha256": dataset.sha256,
            "timestamp": dataset.timestamp, "license": dataset.license,
            "relations": list(dataset.relations),
        },
        "inventory": {
            "segments": len(dataset.segments), "point_count": len(dataset.points),
            "points": [asdict(point) for point in dataset.points],
            "official_stops_inferred": 0,
        },
        "topology": asdict(topology),
        "normalization": asdict(normalization),
        "operational_validity": "unverified",
        "limitations": [
            "Geometría histórica: no confirma operación actual, acceso, horarios, tarifas o tiempos.",
            "Los puntos conservan etiquetas originales; no se convierten en paraderos oficiales.",
            "Topología provisional por coordenadas, sin identificadores de nodos OSM.",
            "No se completan huecos ni se infiere orden por el orden de las features.",
        ],
    }
    # Use the same JSON-native containers for callers and exported files.
    return json.loads(json.dumps(document, allow_nan=False))


def json_text(document: dict) -> str:
    """One stable UTF-8 JSON representation; reject nonfinite generated values."""
    return json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def candidate_geojson(route: dict) -> dict:
    """Empty collection for review; candidate features carry attribution."""
    source = route["source"]
    evidence = route.get("evidence")
    provenance = {
        "source_name": source["name"], "source_sha256": source["sha256"],
        "source_timestamp": source["timestamp"], "license": source["license"],
        "evidence": evidence, "operational_validity": "unverified",
        "status": route["normalization"]["status"], "historical_candidate": True,
    }
    features = []
    if route["normalization"]["status"] == "candidate":
        features.append({
            "type": "Feature", "properties": provenance,
            "geometry": {"type": "LineString", "coordinates": route["normalization"]["coordinates"]},
        })
    return {"type": "FeatureCollection", "provenance": provenance, "features": features}


def markdown_text(document: dict) -> str:
    """Summarize both directions; JSON preserves detailed observations/tags."""
    lines = ["# Auditoría histórica A3", "", f"Generado: {document['generated_at']}", "",
             "La operación actual está sin verificar. Un `candidate` es únicamente geometría histórica.", ""]
    for name, route in document["routes"].items():
        source = route["source"]
        topology = route["topology"]
        normalization = route["normalization"]
        lines.extend([
            f"## {name}", "", f"- Archivo: `{source['name']}`",
            f"- SHA256: `{source['sha256']}`", f"- Extracción: {source['timestamp'] or 'desconocida'}",
            f"- Declaración de licencia: {source['license'] or 'desconocida'}",
            f"- Inventario: {route['inventory']['segments']} segmentos, {route['inventory']['point_count']} puntos; 0 paraderos inferidos.",
            f"- Componentes: {len(topology['components'])}; extremos: {len(topology['endpoints'])}; ramificaciones: {len(topology['branch_vertices'])}.",
            f"- IDs duplicados: {len(topology['duplicate_ids'])}; geometrías duplicadas: {len(topology['duplicate_geometries'])}.",
            f"- Observaciones: {', '.join(topology['observations']) or 'ninguna'}.",
            f"- Normalización: `{normalization['status']}`; {len(normalization['occurrences'])} ocurrencias.",
            f"- Incidencias: {', '.join(normalization['incidents']) or 'ninguna'}.",
        ])
        if route.get("evidence"):
            lines.append(f"- Evidencia de orden: {route['evidence']['source_ref']}")
        lines.extend(["", *route["limitations"], "",
                      "Para aprobar su uso en planificación falta verificar operación, sentido, acceso y restricciones de detención con evidencia actual.", ""])
    return "\n".join(lines)
