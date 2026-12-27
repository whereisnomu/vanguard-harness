import asyncio
import json

from vanguard.mcp_server import VanguardMCPService, create_server
from vanguard.requirements_formalizer import formalize


def test_workflow_catalog_points_to_available_tools():
    async def check():
        server = create_server()
        names = {tool.name for tool in await server.list_tools()}
        assert {"vanguard_workflows", "vanguard_build_prepare", "vanguard_formalize",
                "vanguard_document_render", "vanguard_research_init", "vanguard_analyze_project"} <= names
        result = await server.call_tool("vanguard_workflows", {})
        catalog = json.loads(result[0][0].text)
        assert {"build", "research", "ai-analyzer", "documents", "orchestrator"} <= catalog.keys()
        for workflow in catalog.values():
            assert set(workflow.get("tools", [])) <= names

    asyncio.run(check())


def test_document_tool_renders_only_inside_selected_project(tmp_path):
    async def check():
        project = tmp_path / "project"
        project.mkdir()
        (project / "input.json").write_text(json.dumps({"title": "Report", "blocks": [{"text": "Hello"}]}),
                                            encoding="utf-8")
        server = create_server()
        args = {"repo_path": str(project), "input_path": "input.json", "output_stem": "report", "formats": ["md"]}
        result = await server.call_tool("vanguard_document_render", args)
        assert json.loads(result[0][0].text)["md"] == str(project / "report.md")
        assert (project / "report.md").is_file()
        args["output_stem"] = "../outside"
        error = await server.call_tool("vanguard_document_render", args)
        assert "error" in json.loads(error[0][0].text)
        assert not (tmp_path / "outside.md").exists()
        args["output_stem"] = "."
        error = await server.call_tool("vanguard_document_render", args)
        assert "error" in json.loads(error[0][0].text)
        assert not (tmp_path / "project.md").exists()

    asyncio.run(check())


def test_formalize_preview_and_build_use_the_standard_intake(monkeypatch):
    import vanguard.mcp_server as mcp_server

    calls = []
    service = VanguardMCPService()
    monkeypatch.setattr(mcp_server, "mcp_client_identity", lambda ctx: {"client": "codex"})

    def prepare(*args):
        calls.append(args)
        return {"status": "awaiting_requirements", "intake_id": "abc"}

    monkeypatch.setattr(service, "prepare_task", prepare)

    async def check():
        server = create_server(service)
        request = "Добавь экспорт CSV и проверь тесты"
        preview = await server.call_tool("vanguard_formalize", {"request": request})
        assert json.loads(preview[0][0].text) == formalize(request)
        result = await server.call_tool("vanguard_build_prepare", {
            "repo_path": ".", "request": request, "profile": "codex",
        })
        assert json.loads(result[0][0].text)["status"] == "awaiting_requirements"
        assert calls == [(".", request, "codex", {"client": "codex"}, None, None, None, "write", None)]

    asyncio.run(check())
