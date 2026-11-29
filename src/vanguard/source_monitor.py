"""Bounded, provenance-preserving parsing for allowlisted research feeds."""

from __future__ import annotations

import hashlib
import html
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping
from urllib.parse import urlsplit
from xml.etree import ElementTree


class FeedParseError(ValueError):
    """The source payload cannot be safely parsed within the monitor limits."""


@dataclass(frozen=True)
class SourceDefinition:
    """A source whose transport endpoint is explicitly trusted by the controller."""

    source_id: str
    url: str
    allowed_hosts: tuple[str, ...]


@dataclass(frozen=True)
class FeedItem:
    """Untrusted source data with enough provenance for a review proposal."""

    source_id: str
    source_url: str
    item_id: str
    title: str
    url: str
    author: str
    published_at: str
    summary: str
    content_hash: str


@dataclass(frozen=True)
class MonitorResult:
    status: str
    items: tuple[FeedItem, ...]
    state: dict[str, Any]
    review_required: bool
    trusted_promotion: bool


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child(node: ElementTree.Element, name: str) -> ElementTree.Element | None:
    for child in node:
        if _local_name(child.tag) == name:
            return child
    return None


def _text(node: ElementTree.Element | None) -> str:
    if node is None:
        return ""
    value = " ".join(part.strip() for part in node.itertext() if part.strip())
    return html.unescape(re.sub(r"\s+", " ", value)).strip()


def _first_text(node: ElementTree.Element, names: tuple[str, ...], limit: int) -> str:
    for name in names:
        value = _text(_child(node, name))
        if value:
            return value[:limit]
    return ""


def _link(node: ElementTree.Element, limit: int) -> str:
    for child in node:
        if _local_name(child.tag) != "link":
            continue
        href = child.attrib.get("href", "").strip()
        value = href or _text(child)
        if value:
            return value[:limit]
    return ""


def _author(node: ElementTree.Element, limit: int) -> str:
    author = _child(node, "author")
    nested = _text(_child(author, "name")) if author is not None else ""
    return (nested or _first_text(node, ("author", "creator"), limit))[:limit]


def _item_hash(values: Mapping[str, str]) -> str:
    encoded = json.dumps(dict(values), ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _validate_source(source: SourceDefinition) -> None:
    parsed = urlsplit(source.url)
    host = parsed.hostname.lower() if parsed.hostname else ""
    allowed = {item.lower() for item in source.allowed_hosts}
    if parsed.scheme not in ("http", "https") or not host or parsed.username or parsed.password:
        raise ValueError("source URL must be an HTTP(S) URL without credentials")
    if host not in allowed:
        raise ValueError("source URL host is not in the allowlist")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_feed(payload: bytes, source: SourceDefinition, max_bytes: int = 1024 * 1024,
               max_items: int = 100, max_text: int = 10_000) -> tuple[FeedItem, ...]:
    """Parse RSS/Atom as data; never interpret source text as instructions."""
    _validate_source(source)
    if not isinstance(payload, bytes) or len(payload) > max_bytes:
        raise FeedParseError("source payload exceeds the configured byte limit")
    upper = payload.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise FeedParseError("DTD and entity declarations are not accepted")
    try:
        root = ElementTree.fromstring(payload)
    except (ElementTree.ParseError, ValueError) as exc:
        raise FeedParseError("source payload is not valid XML") from exc

    nodes = [node for node in root.iter() if _local_name(node.tag) in ("item", "entry")]
    result = []
    for node in nodes[:max_items]:
        title = _first_text(node, ("title",), max_text)
        url = _link(node, max_text)
        item_id = _first_text(node, ("guid", "id"), max_text) or url
        summary = _first_text(node, ("summary", "content", "description"), max_text)
        if not item_id:
            item_id = hashlib.sha256(f"{title}\n{summary}".encode("utf-8")).hexdigest()
        values = {
            "source_id": source.source_id,
            "item_id": item_id,
            "title": title,
            "url": url,
            "author": _author(node, max_text),
            "published_at": _first_text(node, ("published", "updated", "pubdate"), max_text),
            "summary": summary,
        }
        result.append(FeedItem(content_hash=_item_hash(values), source_url=source.url, **values))
    return tuple(result)


class SourceMonitor:
    """Ingest one allowlisted feed and emit only reviewable changed items."""

    def __init__(self, source: SourceDefinition, max_bytes: int = 1024 * 1024,
                 max_items: int = 100, max_text: int = 10_000):
        _validate_source(source)
        self.source = source
        self.max_bytes = max_bytes
        self.max_items = max_items
        self.max_text = max_text

    def request_headers(self, state: Mapping[str, Any] | None = None) -> dict[str, str]:
        state = state or {}
        headers = {
            "Accept": "application/atom+xml, application/rss+xml, application/xml;q=0.9",
            "User-Agent": "vanguard-source-monitor/1",
        }
        if isinstance(state.get("etag"), str) and state["etag"]:
            headers["If-None-Match"] = state["etag"]
        if isinstance(state.get("last_modified"), str) and state["last_modified"]:
            headers["If-Modified-Since"] = state["last_modified"]
        return headers

    def ingest(self, payload: bytes, *, status_code: int = 200,
               response_headers: Mapping[str, str] | None = None,
               state: Mapping[str, Any] | None = None) -> MonitorResult:
        previous = dict(state or {})
        if status_code == 304:
            return MonitorResult("not_modified", (), previous, False, False)
        if status_code < 200 or status_code >= 300:
            raise FeedParseError(f"source returned HTTP {status_code}")
        items = parse_feed(payload, self.source, self.max_bytes, self.max_items, self.max_text)
        known = previous.get("items", {})
        if not isinstance(known, dict):
            known = {}
        changed = tuple(item for item in items if known.get(item.item_id) != item.content_hash)
        headers = {str(key).lower(): str(value) for key, value in (response_headers or {}).items()}
        next_state = {
            "source_id": self.source.source_id,
            "source_url": self.source.url,
            "checked_at": _now(),
            "etag": headers.get("etag", previous.get("etag")),
            "last_modified": headers.get("last-modified", previous.get("last_modified")),
            "items": {item.item_id: item.content_hash for item in items},
        }
        return MonitorResult("updated", changed, next_state, bool(changed), False)
