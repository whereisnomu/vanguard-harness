import json
from pathlib import Path

from vanguard.cli import main
from vanguard.launcher import create_project


def test_research_init_creates_a_git_versioned_durable_workspace(tmp_path):
    repo = create_project(tmp_path / "project")

    assert main(["research", "init", "--repo", str(repo), "--slug", "safe-agents",
                 "--question", "How should long-running agents be isolated?"]) == 0
    workspace = repo / "research" / "safe-agents"
    assert (workspace / "charter.md").is_file()
    assert (workspace / "protocol.md").is_file()
    assert '"source_type"' in (workspace / "protocol.md").read_text(encoding="utf-8")
    protocol = (workspace / "protocol.md").read_text(encoding="utf-8")
    assert "parent query" in protocol
    assert "bounded concurrency" in protocol
    assert (workspace / "state.json").is_file()
    assert (workspace / "events.jsonl").is_file()
    assert (workspace / "sources.jsonl").read_text(encoding="utf-8") == ""
    assert (workspace / "claims.jsonl").read_text(encoding="utf-8") == ""
    state = json.loads((workspace / "state.json").read_text(encoding="utf-8"))
    assert state["phase"] == "chartered"
    assert state["question"] == "How should long-running agents be isolated?"


def test_research_init_preserves_uncommitted_project_work(tmp_path, capsys):
    repo = create_project(tmp_path / "project")
    user_work = repo / "README.md"
    user_work.write_text("Existing user changes stay in place.\n", encoding="utf-8")

    assert main(["research", "init", "--repo", str(repo), "--slug", "active-study",
                 "--question", "How does checkpointing work?"]) == 0
    capsys.readouterr()

    assert user_work.read_text(encoding="utf-8") == "Existing user changes stay in place.\n"
    assert (repo / "research" / "active-study" / "state.json").is_file()


def test_research_init_failure_does_not_leave_a_partial_workspace(tmp_path, capsys, monkeypatch):
    import vanguard.research as research

    repo = create_project(tmp_path / "project")
    original_write = research.write_bytes

    def fail_mid_scaffold(path, content):
        if Path(path).name == "protocol.md":
            raise OSError("simulated disk write failure")
        return original_write(path, content)

    monkeypatch.setattr(research, "write_bytes", fail_mid_scaffold)
    assert main(["research", "init", "--repo", str(repo), "--slug", "interrupted-study",
                 "--question", "Can a partial scaffold be recovered safely?"]) == 1
    capsys.readouterr()
    assert not (repo / "research" / "interrupted-study").exists()
    assert list((repo / "research").iterdir()) == []


def test_research_checkpoint_survives_a_new_cli_invocation(tmp_path, capsys):
    repo = create_project(tmp_path / "project")
    assert main(["research", "init", "--repo", str(repo), "--slug", "safe-agents",
                 "--question", "How should long-running agents be isolated?"]) == 0
    capsys.readouterr()
    workspace = repo / "research" / "safe-agents"

    assert main(["research", "checkpoint", "--workspace", str(workspace), "--done", "Reviewed sandbox models.",
                 "--next-action", "Compare network isolation options.", "--phase", "searching",
                 "--open-question", "Which sandbox works on Windows?"]) == 0
    saved = json.loads(capsys.readouterr().out)
    fresh_status = main(["research", "status", "--workspace", str(workspace)])

    assert fresh_status == 0
    status = json.loads(capsys.readouterr().out)
    assert saved["phase"] == "searching"
    assert status["done"] == ["Reviewed sandbox models."]
    assert status["next_action"] == "Compare network isolation options."
    assert status["open_questions"] == ["Which sandbox works on Windows?"]
    events = [json.loads(line) for line in (workspace / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [event["event"] for event in events] == ["research_initialized", "checkpoint"]


def test_research_checkpoints_preserve_cumulative_done_history(tmp_path, capsys):
    repo = create_project(tmp_path / "project")
    assert main(["research", "init", "--repo", str(repo), "--slug", "history",
                 "--question", "How should research progress survive context rollover?"]) == 0
    capsys.readouterr()
    workspace = repo / "research" / "history"

    assert main(["research", "checkpoint", "--workspace", str(workspace),
                 "--done", "Scoped the question.", "--next-action", "Collect sources.",
                 "--phase", "searching"]) == 0
    capsys.readouterr()
    assert main(["research", "checkpoint", "--workspace", str(workspace),
                 "--done", "Validated the first source batch.", "--next-action", "Compare claims.",
                 "--phase", "extracting"]) == 0
    status = json.loads(capsys.readouterr().out)

    assert status["done"] == ["Scoped the question.", "Validated the first source batch."]
    events = [json.loads(line) for line in (workspace / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [event["done"] for event in events[1:]] == [
        ["Scoped the question."],
        ["Scoped the question.", "Validated the first source batch."],
    ]


def test_research_validate_checks_claim_evidence_against_registered_sources(tmp_path, capsys):
    repo = create_project(tmp_path / "project")
    assert main(["research", "init", "--repo", str(repo), "--slug", "source-audit",
                 "--question", "Which claims are supported?"]) == 0
    capsys.readouterr()
    workspace = repo / "research" / "source-audit"
    source = {"id": "S-001", "title": "System description", "url": "https://example.org/system",
              "publisher": "Example Institute", "source_type": "primary", "publication_date": "2026-01-01",
              "accessed_at": "2026-11-27", "trust_level": "high"}
    claim = {"id": "C-001", "text": "The system stores workflow history.", "assessment": "supported",
             "confidence": "high", "evidence": [{"source_id": "S-001", "relation": "supports",
                                                   "locator": "Section 3"}]}
    (workspace / "sources.jsonl").write_text(json.dumps(source) + "\n", encoding="utf-8")
    (workspace / "claims.jsonl").write_text(json.dumps(claim) + "\n", encoding="utf-8")

    assert main(["research", "validate", "--workspace", str(workspace)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["valid"] is True
    assert (result["sources"], result["claims"]) == (1, 1)

    claim["evidence"][0]["source_id"] = "S-999"
    (workspace / "claims.jsonl").write_text(json.dumps(claim) + "\n", encoding="utf-8")
    assert main(["research", "validate", "--workspace", str(workspace)]) == 1
    assert "unknown source ID" in capsys.readouterr().err

    claim["evidence"][0]["source_id"] = {"invalid": "id"}
    (workspace / "claims.jsonl").write_text(json.dumps(claim) + "\n", encoding="utf-8")
    assert main(["research", "validate", "--workspace", str(workspace)]) == 1
    assert "unknown source ID" in capsys.readouterr().err


def test_research_kb_init_creates_a_separate_git_repository_without_overwriting(tmp_path):
    kb = tmp_path / "shared-knowledge"

    assert main(["research", "kb-init", "--path", str(kb)]) == 0

    assert (kb / ".git").is_dir()
    assert (kb / "VANGUARD_KNOWLEDGE_BASE.md").is_file()
    assert (kb / "topics").is_dir()
    assert (kb / "proposals").is_dir()
    assert main(["research", "kb-init", "--path", str(kb)]) == 0
    (kb / "user-note.md").write_text("preserve", encoding="utf-8")
    assert main(["research", "kb-init", "--path", str(kb)]) == 0
    assert (kb / "user-note.md").read_text(encoding="utf-8") == "preserve"


def test_research_propose_kb_creates_review_draft_without_publishing(tmp_path, capsys):
    repo = create_project(tmp_path / "project")
    kb = tmp_path / "shared-knowledge"
    assert main(["research", "kb-init", "--path", str(kb)]) == 0
    capsys.readouterr()
    assert main(["research", "init", "--repo", str(repo), "--slug", "safe-agents",
                 "--question", "How should long-running agents be isolated?"]) == 0
    capsys.readouterr()
    workspace = repo / "research" / "safe-agents"
    source = {"id": "S-001", "title": "Sandbox guidance", "url": "https://example.org/sandbox",
              "publisher": "Example Institute", "source_type": "official", "publication_date": "2026-01-01",
              "accessed_at": "2026-11-27", "trust_level": "high"}
    claim = {"id": "C-001", "text": "Worktree does not isolate the operating system.", "assessment": "supported",
             "confidence": "high", "evidence": [{"source_id": "S-001", "relation": "supports",
                                                   "locator": "Security section"}]}
    (workspace / "sources.jsonl").write_text(json.dumps(source) + "\n", encoding="utf-8")
    (workspace / "claims.jsonl").write_text(json.dumps(claim) + "\n", encoding="utf-8")
    (workspace / "synthesis.md").write_text("The claim [C-001] follows from [S-001].\n", encoding="utf-8")
    assert main(["research", "checkpoint", "--workspace", str(workspace), "--done", "Reviewed the evidence.",
                 "--next-action", "Prepare the reviewed draft.", "--phase", "review"]) == 0
    capsys.readouterr()

    assert main(["research", "propose-kb", "--workspace", str(workspace), "--kb-root", str(kb)]) == 0
    result = json.loads(capsys.readouterr().out)
    proposal = kb / "proposals" / "project--safe-agents.md"
    assert Path(result["proposal"]) == proposal
    assert result["status"] == "needs-human-review"
    text = proposal.read_text(encoding="utf-8")
    assert "Needs human review" in text
    assert "https://example.org/sandbox" in text
    assert "## Approval" in text
    assert "# Approved knowledge" in (kb / "topics" / "README.md").read_text(encoding="utf-8")
    assert main(["research", "propose-kb", "--workspace", str(workspace), "--kb-root", str(kb)]) == 1
    assert "already exists" in capsys.readouterr().err
