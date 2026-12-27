import os

import pytest

from vanguard.source_monitor import FeedParseError, SourceDefinition, parse_feed
from vanguard.skill_security import scan_skill


SOURCE = SourceDefinition("test", "https://example.com/feed", ("example.com",))


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16", "utf-16-le", "utf-16-be"])
def test_feed_rejects_dtd_in_every_encoding(encoding):
    payload = '<!DOCTYPE rss [<!ENTITY x "hello">]><rss><item><title>&x;</title></item></rss>'
    with pytest.raises(FeedParseError):
        parse_feed(payload.encode(encoding), SOURCE)


def test_feed_rejects_excessive_depth_even_when_no_items():
    with pytest.raises(FeedParseError):
        parse_feed(("<x>" * 80 + "</x>" * 80).encode(), SOURCE)


def test_oversized_skill_file_is_reported_without_reading_it_all(tmp_path, monkeypatch):
    skill = tmp_path / "sample"
    skill.mkdir()
    (skill / "SKILL.md").write_text("hello", encoding="utf-8")
    (skill / "large.txt").write_bytes(b"x" * 1000)
    from pathlib import Path
    original = Path.read_bytes

    def forbid_unbounded(path):
        if path.name == "large.txt":
            raise AssertionError("oversized file read without a limit")
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", forbid_unbounded)
    report = scan_skill(skill, max_file_bytes=20)
    assert any(f.category == "oversized-file" for f in report.findings)
def test_skill_with_preserved_modification_time_is_accepted(tmp_path):
    skill = tmp_path / "example"
    skill.mkdir()
    entry = skill / "SKILL.md"
    entry.write_text("A safe skill.", encoding="utf-8")
    os.utime(entry, (1600000000, 1600000000))
    assert scan_skill(skill).status == "pass"
