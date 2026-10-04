"""Offline A3-specific CLI. Validate both inputs before publishing any output."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
from datetime import datetime, timezone

from .models import OrderEvidence, OrderedOccurrence
from .normalize import normalize
from .report import build_report, candidate_geojson, json_text, markdown_text
from .source import read_source
from .topology import analyze_topology

ROUTES = ("A3-1", "A3-2")
OUTPUT_NAMES = ("report.json", "report.md", "A3-1-candidate.geojson", "A3-2-candidate.geojson")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _finite_json(value, context):
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{context}: JSON numbers must be finite")
    if isinstance(value, dict):
        for key, member in value.items():
            _finite_json(member, f"{context}.{key}")
    elif isinstance(value, list):
        for index, member in enumerate(value):
            _finite_json(member, f"{context}[{index}]")


def order_sha256(occurrences: list[dict]) -> str:
    """Digest occurrence IDs AND orientation, with canonical JSON encoding."""
    raw = json.dumps(occurrences, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def read_evidence(path: Path) -> tuple[dict[str, OrderEvidence], dict]:
    """Strict JSON transport for the Task3 contracts, with contextual failures.

    Metadata/provenance retain JSON values verbatim. Semantic failures (e.g.
    mismatching source hash or gaps) become normalization incidents, not parser
    errors. Both route entries are required for an explicit A3 evidence file.
    """
    try:
        document = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_object)
        _finite_json(document, "evidence")
        if not isinstance(document, dict) or set(document) - {"schema_version", "routes", "metadata"}:
            raise ValueError("evidence: expected schema_version/routes object with optional metadata")
        if type(document.get("schema_version")) is not int or document["schema_version"] != 1:
            raise ValueError("evidence.schema_version: expected integer 1")
        if "metadata" in document and not isinstance(document["metadata"], dict):
            raise ValueError("evidence.metadata: expected object")
        routes = document.get("routes")
        if not isinstance(routes, dict) or set(routes) != set(ROUTES):
            raise ValueError("evidence.routes: expected exactly A3-1 and A3-2")
        evidence = {}
        for name, route in routes.items():
            context = f"routes.{name}"
            required = {"source_ref", "source_sha256", "occurrences"}
            if not isinstance(route, dict) or not required <= set(route) or set(route) - required - {"provenance", "order_sha256"}:
                raise ValueError(f"{context}: expected source_ref/source_sha256/occurrences and optional provenance/order_sha256")
            if not isinstance(route["source_ref"], str) or not route["source_ref"].strip():
                raise ValueError(f"{context}.source_ref: expected nonempty string")
            sha = route["source_sha256"]
            if not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{64}", sha):
                raise ValueError(f"{context}.source_sha256: expected lowercase SHA256 hex string")
            if "provenance" in route and not isinstance(route["provenance"], dict):
                raise ValueError(f"{context}.provenance: expected object")
            occurrences = route["occurrences"]
            if not isinstance(occurrences, list):
                raise ValueError(f"{context}.occurrences: expected array")
            parsed = []
            for index, occurrence in enumerate(occurrences):
                where = f"{context}.occurrences[{index}]"
                if not isinstance(occurrence, dict) or set(occurrence) != {"source_id", "reverse"}:
                    raise ValueError(f"{where}: expected source_id/reverse object")
                source_id = occurrence["source_id"]
                if type(source_id) not in (str, int) or source_id == "":
                    raise ValueError(f"{where}.source_id: expected nonempty string or integer")
                if type(occurrence["reverse"]) is not bool:
                    raise ValueError(f"{where}.reverse: expected JSON boolean")
                parsed.append(OrderedOccurrence(source_id, occurrence["reverse"]))
            digest = order_sha256(occurrences)
            if "order_sha256" in route and route["order_sha256"] != digest:
                raise ValueError(f"{context}.order_sha256: occurrence digest mismatch")
            evidence[name] = OrderEvidence(route["source_ref"], sha, tuple(parsed))
        return evidence, document
    except (OSError, UnicodeError, ValueError, RecursionError) as error:
        raise ValueError(f"{path}: {error}") from error


def _check_output(source: Path, output: Path, evidence: Path | None) -> None:
    if output == source or source in output.parents:
        raise ValueError("output directory must be outside the source directory")
    if output.exists() and not output.is_dir():
        raise ValueError(f"output is not a directory: {output}")
    source_files = {(source / f"{name}.geojson").resolve() for name in ROUTES}
    for name in OUTPUT_NAMES:
        destination = output / name
        resolved = destination.resolve()
        if resolved == source or source in resolved.parents or resolved in source_files or destination.is_symlink():
            raise ValueError(f"output destination collides with source or is a symlink: {name}")
        if evidence is not None and resolved == evidence:
            raise ValueError(f"output destination collides with evidence: {name}")
        if destination.exists() and not destination.is_file():
            raise ValueError(f"output destination is not a file: {name}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Audita ambos sentidos históricos A3, sin red.")
    parser.add_argument("--source", type=Path, required=True, help="Directorio con A3-1.geojson y A3-2.geojson")
    parser.add_argument("--output", type=Path, required=True, help="Directorio de informes fuera de source")
    parser.add_argument("--evidence", type=Path, help="JSON de orden explícito; sin él se requiere revisión")
    args = parser.parse_args(argv)
    try:
        source, output = args.source.resolve(), args.output.resolve()
        evidence_path = args.evidence.resolve() if args.evidence is not None else None
        _check_output(source, output, evidence_path)
        datasets = {name: read_source(source / f"{name}.geojson") for name in ROUTES}
        evidence, raw_evidence = read_evidence(evidence_path) if evidence_path else ({}, None)
        routes = {}
        for name, dataset in datasets.items():
            routes[name] = build_report(dataset, analyze_topology(dataset), normalize(dataset, evidence.get(name)))
            if raw_evidence:
                original = raw_evidence["routes"][name]
                routes[name]["evidence"] = {
                    "source_ref": original["source_ref"], "source_sha256": original["source_sha256"],
                    "order_sha256": order_sha256(original["occurrences"]),
                    "provenance": original.get("provenance", {}),
                }
                if "metadata" in raw_evidence:
                    routes[name]["evidence"]["metadata"] = raw_evidence["metadata"]
        report = {
            "schema_version": 1,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "operational_validity": "unverified", "routes": routes,
        }
        # Build every payload before creating directories or replacing files.
        payloads = {"report.json": json_text(report), "report.md": markdown_text(report)}
        payloads.update({f"{name}-candidate.geojson": json_text(candidate_geojson(route)) for name, route in routes.items()})
        output.mkdir(parents=True, exist_ok=True)
        # Each file is atomically replaced after all input validation. An OS
        # failure during the replacements is reported; this is not a filesystem
        # transaction across four separate files.
        with tempfile.TemporaryDirectory(prefix=".a3-audit-", dir=output) as staging:
            for name, text in payloads.items():
                (Path(staging) / name).write_text(text, encoding="utf-8", newline="\n")
            for name in payloads:
                os.replace(Path(staging) / name, output / name)
        for name, route in routes.items():
            print(f"{name}: {route['normalization']['status']}; operación sin verificar")
        return 0
    except (OSError, ValueError, RecursionError) as error:
        print(f"a3_audit: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
