"""Offline CLI contracts use local synthetic data, never a sibling checkout."""

import hashlib
import json
import subprocess
import sys

import pytest

from tools.a3_audit.normalize import normalize
from tools.a3_audit.source import read_source
from tools.a3_audit.topology import analyze_topology


@pytest.fixture
def sources(tmp_path):
    directory = tmp_path / "source"
    directory.mkdir()
    document = {
        "type": "FeatureCollection", "timestamp": "2016-10-01T18:56:02Z",
        "copyright": "OpenStreetMap contributors, ODbL 1.0",
        "features": [
            {"type": "Feature", "id": "way/1", "properties": {},
             "geometry": {"type": "LineString", "coordinates": [[-73, 5], [-72, 6]]}},
            {"type": "Feature", "id": "node/1", "properties": {"highway": "traffic_signals"},
             "geometry": {"type": "Point", "coordinates": [-73, 5]}},
        ],
    }
    for name in ("A3-1", "A3-2"):
        (directory / f"{name}.geojson").write_text(json.dumps(document), encoding="utf-8")
    # Other routes are deliberately ignored, including malformed ones.
    (directory / "A4.geojson").write_text("not JSON", encoding="utf-8")
    return directory


def cli(source, output, evidence=None):
    args = [sys.executable, "-X", "utf8", "-m", "tools.a3_audit", "--source", str(source), "--output", str(output)]
    if evidence is not None:
        args.extend(["--evidence", str(evidence)])
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8")


def evidence_document(source):
    return {"schema_version": 1, "routes": {
        name: {
            "source_ref": "https://example.org/relation/1/2.json",
            "source_sha256": hashlib.sha256((source / f"{name}.geojson").read_bytes()).hexdigest(),
            "occurrences": [{"source_id": "way/1", "reverse": False}],
        } for name in ("A3-1", "A3-2")
    }}


def write_evidence(tmp_path, document):
    path = tmp_path / "order.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_report_records_source_hash_and_uncertainty(sources):
    from tools.a3_audit.report import build_report

    dataset = read_source(sources / "A3-1.geojson")
    report = build_report(dataset, analyze_topology(dataset), normalize(dataset, None))
    assert report["source"]["sha256"] == dataset.sha256
    assert report["source"]["name"] == "A3-1.geojson"
    assert report["source"]["timestamp"] == "2016-10-01T18:56:02Z"
    assert report["source"]["license"] == dataset.license
    assert report["normalization"]["status"] == "needs_review"
    assert report["operational_validity"] == "unverified"
    assert "missing_order_evidence" in report["normalization"]["incidents"]
    assert report["inventory"]["points"][0]["tags"] == {"highway": "traffic_signals"}
    assert report["inventory"]["official_stops_inferred"] == 0
    assert report["topology"]["observations"] == list(analyze_topology(dataset).observations)
    assert "source_commit" not in report["source"]


def test_offline_report_without_order(sources, tmp_path):
    output = tmp_path / "output"
    result = cli(sources, output)
    assert result.returncode == 0, result.stderr
    assert "A3-1: needs_review" in result.stdout
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    assert report["generated_at"].endswith("Z")
    assert set(report["routes"]) == {"A3-1", "A3-2"}
    for name, route in report["routes"].items():
        assert route["normalization"]["status"] == "needs_review"
        candidate = json.loads((output / f"{name}-candidate.geojson").read_text(encoding="utf-8"))
        assert candidate["features"] == []
    markdown = (output / "report.md").read_text(encoding="utf-8")
    assert "needs_review" in markdown
    assert "2016-10-01T18:56:02Z" in markdown
    assert str(sources) not in markdown


def test_cli_does_not_modify_sources(sources, tmp_path):
    before = {p.name: p.read_bytes() for p in sources.iterdir()}
    assert cli(sources, tmp_path / "output").returncode == 0
    assert {p.name: p.read_bytes() for p in sources.iterdir()} == before


def test_explicit_evidence_exports_historical_candidate(sources, tmp_path):
    evidence = write_evidence(tmp_path, evidence_document(sources))
    output = tmp_path / "output"
    result = cli(sources, output, evidence)
    assert result.returncode == 0, result.stderr
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    route = report["routes"]["A3-1"]
    assert route["normalization"]["status"] == "candidate"
    assert route["evidence"]["source_ref"] == "https://example.org/relation/1/2.json"
    candidate = json.loads((output / "A3-1-candidate.geojson").read_text(encoding="utf-8"))
    properties = candidate["features"][0]["properties"]
    assert properties["historical_candidate"] is True
    assert properties["operational_validity"] == "unverified"
    assert properties["source_sha256"] == route["source"]["sha256"]
    assert properties["license"] == route["source"]["license"]
    assert candidate["features"][0]["geometry"]["coordinates"] == [[-73, 5], [-72, 6]]
    # A subsequent audit must not leave stale valid-looking geometry.
    assert cli(sources, output).returncode == 0
    assert json.loads((output / "A3-1-candidate.geojson").read_text())["features"] == []


def test_malformed_second_source_preserves_existing_outputs(sources, tmp_path):
    output = tmp_path / "output"
    output.mkdir()
    (output / "report.json").write_bytes(b"previous report")
    (sources / "A3-2.geojson").write_bytes(b"{")
    result = cli(sources, output)
    assert result.returncode != 0
    assert "A3-2.geojson" in result.stderr
    assert "collection" in result.stderr
    assert (output / "report.json").read_bytes() == b"previous report"
    assert list(output.iterdir()) == [output / "report.json"]


@pytest.mark.parametrize("metadata", [{}, {
    "provenance": {"method": "document-wide", "reviewed": False},
    "notes": ["historical", {"score": 1.25, "unknown": None}],
}])
def test_evidence_document_metadata_is_preserved_in_exports(sources, tmp_path, metadata):
    document = evidence_document(sources)
    document["metadata"] = metadata
    for name in ("A3-1", "A3-2"):
        document["routes"][name]["provenance"] = {"method": "route-specific", "route": name}
    evidence_path = write_evidence(tmp_path, document)
    original = evidence_path.read_bytes()
    output = tmp_path / "output"

    result = cli(sources, output, evidence_path)

    assert result.returncode == 0, result.stderr
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    for name in ("A3-1", "A3-2"):
        evidence = report["routes"][name]["evidence"]
        assert evidence["metadata"] == metadata
        assert evidence["provenance"] == {"method": "route-specific", "route": name}
        candidate = json.loads((output / f"{name}-candidate.geojson").read_text(encoding="utf-8"))
        assert candidate["provenance"]["evidence"]["metadata"] == metadata
        assert candidate["features"][0]["properties"]["evidence"]["metadata"] == metadata
    assert evidence_path.read_bytes() == original


@pytest.mark.parametrize("suffix", ["", "nested"])
def test_output_collision_is_rejected(sources, suffix):
    before = {p.name: p.read_bytes() for p in sources.iterdir()}
    result = cli(sources, sources / suffix)
    assert result.returncode != 0
    assert "output" in result.stderr
    assert {p.name: p.read_bytes() for p in sources.iterdir()} == before


@pytest.mark.parametrize("field,value", [
    ("reverse", "false"), ("reverse", 0), ("source_id", True),
    ("source_id", 1.0), ("source_id", ""), ("source_id", None),
])
def test_evidence_occurrences_are_strict(sources, tmp_path, field, value):
    document = evidence_document(sources)
    document["routes"]["A3-2"]["occurrences"][0][field] = value
    output = tmp_path / "output"
    result = cli(sources, output, write_evidence(tmp_path, document))
    assert result.returncode != 0
    assert "order.json" in result.stderr
    assert "A3-2" in result.stderr
    assert "occurrences[0]" in result.stderr
    assert not output.exists()


@pytest.mark.parametrize("mutation", [
    lambda d: d.update(schema_version=True),
    lambda d: d["routes"].pop("A3-2"),
    lambda d: d["routes"]["A3-2"].update(source_sha256=123),
    lambda d: d["routes"]["A3-2"].update(source_ref=" "),
    lambda d: d["routes"]["A3-2"].update(occurrences={}),
    lambda d: d["routes"]["A3-2"]["occurrences"][0].update(revers=True),
])
def test_malformed_evidence_is_not_ignored(sources, tmp_path, mutation):
    document = evidence_document(sources)
    mutation(document)
    output = tmp_path / "output"
    result = cli(sources, output, write_evidence(tmp_path, document))
    assert result.returncode != 0
    assert "order.json" in result.stderr
    assert not output.exists()


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity", "1e999"])
def test_nonfinite_evidence_metadata_is_rejected(sources, tmp_path, number):
    text = json.dumps(evidence_document(sources))
    text = text.replace('"schema_version": 1', '"metadata": {"bad": ' + number + '}, "schema_version": 1')
    path = tmp_path / "order.json"
    path.write_text(text)
    result = cli(sources, tmp_path / "output", path)
    assert result.returncode != 0
    assert "order.json" in result.stderr
    assert not (tmp_path / "output").exists()


def test_duplicate_evidence_keys_are_rejected(sources, tmp_path):
    path = tmp_path / "order.json"
    path.write_text(json.dumps(evidence_document(sources)).replace('"reverse": false', '"reverse": true, "reverse": false'))
    result = cli(sources, tmp_path / "output", path)
    assert result.returncode != 0
    assert "duplicate" in result.stderr


def test_hash_mismatch_is_reported_without_geometry(sources, tmp_path):
    document = evidence_document(sources)
    document["routes"]["A3-2"]["source_sha256"] = "0" * 64
    output = tmp_path / "output"
    result = cli(sources, output, write_evidence(tmp_path, document))
    assert result.returncode == 0, result.stderr
    report = json.loads((output / "report.json").read_text())
    assert "source_hash_mismatch" in report["routes"]["A3-2"]["normalization"]["incidents"]
    assert json.loads((output / "A3-2-candidate.geojson").read_text())["features"] == []


def test_output_cannot_overwrite_evidence(sources, tmp_path):
    output = tmp_path / "output"
    output.mkdir()
    path = output / "report.json"
    path.write_text(json.dumps(evidence_document(sources)))
    original = path.read_bytes()
    result = cli(sources, output, path)
    assert result.returncode != 0
    assert "evidence" in result.stderr
    assert path.read_bytes() == original


def test_bad_evidence_preserves_all_previous_outputs(sources, tmp_path):
    output = tmp_path / "output"
    assert cli(sources, output).returncode == 0
    before = {p.name: p.read_bytes() for p in output.iterdir()}
    document = evidence_document(sources)
    document["routes"]["A3-2"]["order_sha256"] = "0" * 64
    result = cli(sources, output, write_evidence(tmp_path, document))
    assert result.returncode != 0
    assert "A3-2.order_sha256" in result.stderr
    assert {p.name: p.read_bytes() for p in output.iterdir()} == before


def test_source_symlink_to_output_is_not_overwritten(sources, tmp_path):
    output = tmp_path / "output"
    output.mkdir()
    destination = output / "report.json"
    destination.write_bytes((sources / "A3-1.geojson").read_bytes())
    original = destination.read_bytes()
    linked_source = sources / "A3-1.geojson"
    linked_source.unlink()
    try:
        linked_source.symlink_to(destination)
    except OSError:
        pytest.skip("This OS/account cannot create symlinks")
    result = cli(sources, output)
    assert result.returncode != 0
    assert "source" in result.stderr
    assert destination.read_bytes() == original
