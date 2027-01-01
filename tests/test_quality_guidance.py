from xml.etree import ElementTree as ET

from vanguard.agents import messages_for
from vanguard.xml_safety import parse_xml


def task():
    return {"id": "edit", "title": "Edit", "prompt": "Implement", "role": "implementer",
            "paths": ["src/example.py"], "depends_on": [], "skills": [], "checks": []}


def test_quality_guidance_is_in_codex_handoff_only_when_enabled(tmp_path):
    from vanguard.quality_guidance import quality_guidance

    assert quality_guidance({"enabled": False}) is None
    settings = {"enabled": True, "mode": "new", "profiles": ["rust"],
                "architecture": {"warn_lines": 100, "max_lines": 200}}
    context = {"spec": "Deliver", "quality_gates": settings}
    message = messages_for(task(), tmp_path, context, backend="codex", xml_context=True)[1]["content"]
    root = parse_xml(message.encode())
    guidance = root.find("quality_gate_guidance")
    assert guidance is not None
    assert guidance.get("mode") == "new"
    assert [p.get("name") for p in guidance.findall("profiles/profile")] == ["rust"]
    assert guidance.find("architecture") is not None
    assert guidance.find("licenses") is None
    assert guidance.find("workflow/step[@id='report']") is not None
    plain = messages_for(task(), tmp_path, {"spec": "Deliver"}, backend="codex", xml_context=True)
    assert parse_xml(plain[1]["content"].encode()).find("quality_gate_guidance") is None


def test_guidance_for_other_backends_and_auto_profiles(tmp_path):
    from vanguard.quality_guidance import quality_guidance

    settings = {"enabled": True, "profiles": ["auto"],
                "licenses": {"locks": ["Cargo.lock"], "allow": ["MIT"]}}
    node = quality_guidance(settings)
    assert [p.get("name") for p in node.findall("profiles/profile")] == ["python", "rust", "typescript"]
    assert node.find("licenses") is not None
    assert node.find("architecture") is None
    messages = messages_for(task(), tmp_path, {"spec": "Deliver", "quality_gates": settings}, backend="hermes")
    assert "quality_gate_guidance" in messages[1]["content"]
    assert ET.fromstring(ET.tostring(node)).tag == "quality_gate_guidance"


def test_orchestrator_passes_guidance_to_worker(tmp_path):
    from vanguard.launcher import create_project
    from vanguard.runner import Orchestrator

    repo = create_project(tmp_path / "repo")
    plan = {"version": 1, "name": "guidance", "spec": "Create a module",
            "tasks": [{"id": "one", "title": "Create", "prompt": "Create",
                       "paths": ["a.py"], "checks": [["git", "diff", "--check"]]}],
            "integration_checks": [["git", "diff", "--check"]]}
    settings = {"gates": {"enabled": True, "profiles": [], "checks": [
        {"name": "ok", "format": "exit", "argv": ["{python}", "-c", "pass"]}]}}
    seen = []

    def worker(task, directory, context):
        message = messages_for(task, directory, context, backend="codex", xml_context=True)[1]["content"]
        seen.append(parse_xml(message.encode()).find("quality_gate_guidance") is not None)
        (directory / "a.py").write_text("value = 1\n", encoding="utf-8")
        return {"summary": "done"}

    result = Orchestrator(repo, plan, tmp_path / "run", worker, quality_settings=settings).execute()
    assert result["status"] == "complete"
    assert seen == [True]
