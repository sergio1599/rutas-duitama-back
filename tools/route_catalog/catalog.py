"""Inventory all valid direction filenames and publish an offline catalog."""
import hashlib
from datetime import datetime
import os
from pathlib import Path
import re
from uuid import uuid4

from tools.a3_audit.normalize import normalize
from tools.a3_audit.report import build_report, candidate_geojson, json_text
from tools.a3_audit.source import read_source, SourceError
from tools.a3_audit.topology import analyze_topology
from tools.a3_audit.__main__ import order_sha256
from .evidence import load_evidence

SOURCE = {"repository": "https://github.com/jhergon/jhergon.github.io",
          "commit": "3c09710127d387425898de578a0a91134b2f221e"}
ID = re.compile(r"([A-Z]+)([1-9][0-9]*)-([12])")


def natural_key(name):
    match = ID.fullmatch(name)
    return match[1], int(match[2]), int(match[3])


def inventory(source):
    source = Path(source)
    if not source.is_dir():
        raise ValueError(f"source is not a directory: {source}")
    return sorted((p for p in source.glob("*.geojson") if ID.fullmatch(p.stem)),
                  key=lambda p: natural_key(p.stem))


def metadata(dataset, route_code):
    records = [r for r in dataset.relations if r["reltags"].get("type") == "route"
               and r["reltags"].get("route") == "bus"]
    fields = {"from": None, "to": None, "operator": None}
    reasons = []
    if any(r["reltags"].get("ref") not in (None, "", route_code) for r in records):
        return fields, ["route_ref_mismatch"]
    if len({str(r["rel"]) for r in records}) > 1:
        return fields, ["metadata_ambiguous"]
    for field in fields:
        values = [r["reltags"].get(field) for r in records]
        if any(v is not None and (not isinstance(v, str) or not v.strip()) for v in values):
            reasons.append("metadata_ambiguous")
        known = {v for v in values if isinstance(v, str) and v.strip()}
        if len(known) == 1:
            fields[field] = next(iter(known))
        elif len(known) > 1:
            reasons.append("metadata_ambiguous")
    if reasons:
        return {field: None for field in fields}, ["metadata_ambiguous"]
    return fields, []


def source_declarations(dataset):
    """Keep unknown declarations null and quarantine invalid declared strings."""
    timestamp, license = dataset.timestamp, dataset.license
    reasons = []
    if timestamp is not None:
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{3})?Z", timestamp):
                raise ValueError("expected UTC ISO timestamp")
            datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError:
            timestamp = None
            reasons.append("source_timestamp_invalid")
    if license is not None and not license.strip():
        license = None
        reasons.append("source_license_invalid")
    return {"timestamp": timestamp, "license": license}, reasons


def check_output(source, output, inputs, names):
    """Resolve every destination, including obsolete candidates, before writes."""
    source, output = Path(source).resolve(), Path(output)
    if output.is_symlink():
        raise ValueError("output directory must not be a symlink")
    output = output.resolve()
    if output == source or source in output.parents or output in source.parents:
        raise ValueError("output directory overlaps source")
    if output.exists() and not output.is_dir():
        raise ValueError("output is not a directory")
    protected = {Path(path).resolve() for path in inputs}
    for name in names:
        destination = output / name
        resolved = destination.resolve()
        if destination.is_symlink() or resolved in protected or source == resolved or source in resolved.parents:
            raise ValueError(f"output destination collides with source/evidence or symlink: {name}")
        if destination.exists():
            if not destination.is_file():
                raise ValueError(f"output destination is not a file: {name}")
            if any(path.exists() and os.path.samefile(destination, path) for path in protected):
                raise ValueError(f"output destination aliases source/evidence: {name}")
    return output


def publish(output, payloads, obsolete=()):
    """Stage public artifacts; replace the catalog last so hashes are ready.

    This is atomic per file, not a filesystem transaction. Ordinary workspace
    directories hold public, nonsecret data; no temp-directory ACL changes.
    """
    output.mkdir(parents=True, exist_ok=True)
    staging = output / f".route-catalog-{uuid4().hex}"
    staging.mkdir()
    try:
        for name, value in payloads.items():
            if isinstance(value, bytes):
                (staging / name).write_bytes(value)
            else:
                (staging / name).write_text(value, encoding="utf-8", newline="\n")
        for name in payloads:
            if name != "catalog.json":
                os.replace(staging / name, output / name)
        for name in obsolete:
            (output / name).unlink(missing_ok=True)
        if "catalog.json" in payloads:
            os.replace(staging / "catalog.json", output / "catalog.json")
    finally:
        # Only owned files in this exact UUID directory; no recursive deletion.
        for name in payloads:
            (staging / name).unlink(missing_ok=True)
        staging.rmdir()


def audit(source, output, evidence=None, source_commit=None):
    if source_commit is not None and not re.fullmatch(r"[0-9a-f]{40}", source_commit):
        raise ValueError("source_commit must be a lowercase 40-character Git commit")
    provenance = {"repository": SOURCE["repository"] if source_commit else None, "commit": source_commit}
    source, output = Path(source).resolve(), Path(output)
    paths = inventory(source)
    if not paths:
        raise ValueError("source has no valid direction filenames")
    evidence_path = Path(evidence).resolve() if evidence is not None else None
    evidence_map, raw, errors = load_evidence(evidence_path) if evidence_path else ({}, {}, {})
    old_candidates = {p.name for p in output.glob("*-candidate.geojson")
                      if ID.fullmatch(p.name.removesuffix("-candidate.geojson"))}
    candidates = {f"{p.stem}-candidate.geojson" for p in paths}
    output = check_output(source, output, paths + ([evidence_path] if evidence_path else []),
                          old_candidates | candidates | {"catalog.json", "report.json", "report.md"})
    entries, reports, payloads = [], {}, {}
    for path in paths:
        name, direction = path.stem.rsplit("-", 1)
        entry = {"id": path.stem, "route_code": name, "direction": int(direction),
                 "from": None, "to": None, "operator": None, "status": "needs_review", "reasons": [],
                 "source": {"name": path.name, "sha256": None,
                            "timestamp": None, "license": None},
                 "operational_validity": "unverified", "geometry": None}
        try:
            entry["source"]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            dataset = read_source(path)
        except (OSError, SourceError, RecursionError) as error:
            unreadable = isinstance(error, OSError) or isinstance(error.__cause__, OSError)
            entry["reasons"] = ["source_unreadable" if unreadable else "source_invalid"]
            if unreadable:
                entry["source"]["sha256"] = None
            reports[path.stem] = {"error": str(error), "source": entry["source"], "status": "needs_review"}
        else:
            declarations, declaration_reasons = source_declarations(dataset)
            entry["source"].update(sha256=dataset.sha256, **declarations)
            fields, reasons = metadata(dataset, name)
            reasons = declaration_reasons + reasons
            entry.update(fields)
            normalized = normalize(dataset, evidence_map.get(path.stem))
            if path.stem in errors or "document" in errors:
                reasons.append("evidence_invalid")
            entry["reasons"] = list(dict.fromkeys(reasons + list(normalized.incidents)))
            route = build_report(dataset, analyze_topology(dataset), normalized)
            original = raw.get("routes", {}).get(path.stem) if path.stem in evidence_map else None
            if original:
                route["evidence"] = {"source_ref": original["source_ref"], "source_sha256": original["source_sha256"],
                                     "order_sha256": order_sha256(original["occurrences"]),
                                     "provenance": original.get("provenance", {})}
                if "metadata" in raw:
                    route["evidence"]["metadata"] = raw["metadata"]
            if not entry["reasons"] and normalized.status == "candidate":
                entry["status"] = "candidate"
                document = candidate_geojson(route)
                document["provenance"].update(route_id=path.stem, route_code=name, direction=int(direction))
                document["features"][0]["properties"].update(document["provenance"])
                filename = f"{path.stem}-candidate.geojson"
                text = json_text(document)
                payloads[filename] = text
                entry["geometry"] = {"file": filename, "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}
            else:
                route["normalization"].update(status="needs_review", coordinates=None)
                route["normalization"]["incidents"] = entry["reasons"]
            reports[path.stem] = route
        entries.append(entry)
    catalog = {"schema_version": 1, "source": provenance, "routes": entries}
    summary = {"directions": len(entries), "candidate": sum(r["status"] == "candidate" for r in entries),
               "needs_review": sum(r["status"] == "needs_review" for r in entries)}
    report = {"schema_version": 1, "source": provenance, "summary": summary,
              "operational_validity": "unverified", "evidence_errors": errors, "routes": reports}
    lines = ["# Catálogo histórico", "", f"Fuente: {source_commit or 'sin commit declarado'}", "",
             f"Sentidos: {summary['directions']}; candidatos: {summary['candidate']}; pendientes: {summary['needs_review']}",
             "", "Operación actual sin verificar. No se infieren paraderos ni se completan huecos.", "",
             "| Sentido | Estado | Motivos |", "| --- | --- | --- |"]
    lines.extend(f"| {r['id']} | {r['status']} | {', '.join(r['reasons']) or '—'} |" for r in entries)
    payloads.update({"report.json": json_text(report), "report.md": "\n".join(lines) + "\n",
                     "catalog.json": json_text(catalog)})
    publish(output, payloads, old_candidates - set(payloads))
    return catalog
