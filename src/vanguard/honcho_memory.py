"""Transport for project-scoped Honcho memory."""

import json
import os
import re
from hashlib import sha256
from urllib import request
from urllib.parse import urlsplit

SESSION = "verified-memory"


def identity(*parts):
    return sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def fact_reference(project, key, content, evidence):
    return (identity("fact", project, key), identity("evidence", project, key, content, evidence))


def destination(settings, project):
    base_url = settings.get("honcho_base_url", "")
    prefix = settings.get("honcho_workspace", "")
    key_env = settings.get("honcho_key_env", "")
    if not all(isinstance(value, str) for value in (base_url, prefix, key_env)):
        raise ValueError("Invalid Honcho configuration")
    base_url = base_url.rstrip("/")
    url = urlsplit(base_url)
    if (not re.fullmatch(r"[a-zA-Z0-9_-]+", prefix) or not key_env
            or not url.hostname or url.username or url.password or url.query or url.fragment
            or (url.scheme != "https" and not (
                url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}))):
        raise ValueError("Incomplete or invalid Honcho configuration")
    if "honcho_projects" in settings:
        projects = settings["honcho_projects"]
        if not isinstance(projects, list) or not all(isinstance(value, str) for value in projects):
            raise ValueError("memory.honcho_projects must be a list of project paths")
        if project not in projects:
            raise ValueError("Project is outside the configured Honcho scope")
    workspace = f"{prefix}-{identity('project', project)[:24]}"
    return base_url, workspace, identity(base_url, workspace, SESSION)


class HonchoTransport:
    def __init__(self, settings, project):
        self.base_url, self.workspace, self.target = destination(settings, project)
        self.key = os.environ.get(settings["honcho_key_env"])
        if not self.key:
            raise ValueError("Honcho credential is unavailable")

    def _read(self, endpoint, body):
        # The SDK's search helper provisions the workspace and session. These direct
        # read endpoints also work with pre-existing resources, without provisioning.
        url = f"{self.base_url}/v3/workspaces/{self.workspace}/sessions/{SESSION}/{endpoint}"
        call = request.Request(url, data=json.dumps(body).encode(),
                               headers={"Content-Type": "application/json"})
        call.add_unredirected_header("Authorization", f"Bearer {self.key}")
        with request.urlopen(call, timeout=5) as response:
            return json.load(response)

    def search(self, query, limit):
        messages = self._read("search", {"query": query, "limit": limit})
        if not isinstance(messages, list):
            raise ValueError("Invalid Honcho search response")
        references = []
        for message in messages:
            metadata = message.get("metadata", {})
            if isinstance(metadata, dict):
                fact, evidence = metadata.get("fact_id"), metadata.get("evidence_id")
                if all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
                       for value in (fact, evidence)):
                    references.append((fact, evidence))
        return references

    def send(self, content, metadata):
        try:
            from honcho import Honcho

            client = Honcho(api_key=self.key, base_url=self.base_url, workspace_id=self.workspace,
                            timeout=5, max_retries=0)
            peer = client.peer("vanguard")
            session = client.session(SESSION)
            message = peer.message(content, metadata=metadata)
        except Exception as exc:
            raise RetryableDelivery from exc
        received = session.add_messages([message])
        if not any(_matches(result.metadata, metadata) for result in received):
            raise ValueError("Honcho returned no matching delivery receipt")

    def confirmed(self, pending):
        confirmed = set()
        for page in range(1, 6):
            batch = self._read(f"messages/list?page={page}&size=50&reverse=true", {})
            for message in batch["items"]:
                metadata = message.get("metadata")
                if isinstance(metadata, dict):
                    delivery_id = metadata.get("delivery_id")
                    if isinstance(delivery_id, str) and _matches(metadata, pending.get(delivery_id)):
                        confirmed.add(delivery_id)
            if pending.keys() <= confirmed or page >= batch["pages"]:
                break
        return confirmed


class RetryableDelivery(Exception):
    """The message POST did not start."""


def _matches(metadata, expected):
    return expected is not None and all(metadata.get(key) == value for key, value in expected.items())
