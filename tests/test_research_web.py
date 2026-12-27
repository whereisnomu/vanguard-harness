from types import SimpleNamespace

import pytest

from vanguard import research_web
from vanguard.research_web import parse_search_results, public_url


def test_search_results_decode_redirects_and_deduplicate():
    html = ('<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fa">'
            'Example <b>title</b></a><a class="result__a" href="https://example.org/a">Again</a>')
    assert parse_search_results(html, limit=5) == [{"title": "Example title", "url": "https://example.org/a"}]


@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://127.0.0.1/", "http://169.254.169.254/",
                                 "http://user:pass@example.org/"])
def test_rejects_nonpublic_or_credential_urls(url):
    with pytest.raises(ValueError):
        public_url(url)


def test_lite_search_results_are_supported():
    html = '<a class="result-link" href="https://example.org/">A result</a>'
    assert parse_search_results(html) == [{"title": "A result", "url": "https://example.org/"}]


def test_wikipedia_search_results_resolve_relative_links():
    html = ('<div class="mw-search-result-heading"><a href="/wiki/Example">'
            '<span>Example</span> page</a></div>')
    assert parse_search_results(html, base="https://en.wikipedia.org/") == [
        {"title": "Example page", "url": "https://en.wikipedia.org/wiki/Example"}]


def test_bing_search_decodes_result_redirect():
    html = ('<h2><a href="https://www.bing.com/ck/a?u=a1aHR0cHM6Ly9leGFtcGxlLm9yZy8">'
            'Example</a></h2>')
    assert parse_search_results(html) == [{"title": "Example", "url": "https://example.org/"}]


def test_web_search_reports_provider_after_fallback(monkeypatch):
    def read(repo, url, backend, raw):
        if "bing.com" in url:
            raise OSError("timeout")
        return {"content": '<a class="result-link" href="https://example.org/">Example</a>'}

    monkeypatch.setattr(research_web, "read_page", read)
    assert research_web.search(".", "example") == [
        {"title": "Example", "url": "https://example.org/", "search_provider": "duckduckgo",
         "backend": research_web.resolve_backend(".", "auto")}]


def test_page_text_excludes_scripts_and_resolves_links():
    page = research_web.PageText("https://example.org/start")
    page.feed('<title>Title</title><script>secret()</script><p>Hello</p>'
              '<a href="/next">Next</a><a href="file:///tmp/x">Bad</a>')
    assert page.title == ["Title"]
    assert "secret()" not in page.parts
    assert page.links == ["https://example.org/next"]


def test_crawl_respects_host_depth_limit_and_deduplication(monkeypatch):
    seen = []

    def read(repo, url, backend):
        seen.append(url)
        return {"url": url, "text": "page", "links": [
            "https://example.org/next", "https://elsewhere.org/", "https://example.org/next"]}

    monkeypatch.setattr(research_web, "read_page", read)
    monkeypatch.setattr(research_web.time, "sleep", lambda _: None)
    result = research_web.crawl(".", ["https://example.org/"], limit=5, depth=1)
    assert seen == ["https://example.org/", "https://example.org/next"]
    assert len(result["pages"]) == 2


def test_crawl_keeps_other_sources_when_one_fails(monkeypatch):
    def read(repo, url, backend):
        if url.endswith("/bad"):
            raise OSError("offline")
        return {"url": url, "text": "ok", "links": []}

    monkeypatch.setattr(research_web, "read_page", read)
    monkeypatch.setattr(research_web.time, "sleep", lambda _: None)
    result = research_web.crawl(".", ["https://example.org/bad", "https://other.org/"], limit=2)
    assert result["pages"][0]["error"] == "offline"
    assert result["pages"][1]["text"] == "ok"


@pytest.mark.parametrize("limit,depth", [(0, 0), (31, 0), (1, -1), (1, 3)])
def test_crawl_rejects_unbounded_requests(limit, depth):
    with pytest.raises(ValueError):
        research_web.crawl(".", ["https://example.org/"], limit=limit, depth=depth)


def test_blood_is_optional_and_missing_install_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(research_web, "_resolve_public", public_url)
    monkeypatch.setattr(research_web.paths, "data_root", lambda: tmp_path / "user-data")
    assert not research_web.doctor(tmp_path)["blood"]["installed"]
    with pytest.raises(ValueError, match="Blood Browser is absent"):
        research_web.read_page(tmp_path, "https://example.org/", "blood")


def test_user_install_is_available_to_other_projects(tmp_path, monkeypatch):
    monkeypatch.setattr(research_web.paths, "data_root", lambda: tmp_path / "user-data")
    user_binary = research_web.binary_path(tmp_path, "user")
    user_binary.parent.mkdir(parents=True)
    user_binary.write_bytes(b"test")
    other_project = tmp_path / "other"
    assert research_web.binary_path(other_project) == user_binary
    project_binary = research_web.binary_path(other_project, "project")
    project_binary.parent.mkdir(parents=True)
    project_binary.write_bytes(b"project")
    assert research_web.binary_path(other_project) == project_binary


def test_rejects_modified_uncompressed_release(tmp_path, monkeypatch):
    monkeypatch.setattr(research_web.paths, "data_root", lambda: tmp_path / "user-data")
    monkeypatch.setattr(research_web.platform, "system", lambda: "Windows")
    monkeypatch.setattr(research_web.platform, "machine", lambda: "AMD64")
    binary = research_web.binary_path(tmp_path, "project")
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"modified")
    with pytest.raises(ValueError, match="checksum mismatch"):
        research_web.verified_binary(tmp_path)


def test_auto_backend_prefers_installed_blood_and_falls_back_to_http(tmp_path, monkeypatch):
    monkeypatch.setattr(research_web.paths, "data_root", lambda: tmp_path / "user-data")
    assert research_web.resolve_backend(tmp_path, "auto") == "http"
    binary = research_web.binary_path(tmp_path, "user")
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"installed")
    assert research_web.resolve_backend(tmp_path, "auto") == "blood"
    assert research_web.resolve_backend(tmp_path, "http") == "http"
    assert research_web.resolve_backend(tmp_path, "edge") == "edge"


def test_default_read_uses_blood_and_reports_actual_backend(tmp_path, monkeypatch):
    monkeypatch.setattr(research_web.paths, "data_root", lambda: tmp_path / "user-data")
    binary = research_web.binary_path(tmp_path, "user")
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"installed")
    monkeypatch.setattr(research_web, "_resolve_public", public_url)
    monkeypatch.setattr(research_web, "verified_binary", lambda repo: binary)
    monkeypatch.setattr(research_web.subprocess, "run",
                        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=b"<p>Blood</p>"))
    page = research_web.read_page(tmp_path, "https://example.org/")
    assert page["backend"] == "blood"
    assert page["text"] == "Blood"


def test_default_read_uses_http_when_blood_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(research_web.paths, "data_root", lambda: tmp_path / "user-data")
    monkeypatch.setattr(research_web, "_resolve_public", public_url)
    monkeypatch.setattr(research_web, "_http", lambda url: "<p>HTTP</p>")
    page = research_web.read_page(tmp_path, "https://example.org/")
    assert page["backend"] == "http"
    assert page["text"] == "HTTP"


def test_auto_does_not_hide_blood_verification_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(research_web.paths, "data_root", lambda: tmp_path / "user-data")
    binary = research_web.binary_path(tmp_path, "user")
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"modified")
    monkeypatch.setattr(research_web, "_resolve_public", public_url)
    monkeypatch.setattr(research_web, "_http", lambda url: pytest.fail("Unexpected HTTP fallback"))

    def reject(repo):
        raise ValueError("checksum mismatch")

    monkeypatch.setattr(research_web, "verified_binary", reject)
    with pytest.raises(ValueError, match="checksum mismatch"):
        research_web.read_page(tmp_path, "https://example.org/")


@pytest.mark.parametrize("arguments", [
    ["search", "--query", "example"], ["read", "--url", "https://example.org/"],
    ["crawl", "--url", "https://example.org/"],
])
def test_cli_web_defaults_to_auto(arguments):
    from vanguard.cli import parser

    args = parser().parse_args(["research", "web", *arguments])
    assert args.backend == "auto"
