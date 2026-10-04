"""Catalog boundaries use exact local data, not inferred traversal order."""
import hashlib
import json
from pathlib import Path

import pytest


def write_source(directory, name="A1-1", *, tags=None, lines=None):
    directory.mkdir(exist_ok=True)
    tags = tags if tags is not None else {"type": "route", "route": "bus", "ref": name.split("-")[0],
                                          "from": "Uno", "to": "Dos", "operator": "Histórico"}
    lines = lines or [("way/1", [[-73, 5], [-72, 6]], {})]
    document = {"type": "FeatureCollection", "timestamp": "2016-10-01T18:56:02Z", "copyright": "ODbL",
                "features": [{"type": "Feature", "id": sid,
                              "properties": {**extra, "@relations": [{"rel": "123", "role": "", "reltags": tags}]},
                              "geometry": {"type": "LineString", "coordinates": coords}}
                             for sid, coords, extra in lines]}
    path = directory / f"{name}.geojson"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def write_evidence(path, source, occurrences=None):
    route = {"source_ref": "https://example.org/relation/123/2.json",
             "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
             "occurrences": occurrences or [{"source_id": "way/1", "reverse": False}],
             "provenance": {"historical": True}}
    path.write_text(json.dumps({"schema_version": 1, "routes": {source.stem: route}}), encoding="utf-8")
    return path


@pytest.mark.parametrize("field,value,reason", [
    ("timestamp", "", "source_timestamp_invalid"),
    ("timestamp", "2016-02-30T00:00:00Z", "source_timestamp_invalid"),
    ("timestamp", "yesterday", "source_timestamp_invalid"),
    ("copyright", "  ", "source_license_invalid"),
])
def test_invalid_source_declarations_are_safe_and_isolated(tmp_path, field, value, reason):
    from tools.route_catalog.catalog import audit
    good = write_source(tmp_path / "source")
    bad = write_source(good.parent, "A1-2")
    document = json.loads(bad.read_bytes())
    document[field] = value
    bad.write_text(json.dumps(document), encoding="utf-8")
    evidence = write_evidence(tmp_path / "order.json", good)
    order = json.loads(evidence.read_bytes())
    order["routes"][bad.stem] = {**order["routes"][good.stem], "source_sha256": hashlib.sha256(bad.read_bytes()).hexdigest()}
    evidence.write_text(json.dumps(order), encoding="utf-8")
    out = tmp_path / "out"
    entries = audit(good.parent, out, evidence)["routes"]
    assert entries[0]["status"] == "candidate"
    assert entries[1]["status"] == "needs_review"
    assert entries[1]["reasons"] == [reason]
    assert entries[1]["source"]["timestamp" if field == "timestamp" else "license"] is None
    assert entries[1]["source"]["sha256"] == hashlib.sha256(bad.read_bytes()).hexdigest()
    assert entries[1]["geometry"] is None
    assert not (out / "A1-2-candidate.geojson").exists()
    report = json.loads((out / "report.json").read_bytes())["routes"][bad.stem]
    assert report["source"]["timestamp" if field == "timestamp" else "license"] == value


def test_unknown_source_declarations_allow_evidenced_candidates(tmp_path):
    from tools.route_catalog.catalog import audit
    source = write_source(tmp_path / "source")
    document = json.loads(source.read_bytes())
    for field in ("timestamp", "copyright"):
        document.pop(field)
    source.write_text(json.dumps(document), encoding="utf-8")
    evidence = write_evidence(tmp_path / "order.json", source)
    out = tmp_path / "out"
    entry = audit(source.parent, out, evidence)["routes"][0]
    assert entry["status"] == "candidate"
    assert entry["source"]["timestamp"] is None and entry["source"]["license"] is None
    geometry = json.loads((out / entry["geometry"]["file"]).read_bytes())
    for metadata in (geometry["provenance"], geometry["features"][0]["properties"]):
        assert metadata["source_timestamp"] is None and metadata["license"] is None


def test_pinned_inventory_contains_all_52_naturally_sorted_directions(tmp_path):
    from tools.route_catalog.catalog import audit
    source = Path(__file__).resolve().parents[3] / "referencia-duitamap/data"
    if not source.exists():
        pytest.skip("Pinned historical checkout unavailable")
    result = audit(source, tmp_path / "out")
    routes = result["routes"]
    assert len(routes) == 52
    assert [route["id"] for route in routes[:6]] == ["A1-1", "A1-2", "A2-1", "A2-2", "A3-1", "A3-2"]
    assert all(route["geometry"] is None and route["operational_validity"] == "unverified" for route in routes)


def test_candidate_retains_metadata_provenance_and_exact_export_hash(tmp_path):
    from tools.route_catalog.catalog import audit
    source = write_source(tmp_path / "source")
    evidence = write_evidence(tmp_path / "order.json", source)
    result = audit(source.parent, tmp_path / "out", evidence)
    route = result["routes"][0]
    assert (route["from"], route["to"], route["operator"]) == ("Uno", "Dos", "Histórico")
    assert route["status"] == "candidate"
    geometry = tmp_path / "out" / route["geometry"]["file"]
    assert geometry.name == "A1-1-candidate.geojson"
    assert route["geometry"]["sha256"] == hashlib.sha256(geometry.read_bytes()).hexdigest()
    document = json.loads(geometry.read_text(encoding="utf-8"))
    assert document["provenance"]["source_sha256"] == route["source"]["sha256"]
    assert document["features"][0]["properties"]["evidence"]["provenance"] == {"historical": True}
    assert document["features"][0]["geometry"]["coordinates"] == [[-73, 5], [-72, 6]]


def test_arbitrary_source_does_not_inherit_pinned_commit_claim(tmp_path):
    from tools.route_catalog.catalog import audit
    source = write_source(tmp_path / "source")
    result = audit(source.parent, tmp_path / "out")
    assert result["source"] == {"repository": None, "commit": None}
    declared = audit(source.parent, tmp_path / "declared", source_commit="a" * 40)
    assert declared["source"]["commit"] == "a" * 40


def test_malformed_direction_retains_identity_and_hash_without_hiding_others(tmp_path):
    from tools.route_catalog.catalog import audit
    source = write_source(tmp_path / "source")
    bad = source.parent / "A1-2.geojson"
    bad.write_bytes(b"{broken")
    (source.parent / "unsafe-9.geojson").write_bytes(b"{ignored")
    result = audit(source.parent, tmp_path / "out")
    assert [r["id"] for r in result["routes"]] == ["A1-1", "A1-2"]
    route = result["routes"][1]
    assert route["source"]["sha256"] == hashlib.sha256(b"{broken").hexdigest()
    assert route["from"] is None and route["to"] is None and route["operator"] is None
    assert route["reasons"] == ["source_invalid"] and route["geometry"] is None


@pytest.mark.parametrize("change,reason", [("ref", "route_ref_mismatch"), ("metadata", "metadata_ambiguous")])
def test_conflicting_tags_do_not_supply_candidate_metadata(tmp_path, change, reason):
    from tools.route_catalog.catalog import audit
    source = write_source(tmp_path / "source")
    data = json.loads(source.read_text(encoding="utf-8"))
    rel = data["features"][0]["properties"]["@relations"][0]
    if change == "ref":
        rel["reltags"]["ref"] = "A2"
    else:
        other = json.loads(json.dumps(rel))
        other["reltags"]["from"] = "Otro"
        data["features"][0]["properties"]["@relations"].append(other)
    source.write_text(json.dumps(data), encoding="utf-8")
    evidence = write_evidence(tmp_path / "order.json", source)
    route = audit(source.parent, tmp_path / "out", evidence)["routes"][0]
    assert route["status"] == "needs_review" and reason in route["reasons"]
    assert route["from"] is None
    assert route["geometry"] is None


@pytest.mark.parametrize("kind,reason", [("missing", "missing_order_evidence"), ("hash", "source_hash_mismatch"),
                                        ("gap", "discontinuous_join"), ("oneway", "oneway_conflict"),
                                        ("malformed", "evidence_invalid")])
def test_incompatible_or_missing_evidence_never_exports_usable_geometry(tmp_path, kind, reason):
    from tools.route_catalog.catalog import audit
    source = write_source(tmp_path / "source", lines=[("way/1", [[-73, 5], [-72, 6]], {"oneway": "yes"})])
    path = write_evidence(tmp_path / "order.json", source)
    data = json.loads(path.read_text(encoding="utf-8"))
    route = data["routes"]["A1-1"]
    if kind == "hash":
        route["source_sha256"] = "0" * 64
    elif kind in ("oneway", "gap"):
        route["occurrences"] = [{"source_id": "way/1", "reverse": kind == "oneway"},
                                {"source_id": "way/1", "reverse": False}]
    elif kind == "malformed":
        route["occurrences"][0]["reverse"] = "false"
    path.write_text(json.dumps(data), encoding="utf-8")
    result = audit(source.parent, tmp_path / "out", None if kind == "missing" else path)["routes"][0]
    assert result["status"] == "needs_review" and reason in result["reasons"]
    assert result["geometry"] is None
    assert not (tmp_path / "out/A1-1-candidate.geojson").exists()


def test_subset_bad_evidence_isolated_and_old_candidate_removed(tmp_path):
    from tools.route_catalog.catalog import audit
    source = write_source(tmp_path / "source")
    write_source(source.parent, "A1-2")
    path = write_evidence(tmp_path / "order.json", source)
    out = tmp_path / "out"
    result = audit(source.parent, out, path)
    assert [r["status"] for r in result["routes"]] == ["candidate", "needs_review"]
    audit(source.parent, out)
    assert not (out / "A1-1-candidate.geojson").exists()
    assert all(r["geometry"] is None for r in json.loads((out / "catalog.json").read_text())["routes"])


@pytest.mark.parametrize("destination", ["source", "nested", "evidence", "ancestor"])
def test_destinations_cannot_overlap_inputs(tmp_path, destination):
    from tools.route_catalog.catalog import audit
    source = write_source(tmp_path / "source")
    evidence = write_evidence(tmp_path / "catalog.json", source)
    before = source.read_bytes(), evidence.read_bytes()
    out = {"source": source.parent, "nested": source.parent / "out", "evidence": tmp_path,
           "ancestor": tmp_path}[destination]
    with pytest.raises(ValueError, match="output|evidence|source"):
        audit(source.parent, out, evidence)
    assert before == (source.read_bytes(), evidence.read_bytes())


def add_unreadable_and_deep_sources(source, monkeypatch):
    """Fail only file transport for one input; malformed depth is real JSON."""
    unreadable = write_source(source.parent, "A1-2")
    deep = source.parent / "A2-1.geojson"
    raw = b'{"type":"FeatureCollection","nested":' + b'[' * 10000 + b'0' + b']' * 10000 + b',"features":[]}'
    deep.write_bytes(raw)
    original = Path.read_bytes

    def read_bytes(path):
        if path == unreadable:
            raise PermissionError("fixture source access denied")
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    return deep, hashlib.sha256(raw).hexdigest()


def test_source_read_errors_and_recursive_json_are_isolated_from_valid_candidate(tmp_path, monkeypatch):
    from tools.route_catalog.catalog import audit
    source = write_source(tmp_path / "source")
    evidence = write_evidence(tmp_path / "order.json", source)
    out = tmp_path / "out"
    audit(source.parent, out, evidence)
    candidate_bytes = (out / "A1-1-candidate.geojson").read_bytes()
    deep, deep_sha = add_unreadable_and_deep_sources(source, monkeypatch)
    entries = audit(source.parent, out, evidence)["routes"]
    assert [r["id"] for r in entries] == ["A1-1", "A1-2", "A2-1"]
    assert entries[0]["status"] == "candidate"
    assert entries[1]["reasons"] == ["source_unreadable"] and entries[1]["source"]["sha256"] is None
    assert entries[2]["reasons"] == ["source_invalid"] and entries[2]["source"]["sha256"] == deep_sha
    assert all(r["geometry"] is None and r["from"] is None for r in entries[1:])
    assert (out / "A1-1-candidate.geojson").read_bytes() == candidate_bytes
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert "fixture source access denied" in report["routes"]["A1-2"]["error"]
    assert report["summary"] == {"directions": 3, "candidate": 1, "needs_review": 2}
