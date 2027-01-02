import json
import os

from vanguard.cli import main
from vanguard.knowledge_catalog import trace_catalog


def test_trace_both_directions_without_running_modules(tmp_path, capsys):
    (tmp_path / "spec.md").write_text("# Charge {#REQ-1}\n")
    (tmp_path / "pay.py").write_text(
        "raise RuntimeError()\n# implements: REQ-1\ndef charge(): pass\n"
    )
    (tmp_path / "test_pay.py").write_text(
        "from pay import charge as run\ndef test_charge(): run()\n"
    )
    args = ["knowledge", "trace", "--source", str(tmp_path), "--query"]
    try:
        code = main([*args, "REQ-1"])
    except SystemExit as exc:
        code = exc.code
    assert code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "current"
    assert result["edges"] == [
        {"from": "pay.charge", "to": "REQ-1", "kind": "implements",
         "basis": "explicit", "source": "pay.py", "line": 2},
    ]
    assert main([*args, "pay.charge"]) == 0
    reverse = json.loads(capsys.readouterr().out)
    assert reverse["edges"][0] == result["edges"][0]
    assert reverse["edges"][1] == {
        "from": "test_pay.py::test_charge", "to": "pay.charge", "kind": "calls",
        "basis": "inferred", "source": "test_pay.py", "line": 2,
    }

def test_rebuild_uses_content_paths_format_and_project(tmp_path):
    source = tmp_path / "one"
    source.mkdir()
    spec = source / "spec.md"
    spec.write_text("# A {#R1}")
    code = source / "a.py"
    code.write_text("# implements: R1\ndef f(): pass")
    first = trace_catalog(source)
    assert first == trace_catalog(source)
    assert trace_catalog(source, revision=first["revision"])["previous"] == "current"
    stamp = code.stat()
    code.write_text("# implements: R2\ndef f(): pass")
    os.utime(code, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    changed = trace_catalog(source, revision=first["revision"])
    assert changed["previous"] == "stale"
    assert not changed["edges"] and changed["issues"][0]["reason"] == "missing"
    spec.write_text("# A {#R2}")
    second = trace_catalog(source)
    assert second["edges"][0]["to"] == "R2"
    moved = code.rename(source / "b.py")
    third = trace_catalog(source, revision=second["revision"])
    assert third["previous"] == "stale" and third["edges"][0]["from"] == "b.f"
    moved.unlink()
    assert trace_catalog(source, revision=third["revision"])["previous"] == "stale"
    other = tmp_path / "two"
    other.mkdir()
    (other / "spec.md").write_bytes(spec.read_bytes())
    assert trace_catalog(other)["revision"] != trace_catalog(source)["revision"]
    assert trace_catalog(other, revision="v0:old")["previous"] == "stale"
    assert trace_catalog(other, "R2")["edges"] == []


def test_partial_ambiguous_and_recovered(tmp_path):
    (tmp_path / "spec.md").write_text("# A {#R1}")
    for name in ("a.py", "b.py"):
        (tmp_path / name).write_text("# implements: R1\ndef run(): pass")
    bad = tmp_path / "bad.py"
    bad.write_text("def broken(")
    (tmp_path / ".ignored.py").write_text("def hidden(): pass")
    result = trace_catalog(tmp_path, "R1")
    assert result["status"] == "partial"
    assert result["issues"] == [{"source": "bad.py", "reason": "SyntaxError"}]
    assert {edge["from"] for edge in result["edges"]} == {"a.run", "b.run"}
    assert ".ignored.py" not in result["sources"]
    bad.write_text("def fixed(): pass")
    assert trace_catalog(tmp_path)["status"] == "current"
    (tmp_path / "second.md").write_text("# Duplicate {#R1}")
    ambiguous = trace_catalog(tmp_path, "R1")
    assert ambiguous["edges"] == []
    assert ambiguous["issues"][0]["reason"] == "ambiguous"
    assert trace_catalog(tmp_path, "run")["match"] == "ambiguous"
    assert trace_catalog(tmp_path, "unknown")["match"] == "missing"


def test_requirement_exposes_test_call_and_skipped_source(tmp_path):
    (tmp_path / "spec.md").write_text("# A {#R}")
    (tmp_path / "a.py").write_text("# implements: R\ndef save(): pass")
    (tmp_path / "test_a.py").write_text(
        "import a\nclass TestA:\n    def test_save(self): a.save()"
    )
    result = trace_catalog(tmp_path, "R")
    assert result["test_calls"] == [
        {"from": "test_a.py::TestA::test_save", "to": "a.save", "kind": "calls",
         "basis": "inferred", "source": "test_a.py", "line": 3}
    ]
    (tmp_path / "large.py").write_bytes(b" " * 524289)
    partial = trace_catalog(tmp_path, "R")
    assert partial["status"] == "partial"
    assert partial["issues"] == [{"source": "large.py", "reason": "oversize"}]
    assert partial["test_calls"] == result["test_calls"]


def test_only_explicit_heading_ids_and_no_guess_for_unbound_call(tmp_path):
    (tmp_path / "spec.md").write_text("Example {#preamble}\n# Generated\n")
    (tmp_path / "a.py").write_text("def save(): pass")
    (tmp_path / "b.py").write_text("def save(): pass")
    (tmp_path / "test_api.py").write_text("def test_save(): save()")
    result = trace_catalog(tmp_path)
    assert not [node for node in result["nodes"] if node["kind"] == "requirement"]
    assert not [edge for edge in result["edges"] if edge["kind"] == "calls"]
    assert result["issues"] == [
        {"source": "test_api.py", "line": 1, "reason": "ambiguous", "target": "save"}
    ]
