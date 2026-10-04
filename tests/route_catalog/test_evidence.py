"""OSM transport alone is replaced; relation selection and normalization run."""
import hashlib
import io
import json
from urllib.error import URLError

import pytest

from test_catalog import write_source


def relation(version=2, timestamp="2016-09-01T00:00:00Z", members=None, **extra):
    return {"type": "relation", "id": 123, "version": version, "timestamp": timestamp,
            "tags": {"type": "route", "route": "bus", "ref": "A1"},
            "members": members if members is not None else [{"type": "way", "ref": 1, "role": "forward"}], **extra}


def transport(monkeypatch, history, snapshot=None):
    history_raw = json.dumps({"elements": history}).encode()
    snapshot_raw = json.dumps({"elements": [snapshot or history[0]]}).encode()

    def open_url(request, timeout):
        url = request.full_url
        if url == "https://api.openstreetmap.org/api/0.6/relation/123/history.json":
            return io.BytesIO(history_raw)
        if url == "https://api.openstreetmap.org/api/0.6/relation/123/2.json":
            return io.BytesIO(snapshot_raw)
        raise AssertionError(f"Unexpected network request: {url}")

    monkeypatch.setattr("urllib.request.urlopen", open_url)
    return history_raw, snapshot_raw


def test_collector_selects_latest_version_before_extraction_and_saves_snapshot_hashes(tmp_path, monkeypatch):
    from tools.route_catalog.collector import collect
    source = write_source(tmp_path / "source")
    selected = relation()
    history_raw, snapshot_raw = transport(monkeypatch, [relation(1, "2015-01-01T00:00:00Z"),
                                                      relation(3, "2017-01-01T00:00:00Z"), selected], selected)
    result = collect(source.parent, tmp_path / "out")
    route = result["routes"]["A1-1"]
    assert route["source_ref"].endswith("/123/2.json")
    assert route["occurrences"] == [{"source_id": "way/1", "reverse": False}]
    provenance = route["provenance"]
    assert provenance["relation_version"] == 2
    assert provenance["relation_timestamp"] == "2016-09-01T00:00:00Z"
    assert provenance["orientation_solutions"] == 1
    for key, expected in [("history_snapshot", history_raw), ("relation_snapshot", snapshot_raw)]:
        snapshot = provenance[key]
        assert (tmp_path / "out" / snapshot["file"]).read_bytes() == expected
        assert snapshot["sha256"] == hashlib.sha256(expected).hexdigest()
    from tools.route_catalog.catalog import audit
    assert audit(source.parent, tmp_path / "derived", tmp_path / "out/evidence.json")["routes"][0]["status"] == "candidate"


@pytest.mark.parametrize("kind,reason", [("coverage", "relation_coverage_mismatch"), ("ambiguous", "orientation_ambiguous"),
                                        ("gap", "orientation_discontinuous"), ("oneway", "orientation_discontinuous"),
                                        ("future", "historical_version_missing"), ("identity", "relation_identity_mismatch"),
                                        ("role", "unsupported_member_role"), ("invalid", "response_invalid")])
def test_collector_never_normalizes_unproved_historical_order(tmp_path, monkeypatch, kind, reason):
    from tools.route_catalog.collector import collect
    lines = [("way/1", [[-73, 5], [-72, 6]], {"oneway": "yes"} if kind == "oneway" else {})]
    if kind == "gap":
        lines.append(("way/2", [[-70, 5], [-69, 6]], {}))
    source = write_source(tmp_path / "source", lines=lines)
    member = {"type": "way", "ref": 1, "role": "forward"}
    selected = relation(members=[member])
    if kind == "coverage":
        selected["members"].append({"type": "way", "ref": 2, "role": ""})
    elif kind == "ambiguous":
        member["role"] = ""
    elif kind == "gap":
        selected["members"].append({"type": "way", "ref": 2, "role": "forward"})
    elif kind == "oneway":
        member["role"] = "backward"
    elif kind == "future":
        selected["timestamp"] = "2017-01-01T00:00:00Z"
    elif kind == "identity":
        selected["tags"]["ref"] = "A2"
    elif kind == "role":
        member["role"] = "alternate"
    elif kind == "invalid":
        selected["version"] = True
    transport(monkeypatch, [selected], selected)
    result = collect(source.parent, tmp_path / "out")
    assert result["routes"] == {}
    report = json.loads((tmp_path / "out/collect-report.json").read_text(encoding="utf-8"))
    assert report["routes"]["A1-1"]["reason"] == reason
    assert report["routes"]["A1-1"]["status"] == "needs_review"


def test_collector_repeated_occurrences_and_reverse_roles_preserve_exact_traversal(tmp_path, monkeypatch):
    from tools.route_catalog.collector import collect
    source = write_source(tmp_path / "source")
    selected = relation(members=[{"type": "way", "ref": 1, "role": "forward"},
                                 {"type": "node", "ref": 7, "role": "stop"},
                                 {"type": "way", "ref": 1, "role": "backward"}])
    transport(monkeypatch, [selected], selected)
    route = collect(source.parent, tmp_path / "out")["routes"]["A1-1"]
    assert route["occurrences"] == [{"source_id": "way/1", "reverse": False}, {"source_id": "way/1", "reverse": True}]
    assert route["provenance"]["orientation_solutions"] == 1


def test_collector_transport_failure_records_bounded_retries_and_clears_previous_evidence(tmp_path, monkeypatch):
    from tools.route_catalog.collector import collect
    source = write_source(tmp_path / "source")
    transport(monkeypatch, [relation()])
    out = tmp_path / "out"
    assert collect(source.parent, out)["routes"]
    attempts = []

    def failed(request, timeout):
        attempts.append(timeout)
        raise URLError("fixture blocked")

    monkeypatch.setattr("urllib.request.urlopen", failed)
    result = collect(source.parent, out)
    assert result["routes"] == {} and attempts == [10, 10, 10]
    report = json.loads((out / "collect-report.json").read_text(encoding="utf-8"))
    route = report["routes"]["A1-1"]
    assert route["reason"] == "retrieval_failed"
    assert route["requests"][0]["attempts"] == 3
    assert "fixture blocked" in route["requests"][0]["error"]
    assert json.loads((out / "evidence.json").read_text())["routes"] == {}


def test_malformed_subset_evidence_does_not_block_other_valid_direction(tmp_path):
    from test_catalog import write_evidence
    from tools.route_catalog.catalog import audit
    source = write_source(tmp_path / "source")
    second = write_source(source.parent, "A1-2")
    path = write_evidence(tmp_path / "order.json", source)
    data = json.loads(path.read_text())
    data["routes"][second.stem] = {"source_ref": "bad"}
    path.write_text(json.dumps(data))
    entries = audit(source.parent, tmp_path / "out", path)["routes"]
    assert [r["status"] for r in entries] == ["candidate", "needs_review"]
    assert "evidence_invalid" in entries[1]["reasons"]


def test_collector_source_read_errors_and_recursive_json_preserve_successful_batch_output(tmp_path, monkeypatch):
    from test_catalog import add_unreadable_and_deep_sources
    from tools.route_catalog.collector import collect
    source = write_source(tmp_path / "source")
    transport(monkeypatch, [relation()])
    out = tmp_path / "out"
    collect(source.parent, out)
    deep, deep_sha = add_unreadable_and_deep_sources(source, monkeypatch)
    result = collect(source.parent, out)
    assert set(result["routes"]) == {"A1-1"}
    assert result["routes"]["A1-1"]["occurrences"] == [{"source_id": "way/1", "reverse": False}]
    report = json.loads((out / "collect-report.json").read_text(encoding="utf-8"))
    assert report["summary"] == {"directions": 3, "collected": 1, "needs_review": 2}
    assert report["routes"]["A1-2"]["reason"] == "source_unreadable"
    assert report["routes"]["A2-1"]["reason"] == "source_invalid"
    assert report["routes"]["A1-2"]["requests"] == report["routes"]["A2-1"]["requests"] == []
    assert json.loads((out / "evidence.json").read_text())["routes"]["A1-1"]["source_ref"].endswith("/123/2.json")
