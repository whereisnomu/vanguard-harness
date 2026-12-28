import json

from vanguard.sessions import Session


def test_repeated_search_evidence_after_resume(tmp_path):
    def resume(run="run", project=tmp_path):
        return Session({"id": "t"}, project, {"run_dir": tmp_path / run, "spec": "s"}, [])

    def send(session, number, **kwargs):
        session.finish_tool({"id": str(number), "function": {"name": "search_code"}},
                            value, args={"query": "abc"}, **kwargs)
        return json.loads(session.data["messages"][-1]["content"])

    value = {"complete": True, "reasons": [], "matches": [
        {"context": ["abc" * 200, "password=abcdefgh"]}]}
    first = send(resume(), 1)
    repeated = send(resume(), 2)
    assert repeated.get("already_in_context") is True
    assert "abcdefgh" not in str(first)
    saved = json.loads(resume().path.read_text(encoding="utf8"))
    index = int(repeated["evidence"].split("/")[-2])
    assert saved["events"][index]["result"] == first
    assert send(resume("other", tmp_path / "another"), 3) == first
    session = resume()
    session.data["messages"].clear()
    assert send(session, 4) == first
    session.data["files"]["a"] = {"sha256": "changed"}
    assert send(session, 5) == first
    assert send(session, 6, error=True) == first
    value.update(complete=False, reasons=["missing_path"])
    for number in [7, 8]:
        assert send(session, number)["reasons"] == ["missing_path"]


def test_spec_window_parameters_and_change(tmp_path):
    session = Session({"id": "t"}, tmp_path, {"run_dir": tmp_path, "spec": "x" * 500}, [])

    def send(number, start=1, text="x"):
        session.finish_tool({"id": str(number), "function": {"name": "read_context"}},
                            {"content": text * 250, "more": True},
                            args={"document": "spec", "start_line": start})
        return json.loads(session.data["messages"][-1]["content"])

    assert send(1)["more"]
    assert send(2).get("already_in_context")
    assert send(3, 2)["more"]
    assert send(4, 2, "y")["content"] == "y" * 250
