"""Optional, bounded public-web retrieval for research agents."""

import base64
import binascii
import gzip
import hashlib
import ipaddress
import json
import os
import platform
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit, urlunsplit

from . import paths

VERSION = "0.1.8"
RELEASE = f"https://github.com/context-dot-dev/blood-browser/releases/download/v{VERSION}/"
ASSETS = {
    ("Windows", "amd64"): ("blood-browser-windows-x64.exe",
                          "a557d211058331d17897813bd953c7cca36f8ec24d6a19f123c7b2a7d816cfb2"),
    ("Linux", "x86_64"): ("blood-browser-linux-x64.gz",
                          "3387e4360aa8b8c65b32d30868ee8b5fd9cc0062fe661a28373baec239100bad"),
    ("Linux", "aarch64"): ("blood-browser-linux-arm64.gz",
                           "6001d673771a602320518c2096dfe833d7bd57d167b1517fb70401ce743c62fc"),
    ("Darwin", "arm64"): ("blood-browser-macos-arm64.gz",
                          "f7d5fbff00c7bf94333ca883c0393712b4e626ecd4501d5724f11c459f234144"),
}
NOTICE_HASH = "2ef435368d05f715096a22e47b72403b9463c4f77eb0a943deffbf5bb77ee3f6"
MAX_BYTES = 2_000_000


def public_url(url):
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
        raise ValueError("Expected a public HTTP(S) URL without credentials")
    if p.port not in (None, 80, 443):
        raise ValueError("Only standard HTTP(S) ports are supported")
    host = p.hostname.lower().rstrip(".")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Private hosts are not supported")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        if not address.is_global:
            raise ValueError("Private addresses are not supported")
    return urlunsplit((p.scheme, p.netloc, p.path or "/", p.query, ""))


def _resolve_public(url):
    url = public_url(url)
    host = urlsplit(url).hostname
    addresses = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(row[4][0]).is_global for row in addresses):
        raise ValueError("Host resolves to a private or non-public address")
    return url


class PublicRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, _resolve_public(newurl))


def _http(url):
    url = _resolve_public(url)
    opener = urllib.request.build_opener(PublicRedirect())
    req = urllib.request.Request(url, headers={"User-Agent": "VanguardResearch/1.0"})
    with opener.open(req, timeout=30) as response:
        body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise ValueError("Response exceeds the 2 MB limit")
        return body.decode(response.headers.get_content_charset() or "utf-8", errors="replace")


def binary_path(repo, scope=None):
    name = "blood-browser.exe" if os.name == "nt" else "blood-browser"
    project = Path(repo).resolve() / ".vanguard/tools/blood-browser" / VERSION / name
    user = paths.data_root() / "tools/blood-browser" / VERSION / name
    if scope == "project":
        return project
    if scope == "user":
        return user
    if scope is not None:
        raise ValueError("Install scope must be project or user")
    return project if project.is_file() or not user.is_file() else user


def resolve_backend(repo, backend="auto"):
    if backend == "auto":
        return "blood" if binary_path(repo).is_file() else "http"
    if backend not in ("blood", "edge", "http"):
        raise ValueError("Unknown web backend")
    return backend


def edge_core(repo):
    repo = Path(repo).resolve()
    candidates = (
        repo / ".vanguard/tools/research-browser/node_modules/playwright-core",
        repo / "integrations/fast-browser/node_modules/playwright-core",
        paths.install_root() / "integrations/fast-browser/node_modules/playwright-core",
    )
    return next((path for path in candidates if path.is_dir()), candidates[0])


@lru_cache(maxsize=16)
def _file_sha256(path, size, modified_ns):
    # Size and modification time invalidate the cache when the executable changes.
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


@lru_cache(maxsize=8)
def _gzip_sha256(path, size, modified_ns):
    with gzip.open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def verified_binary(repo):
    binary = binary_path(repo)
    if not binary.is_file():
        raise ValueError("Blood Browser is absent. Run research web --repo <project> install")
    asset = ASSETS.get((platform.system(), platform.machine().lower()))
    if not asset:
        raise ValueError("No pinned Blood Browser release for this platform")
    expected = asset[1]
    if asset[0].endswith(".gz"):
        archive = binary.parent / asset[0]
        if not archive.is_file():
            raise ValueError("Blood Browser release archive is absent. Reinstall the pinned release")
        stat = archive.stat()
        if _file_sha256(str(archive), stat.st_size, stat.st_mtime_ns) != expected:
            raise ValueError("Blood Browser checksum mismatch. Reinstall the pinned release")
        expected = _gzip_sha256(str(archive), stat.st_size, stat.st_mtime_ns)
    stat = binary.stat()
    if _file_sha256(str(binary), stat.st_size, stat.st_mtime_ns) != expected:
        raise ValueError("Blood Browser checksum mismatch. Reinstall the pinned release")
    return binary


def install(repo, scope="project"):
    if not Path(repo).resolve().is_dir():
        raise ValueError("Project directory does not exist")
    key = (platform.system(), platform.machine().lower())
    if key not in ASSETS:
        raise ValueError(f"No pinned Blood Browser release for {key}")
    asset, checksum = ASSETS[key]
    target = binary_path(repo, scope)
    target.parent.mkdir(parents=True, exist_ok=True)

    def download(name, expected):
        # Reuse an already verified local release when installing for the current user.
        local = binary_path(repo, "project")
        candidate = local if name == asset and not asset.endswith(".gz") else local.parent / "NOTICES.txt"
        if (scope == "user" and candidate.is_file()
                and (name == "NOTICES.txt" or (name == asset and not asset.endswith(".gz")))):
            data = candidate.read_bytes()
            if hashlib.sha256(data).hexdigest() == expected:
                return data
        req = urllib.request.Request(RELEASE + name, headers={"User-Agent": "VanguardResearch/1.0"})
        with urllib.request.urlopen(req, timeout=180) as response:
            data = response.read(80_000_001)
        if len(data) > 80_000_000 or hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Checksum mismatch or oversized release asset: {name}")
        return data

    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        data = download(asset, checksum)
        archive = data if asset.endswith(".gz") else None
        if asset.endswith(".gz"):
            data = gzip.decompress(data)
        staged = Path(temp) / target.name
        staged.write_bytes(data)
        if os.name != "nt":
            staged.chmod(0o755)
        version = subprocess.run([str(staged), "--version"], capture_output=True, text=True, timeout=20)
        if version.returncode or f"blood-browser {VERSION}" not in version.stdout:
            raise ValueError("Blood Browser version check failed")
        notice = download("NOTICES.txt", NOTICE_HASH)
        os.replace(staged, target)
        if archive is not None:
            (target.parent / asset).write_bytes(archive)
        (target.parent / "NOTICES.txt").write_bytes(notice)
    return {"backend": "blood", "version": VERSION, "scope": scope, "path": str(target)}


class SearchResults(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.results = []
        self.href = None
        self.title = []
        self.in_heading = False
        self.wiki_heading = False
        self.bing_heading = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if tag == "div" and "mw-search-result-heading" in classes:
            self.wiki_heading = True
        if tag == "h2":
            self.bing_heading = True
        if tag == "a":
            self.href = attrs.get("href")
            self.title = []
            if (self.wiki_heading or self.bing_heading
                    or {"result__a", "result-link"}.intersection(classes)):
                self.in_heading = True
        elif tag == "h3" and self.href:
            self.in_heading = True

    def handle_data(self, data):
        if self.in_heading:
            self.title.append(data)

    def handle_endtag(self, tag):
        if tag == "h2":
            self.bing_heading = False
        if tag != "a":
            return
        if self.href and self.in_heading:
            href = urljoin(self.base, self.href)
            parsed = urlsplit(href)
            if parsed.path == "/url":
                href = (parse_qs(parsed.query).get("q") or parse_qs(parsed.query).get("url") or [""])[0]
            elif parsed.path == "/l/":
                href = (parse_qs(parsed.query).get("uddg") or [""])[0]
            elif parsed.hostname in ("www.bing.com", "bing.com") and parsed.path == "/ck/a":
                encoded = (parse_qs(parsed.query).get("u") or [""])[0]
                try:
                    value = encoded[2:] if encoded.startswith("a1") else ""
                    href = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)).decode("utf-8")
                except (ValueError, UnicodeError, binascii.Error):
                    href = ""
            try:
                href = public_url(href)
                title = " ".join("".join(self.title).split())
                if title and not any(r["url"] == href for r in self.results):
                    self.results.append({"title": title, "url": href})
            except ValueError:
                pass
        self.href, self.title, self.in_heading = None, [], False
        self.wiki_heading = False


def parse_search_results(html, limit=10, base="https://www.bing.com/"):
    parser = SearchResults(base)
    parser.feed(html)
    return parser.results[:limit]


class PageText(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.parts = []
        self.links = []
        self.hidden = 0
        self.in_title = False
        self.title = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style", "noscript", "template"):
            self.hidden += 1
        if tag == "title":
            self.in_title = True
        if tag == "a" and attrs.get("href") and not self.hidden:
            try:
                link = public_url(urljoin(self.base, attrs["href"]))
                if link not in self.links and len(self.links) < 100:
                    self.links.append(link)
            except ValueError:
                pass

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "template") and self.hidden:
            self.hidden -= 1
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data.strip())
            if self.in_title:
                self.title.append(data.strip())


def read_page(repo, url, backend="auto", raw=False):
    backend = resolve_backend(repo, backend)
    url = _resolve_public(url)
    if backend == "http":
        content = _http(url)
    elif backend == "blood":
        binary = verified_binary(repo)
        result = subprocess.run([str(binary), "html", url], capture_output=True, timeout=60)
        if result.returncode:
            raise ValueError("Blood Browser failed: " + result.stderr.decode("utf-8", "replace")[:400])
        content = result.stdout.decode("utf-8", "replace")
    elif backend == "edge":
        core = edge_core(repo)
        script = paths.package_assets() / "research-edge.cjs"
        if not core.is_dir():
            raise ValueError("Playwright core is absent; install the optional Fast Browser dependencies")
        result = subprocess.run(["node", str(script), str(core), url], capture_output=True, timeout=75)
        if result.returncode:
            raise ValueError("Edge browser failed: " + result.stderr.decode("utf-8", "replace")[:400])
        content = result.stdout.decode("utf-8", "replace")
    else:
        raise ValueError("Unknown web backend")
    if raw:
        return {"url": url, "backend": backend, "content": content[:MAX_BYTES],
                "truncated": len(content) > MAX_BYTES}
    if urlsplit(url).path.lower().endswith((".xml", ".rss", ".atom")) or content.lstrip().startswith("<?xml"):
        return {"url": url, "backend": backend, "text": content[:50000], "links": [],
                "truncated": len(content) > 50000}
    parser = PageText(url)
    parser.feed(content)
    text = "\n".join(parser.parts)
    return {"url": url, "backend": backend, "title": " ".join(parser.title), "text": text[:50000],
            "links": parser.links, "truncated": len(text) > 50000 or len(content) > MAX_BYTES}


def compact_page(page, max_chars=12000, max_links=40):
    if not 1 <= max_chars <= 50000:
        raise ValueError("Text limit must be between 1 and 50000")
    if "text" not in page:
        return page
    result = dict(page)
    result["truncated"] = page["truncated"] or len(page["text"]) > max_chars
    result["text"] = page["text"][:max_chars]
    result["links"] = page["links"][:max_links]
    return result


def compact_crawl(result, total_chars=24000):
    budget = max(1, total_chars // max(1, len(result["pages"])))
    return {**result, "pages": [compact_page(page, budget, 10) for page in result["pages"]]}


def crawl(repo, urls, backend="auto", limit=10, depth=0):
    if not urls or len(urls) > 30 or not 1 <= limit <= 30 or not 0 <= depth <= 2:
        raise ValueError("Provide 1–30 URLs, limit 1–30 and depth 0–2")
    backend = resolve_backend(repo, backend)
    seeds = [public_url(url) for url in urls]
    hosts = {urlsplit(url).hostname for url in seeds}
    queue = deque((url, 0) for url in seeds)
    seen, pages, last_request = set(), [], {}
    workers = 4 if backend == "http" else 2
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while queue and len(pages) < limit:
            batch, batch_hosts = [], set()
            for _ in range(len(queue)):
                url, level = queue.popleft()
                if url in seen:
                    continue
                host = urlsplit(url).hostname
                if host in batch_hosts or len(batch) >= min(workers, limit - len(pages)):
                    queue.append((url, level))
                    continue
                seen.add(url)
                batch_hosts.add(host)
                batch.append((url, level, host))
            if not batch:
                break
            delay = max(1 - (time.monotonic() - last_request.get(host, 0)) for host in batch_hosts)
            if delay > 0:
                time.sleep(delay)
            started = time.monotonic()
            for host in batch_hosts:
                last_request[host] = started
            futures = [pool.submit(read_page, repo, url, backend) for url, _, _ in batch]
            for (url, level, _), future in zip(batch, futures, strict=True):
                try:
                    page = future.result()
                    pages.append(page)
                    if level < depth:
                        queue.extend((link, level + 1) for link in page["links"]
                                     if urlsplit(link).hostname in hosts and link not in seen)
                except (OSError, ValueError, subprocess.SubprocessError) as exc:
                    pages.append({"url": url, "backend": backend, "error": str(exc)})
    return {"pages": pages, "limit": limit, "depth": depth}


def doctor(repo):
    binary = binary_path(repo)
    core = edge_core(repo)
    node = shutil.which("node")
    edge = next((path for name in ("msedge", "microsoft-edge", "microsoft-edge-stable")
                 if (path := shutil.which(name))), None)
    if not edge and os.name == "nt":
        for root in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                     os.environ.get("LOCALAPPDATA")):
            candidate = Path(root) / "Microsoft/Edge/Application/msedge.exe" if root else None
            if candidate and candidate.is_file():
                edge = str(candidate)
                break
    if not edge and platform.system() == "Darwin":
        candidate = Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")
        if candidate.is_file():
            edge = str(candidate)
    return {"default_backend": resolve_backend(repo),
            "blood": {"installed": binary.is_file(), "version": VERSION, "path": str(binary)},
            "edge": {"playwright_core_present": core.is_dir(), "node": node, "executable": edge,
                     "ready": bool(core.is_dir() and node and edge)}, "http": {"available": True}}


def search(repo, query, backend="auto", provider="web", limit=10):
    if not query.strip() or not 1 <= limit <= 30:
        raise ValueError("Provide a query and a limit between 1 and 30")
    if provider == "openalex":
        if backend not in ("auto", "http"):
            raise ValueError("OpenAlex uses the HTTP backend")
        url = "https://api.openalex.org/works?" + urlencode({"search": query, "per-page": limit})
        data = json.loads(_http(url))
        return [{"title": row.get("display_name") or "", "url": row.get("doi") or row["id"],
                 "search_provider": "openalex", "backend": "http"}
                for row in data.get("results", [])]
    if provider == "crossref":
        if backend not in ("auto", "http"):
            raise ValueError("Crossref uses the HTTP backend")
        url = "https://api.crossref.org/works?" + urlencode({"query": query, "rows": limit})
        data = json.loads(_http(url))
        return [{"title": (row.get("title") or [""])[0], "url": row["URL"],
                 "search_provider": "crossref", "backend": "http"}
                for row in data["message"]["items"] if row.get("URL")]
    backend = resolve_backend(repo, backend)
    sources = {
        "bing": ("https://www.bing.com/", "search?" + urlencode({"q": query, "count": limit})),
        "duckduckgo": ("https://lite.duckduckgo.com/", "lite/?" + urlencode({"q": query})),
        "wikipedia": ("https://en.wikipedia.org/", "w/index.php?" + urlencode(
            {"title": "Special:Search", "search": query, "fulltext": 1})),
    }
    candidates = ("bing", "duckduckgo") if provider == "web" else (provider,)
    failures = []
    for candidate in candidates:
        if candidate not in sources:
            raise ValueError("Unknown search provider")
        base, path = sources[candidate]
        try:
            results = parse_search_results(read_page(repo, base + path, backend, raw=True)["content"], limit, base)
            if results:
                return [{**result, "search_provider": candidate, "backend": backend} for result in results]
            failures.append(f"{candidate}: no parseable results")
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            failures.append(f"{candidate}: {exc}")
    raise ValueError("Search failed. " + "; ".join(failures))
