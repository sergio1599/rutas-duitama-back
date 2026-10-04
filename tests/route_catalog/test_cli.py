import json
import subprocess
import sys

from test_catalog import write_source


def test_audit_command_is_offline_and_prints_each_direction(tmp_path):
    source = write_source(tmp_path / "source")
    (source.parent / "A1-2.geojson").write_bytes(b"{")
    result = subprocess.run([sys.executable, "-X", "utf8", "-m", "tools.route_catalog", "audit", "--source", str(source.parent),
                             "--output", str(tmp_path / "out")], capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    assert "A1-1: needs_review" in result.stdout and "A1-2: needs_review" in result.stdout
    assert len(json.loads((tmp_path / "out/catalog.json").read_text(encoding="utf-8"))["routes"]) == 2


def test_collect_command_uses_fixture_transport_and_records_blocked_direction(tmp_path, monkeypatch, capsys):
    from tools.route_catalog.__main__ import main
    from urllib.error import URLError
    source = write_source(tmp_path / "source")

    def blocked(request, timeout):
        raise URLError("fixture: network unavailable")

    monkeypatch.setattr("urllib.request.urlopen", blocked)
    assert main(["collect-evidence", "--source", str(source.parent), "--output", str(tmp_path / "out")]) == 0
    assert "collected: 0" in capsys.readouterr().out
    report = json.loads((tmp_path / "out/collect-report.json").read_text(encoding="utf-8"))
    assert report["routes"]["A1-1"]["reason"] == "retrieval_failed"


def test_audit_output_collision_has_nonzero_exit_without_touching_source(tmp_path):
    from tools.route_catalog.__main__ import main
    source = write_source(tmp_path / "source")
    before = source.read_bytes()
    assert main(["audit", "--source", str(source.parent), "--output", str(source.parent)]) == 1
    assert source.read_bytes() == before
