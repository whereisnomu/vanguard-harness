from xml.etree import ElementTree as ET

import pytest

from vanguard.agents import messages_for
from vanguard.ui_context import ui_context_xml


def test_ui_context_is_escaped_and_passed_to_worker(tmp_path):
    task = {"id": "invoice", "ui_context": {
        "primary_task": "Find <overdue> invoices",
        "verification": ["Use keyboard", "Check narrow screen"],
    }}
    root = ET.fromstring(ui_context_xml(task["ui_context"]))
    assert root.findtext("primary_task") == "Find <overdue> invoices"
    assert [item.text for item in root.findall("verification/item")] == [
        "Use keyboard", "Check narrow screen",
    ]
    messages = messages_for(task, tmp_path, {"spec": "Improve invoices"}, backend="local")
    assert "UI handoff context:" in messages[1]["content"]
    assert "Find &lt;overdue&gt; invoices" in messages[1]["content"]


def test_ui_context_rejects_nontext_values():
    with pytest.raises(ValueError, match="primary_task"):
        ui_context_xml({"primary_task": 42})
