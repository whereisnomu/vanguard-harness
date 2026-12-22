import io
import json

import pytest

from vanguard.session_bundle import export_bundle, import_bundle, inspect_bundle


class Terminal(io.StringIO):
    def isatty(self):
        return True


def test_portable_handoff_requires_review_and_detects_tampering(monkeypatch, tmp_path):
    def preview(*args, **kwargs):
        return {"status": "ok", "preview": json.dumps({"prior_session": {
            "messages": [{"role": "user", "text": "Investigate sk-abcdefghijklmnop"}]}})}

    monkeypatch.setattr("vanguard.client_sessions.handoff_preview", preview)
    path = tmp_path / "handoff.json"
    export_bundle("pi", "pi:example", tmp_path, path)
    assert "sk-abcdef" not in path.read_text(encoding="utf-8")
    assert inspect_bundle(path)["untrusted"]
    with pytest.raises(FileExistsError):
        export_bundle("pi", "pi:example", tmp_path, path)
    output = Terminal()
    result = import_bundle(path, "Continue", lambda _: pytest.fail("must not prepare"),
                           stdin=Terminal(), stdout=output, input_fn=lambda: "no")
    assert result["status"] == "cancelled"
    result = import_bundle(path, "Continue", lambda payload: {"prepared": True}, stdin=Terminal(), stdout=output,
                           input_fn=lambda: "IMPORT " + output.getvalue().split("Type ")[-1].split(" to ")[0][7:])
    assert result["started"] is False
    bundle = json.loads(path.read_text(encoding="utf-8"))
    bundle["payload"]["messages"][0]["text"] = "changed"
    path.write_text(json.dumps(bundle), encoding="utf-8")
    with pytest.raises(ValueError, match="checksum"):
        inspect_bundle(path)
