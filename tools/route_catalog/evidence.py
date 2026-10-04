"""Strict subset transport for the existing A3 order/provenance contract."""
import json
from pathlib import Path
import re

from tools.a3_audit.__main__ import _unique_object, _finite_json, order_sha256
from tools.a3_audit.models import OrderEvidence, OrderedOccurrence


def parse_route(route, context):
    required = {"source_ref", "source_sha256", "occurrences"}
    if not isinstance(route, dict) or not required <= route.keys() or route.keys() - required - {"provenance", "order_sha256"}:
        raise ValueError(f"{context}: expected source_ref/source_sha256/occurrences and optional provenance/order_sha256")
    if not isinstance(route["source_ref"], str) or not route["source_ref"].strip():
        raise ValueError(f"{context}.source_ref: expected nonempty string")
    if not isinstance(route["source_sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", route["source_sha256"]):
        raise ValueError(f"{context}.source_sha256: expected lowercase SHA256")
    if "provenance" in route and not isinstance(route["provenance"], dict):
        raise ValueError(f"{context}.provenance: expected object")
    occurrences = route["occurrences"]
    if not isinstance(occurrences, list):
        raise ValueError(f"{context}.occurrences: expected array")
    parsed = []
    for index, value in enumerate(occurrences):
        where = f"{context}.occurrences[{index}]"
        if not isinstance(value, dict) or set(value) != {"source_id", "reverse"}:
            raise ValueError(f"{where}: expected source_id/reverse")
        if type(value["source_id"]) not in (str, int) or value["source_id"] == "" or type(value["reverse"]) is not bool:
            raise ValueError(f"{where}: invalid source ID or reversal")
        parsed.append(OrderedOccurrence(value["source_id"], value["reverse"]))
    if "order_sha256" in route and route["order_sha256"] != order_sha256(occurrences):
        raise ValueError(f"{context}.order_sha256: occurrence digest mismatch")
    return OrderEvidence(route["source_ref"], route["source_sha256"], tuple(parsed))


def load_evidence(path):
    """Bad directions stay isolated; a bad document blocks all supplied evidence."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_object)
        _finite_json(document, "evidence")
        if not isinstance(document, dict) or document.keys() - {"schema_version", "routes", "metadata"}:
            raise ValueError("expected schema_version/routes and optional metadata")
        if type(document.get("schema_version")) is not int or document["schema_version"] != 1:
            raise ValueError("schema_version must be integer 1")
        if not isinstance(document.get("routes"), dict) or ("metadata" in document and not isinstance(document["metadata"], dict)):
            raise ValueError("routes and metadata must be objects")
    except (OSError, UnicodeError, ValueError, RecursionError) as error:
        return {}, {}, {"document": f"{path}: {error}"}
    parsed, errors = {}, {}
    for name, route in document["routes"].items():
        try:
            if not re.fullmatch(r"[A-Z]+[1-9][0-9]*-[12]", name):
                raise ValueError("invalid route ID")
            parsed[name] = parse_route(route, name)
        except ValueError as error:
            errors[name] = str(error)
    return parsed, document, errors
