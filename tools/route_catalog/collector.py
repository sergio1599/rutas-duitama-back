"""Explicit, bounded urllib retrieval; offline audit never calls this module."""
from datetime import datetime, timezone
import hashlib
import http.client
import json
from pathlib import Path
import re
import urllib.error
import urllib.request

from tools.a3_audit.__main__ import _finite_json, _unique_object, order_sha256
from tools.a3_audit.models import OrderEvidence, OrderedOccurrence
from tools.a3_audit.normalize import normalize
from tools.a3_audit.report import json_text
from tools.a3_audit.source import read_source, SourceError
from .catalog import inventory, metadata, check_output, publish

API = "https://api.openstreetmap.org/api/0.6"
TIMEOUT = 10
ATTEMPTS = 3
MAX_RESPONSE_BYTES = 10 * 1024 * 1024


class CollectionError(ValueError):
    def __init__(self, reason, detail):
        self.reason = reason
        super().__init__(detail)


def timestamp(value):
    if not isinstance(value, str):
        raise CollectionError("response_invalid", "timestamp must be an ISO string")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise CollectionError("response_invalid", f"invalid timestamp: {value}") from error
    if result.tzinfo is None:
        raise CollectionError("response_invalid", "timestamp must include timezone")
    return result


def fetch(url, requests):
    record = {"url": url, "attempts": 0}
    requests.append(record)
    for attempt in range(1, ATTEMPTS + 1):
        record["attempts"] = attempt
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "rutas-duitama-historical-catalog/1.0",
                                                          "Accept": "application/json"})
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise CollectionError("response_invalid", "response exceeds 10 MiB")
            record["sha256"] = hashlib.sha256(raw).hexdigest()
            return raw
        except (urllib.error.URLError, OSError, TimeoutError, http.client.HTTPException) as error:
            record["error"] = str(error)
    raise CollectionError("retrieval_failed", record["error"])


def elements(raw, relation_id):
    try:
        document = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_object)
        _finite_json(document, "response")
        result = document.get("elements") if isinstance(document, dict) else None
        if not isinstance(result, list):
            raise ValueError("expected elements array")
        versions = set()
        for relation in result:
            if not isinstance(relation, dict) or relation.get("type") != "relation" or type(relation.get("id")) is not int or relation["id"] != relation_id:
                raise ValueError("unexpected relation identity")
            version = relation.get("version")
            if type(version) is not int or version < 1 or version in versions:
                raise ValueError("invalid or duplicate relation version")
            versions.add(version)
            timestamp(relation.get("timestamp"))
        return result
    except (ValueError, UnicodeError, RecursionError) as error:
        raise CollectionError("response_invalid", str(error)) from error


def orient(dataset, members):
    """Retain exact member occurrences; DP stops retaining paths after ambiguity.

    At most two distinct partial paths per endpoint are needed: their future
    possibilities depend only on that endpoint. This avoids exponential search.
    No snapping, source-feature sorting, node interpolation, or inferred stops.
    """
    segments = {s.source_id: s for s in dataset.segments}
    if len(segments) != len(dataset.segments):
        raise CollectionError("duplicate_source_id", "source segment IDs are not unique")
    if not isinstance(members, list):
        raise CollectionError("response_invalid", "members must be an array")
    ordered = []
    for member in members:
        if not isinstance(member, dict) or type(member.get("ref")) is not int or member["ref"] < 1 or not isinstance(member.get("role"), str):
            raise CollectionError("response_invalid", "invalid relation member")
        kind = member.get("type")
        if kind == "node":
            continue
        if kind != "way":
            raise CollectionError("unsupported_member_type", "nested/unknown members cannot prove source traversal")
        if member["role"] not in ("", "forward", "backward"):
            raise CollectionError("unsupported_member_role", f"unsupported way role: {member['role']}")
        ordered.append((f"way/{member['ref']}", member["role"]))
    if not ordered or {sid for sid, role in ordered} != set(segments):
        raise CollectionError("relation_coverage_mismatch", "relation way IDs must cover exactly original source IDs")
    paths = {None: [[]]}
    for sid, role in ordered:
        segment = segments[sid]
        oneway = segment.tags.get("oneway")
        oneway = oneway.strip().lower() if isinstance(oneway, str) else oneway
        allowed = [False, True] if role == "" else [role == "backward"]
        next_paths = {}
        for reverse in allowed:
            if (reverse and (oneway is True or oneway in ("yes", "1", "true"))) or (not reverse and oneway == "-1"):
                continue
            coordinates = segment.coordinates[::-1] if reverse else segment.coordinates
            for end, variants in paths.items():
                if end is not None and end != coordinates[0]:
                    continue
                retained = next_paths.setdefault(coordinates[-1], [])
                for variant in variants:
                    if len(retained) < 2:
                        retained.append(variant + [{"source_id": sid, "reverse": reverse}])
        paths = next_paths
        if not paths:
            raise CollectionError("orientation_discontinuous", "roles/oneway/endpoints have no continuous solution")
    solutions = [path for variants in paths.values() for path in variants]
    if len(solutions) != 1:
        raise CollectionError("orientation_ambiguous", "more than one exact oriented traversal remains")
    return solutions[0]


def collect(source, output):
    source, output = Path(source).resolve(), Path(output)
    paths = inventory(source)
    if not paths:
        raise ValueError("source has no valid direction filenames")
    check_output(source, output, paths, {"evidence.json", "collect-report.json"})
    collected, reports, payloads = {}, {}, {}
    recorded_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    for path in paths:
        requests = []
        report = {"status": "needs_review", "requests": requests}
        reports[path.stem] = report
        try:
            dataset = read_source(path)
            code = path.stem.rsplit("-", 1)[0]
            fields, reasons = metadata(dataset, code)
            if reasons:
                raise CollectionError(reasons[0], "source relation metadata conflicts")
            relations = {str(r["rel"]) for r in dataset.relations
                         if r["reltags"].get("type") == "route" and r["reltags"].get("route") == "bus"}
            if len(relations) != 1 or not re.fullmatch(r"[1-9][0-9]*", next(iter(relations), "")):
                raise CollectionError("relation_identity_ambiguous", "source must identify one numeric bus relation")
            relation_id = int(next(iter(relations)))
            if dataset.timestamp is None:
                raise CollectionError("extraction_timestamp_missing", "source extraction timestamp is unknown")
            cutoff = timestamp(dataset.timestamp)
            history_url = f"{API}/relation/{relation_id}/history.json"
            history_raw = fetch(history_url, requests)
            history_name = f"{path.stem}-relation-{relation_id}-history.json"
            payloads[history_name] = history_raw
            history = elements(history_raw, relation_id)
            eligible = [r for r in history if timestamp(r["timestamp"]) <= cutoff]
            if not eligible:
                raise CollectionError("historical_version_missing", "no relation version before extraction")
            selected = max(eligible, key=lambda r: r["version"])
            if selected.get("visible") is False:
                raise CollectionError("historical_relation_deleted", "latest historical relation version was deleted")
            version = selected["version"]
            relation_url = f"{API}/relation/{relation_id}/{version}.json"
            relation_raw = fetch(relation_url, requests)
            relation_name = f"{path.stem}-relation-{relation_id}-v{version}.json"
            payloads[relation_name] = relation_raw
            returned = elements(relation_raw, relation_id)
            if len(returned) != 1 or returned[0] != selected:
                raise CollectionError("response_invalid", "version snapshot does not match selected history entry")
            tags = selected.get("tags")
            if not isinstance(tags, dict) or tags.get("type") != "route" or tags.get("route") != "bus" or tags.get("ref") != code:
                raise CollectionError("relation_identity_mismatch", "historical bus relation ref differs from filename")
            occurrences = orient(dataset, selected.get("members"))
            evidence = OrderEvidence(relation_url, dataset.sha256,
                                     tuple(OrderedOccurrence(o["source_id"], o["reverse"]) for o in occurrences))
            normalized = normalize(dataset, evidence)
            if normalized.status != "candidate":
                raise CollectionError("normalization_failed", ", ".join(normalized.incidents))
            collected[path.stem] = {"source_ref": relation_url, "source_sha256": dataset.sha256,
                                   "order_sha256": order_sha256(occurrences), "occurrences": occurrences,
                                   "provenance": {"relation_id": relation_id, "relation_version": version,
                                                  "relation_timestamp": selected["timestamp"], "history_url": history_url,
                                                  "retrieved_at": recorded_at, "orientation_solutions": 1,
                                                  "member_order": "Exact historical relation way member sequence",
                                                  "orientation": "Unique continuous solution respecting roles and source oneway",
                                                  "history_snapshot": {"file": history_name, "sha256": hashlib.sha256(history_raw).hexdigest()},
                                                  "relation_snapshot": {"file": relation_name, "sha256": hashlib.sha256(relation_raw).hexdigest()},
                                                  "operational_validity": "unverified"}}
            report.update(status="collected", relation_id=relation_id, relation_version=version)
        except (OSError, SourceError, RecursionError) as error:
            unreadable = isinstance(error, OSError) or isinstance(error.__cause__, OSError)
            report.update(reason="source_unreadable" if unreadable else "source_invalid", error=str(error))
        except CollectionError as error:
            report.update(reason=error.reason, error=str(error))
    evidence = {"schema_version": 1, "metadata": {"recorded_at": recorded_at,
                "operational_validity": "unverified", "method": "Explicit historical OSM API relation/history retrieval"},
                "routes": collected}
    report = {"schema_version": 1, "recorded_at": recorded_at, "operational_validity": "unverified",
              "summary": {"directions": len(paths), "collected": len(collected), "needs_review": len(paths) - len(collected)},
              "routes": reports}
    payloads.update({"evidence.json": json_text(evidence), "collect-report.json": json_text(report)})
    output = check_output(source, output, paths, set(payloads))
    publish(output, payloads)
    return evidence
