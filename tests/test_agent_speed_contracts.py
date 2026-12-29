import json

from vanguard.cli import main


def test_signature_cli(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.py").write_text("def hello(x: int):\n    return x\n")
    assert main(["search-code", "hello", "--path", "a.py", "--mode", "signature"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["complete"]
    assert result["matches"] == [{"path": "a.py", "line": 1, "context_start": 1,
                                  "context": ["def hello(x: int):"]}]


def test_legacy_literal_cli(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.py").write_text("hello\nhello\n")
    assert main(["search-code", "hello", "--path", "a.py"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["complete"] and data["reasons"] == []
    assert [(m["path"], m["line"]) for m in data["matches"]] == [("a.py", 1), ("a.py", 2)]
