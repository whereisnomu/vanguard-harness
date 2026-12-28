import pytest

from vanguard.agents import private
from vanguard.code_search import search_code


def test_live_sources(tmp_path):
    def find(mode="symbol", query="hello", root=tmp_path, **kwargs):
        return search_code(root, ["src/"], query, mode=mode, private=private, **kwargs)

    folder = tmp_path / "src"
    folder.mkdir()
    source = folder / "a.py"
    source.write_text("def hello(): return 1")
    assert find()["matches"][0]["context"] == ["def hello(): return 1"]
    source.write_text("def hello(): return 2")
    source.rename(folder / "b.py")
    assert find()["matches"][0]["path"] == "src/b.py"
    assert find("range", "1-1", path="src/b.py")["matches"][0]["context"] == ["def hello(): return 2"]
    test = folder / "test_a.py"
    test.write_text("def test_it():\n    assert hello() == 2")
    assert find("tests")["matches"][0]["line"] == 2
    (folder / "b.py").unlink()
    assert not find()["matches"]
    test.write_text("def hello(")
    assert "syntax_error" in find()["reasons"]
    assert not find(root=folder)["matches"]
    for path in ["../outside", "other.py", "src/.env"]:
        with pytest.raises(ValueError):
            find(path=path)


def test_range_inside_private_key_is_safe(tmp_path):
    (tmp_path / "a.txt").write_text("-----BEGIN PRIVATE KEY-----\nfixture-data\n-----END PRIVATE KEY-----")
    result = search_code(tmp_path, ["a.txt"], "2-2", mode="range", path="a.txt", private=private)
    assert "fixture-data" not in str(result)


def test_signature_uses_current_worktree_and_ignores_stale_index(tmp_path):
    for name in ("left", "right"):
        root = tmp_path / name
        root.mkdir()
        (root / "index.json").write_text("{broken")
        (root / "a.py").write_text(f"class X:\n    async def get(\n        self, {name}: int\n    ): return 0")
        result = search_code(root, ["a.py"], "get", mode="signature", private=private)
        assert result["matches"][0]["context"] == [
            "    async def get(", f"        self, {name}: int", "    ):"]
