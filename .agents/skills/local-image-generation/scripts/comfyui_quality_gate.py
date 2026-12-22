#!/usr/bin/env python3
"""Check a completed ComfyUI prompt and its saved PNG without judging aesthetics."""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen


def get_json(url: str) -> object:
    with urlopen(url, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def png_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as stream:
        if stream.read(8) != b"\x89PNG\r\n\x1a\n":
            raise ValueError("not a PNG")
        length = struct.unpack(">I", stream.read(4))[0]
        if stream.read(4) != b"IHDR" or length < 8:
            raise ValueError("PNG has no IHDR")
        width, height = struct.unpack(">II", stream.read(8))
        return width, height


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("prompt_id")
    parser.add_argument("--base-url", default="http://127.0.0.1:8188")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--expected-width", type=int)
    parser.add_argument("--expected-height", type=int)
    parser.add_argument("--prefix")
    parser.add_argument("--max-wait-seconds", type=int, default=120)
    parser.add_argument("--poll-seconds", type=float, default=1.0)
    args = parser.parse_args()

    deadline = time.monotonic() + args.max_wait_seconds
    history = None
    while time.monotonic() < deadline:
        try:
            history = get_json(f"{args.base_url.rstrip('/')}/history/{args.prompt_id}")
        except (HTTPError, URLError, TimeoutError) as exc:
            print(json.dumps({"pass": False, "error": str(exc)}))
            return 2
        if args.prompt_id in history:
            entry = history[args.prompt_id]
            if entry.get("status", {}).get("completed"):
                break
        time.sleep(args.poll_seconds)
    else:
        print(json.dumps({"pass": False, "error": "timeout waiting for completed prompt"}))
        return 2

    entry = history[args.prompt_id]
    status = entry.get("status", {}).get("status_str")
    images = []
    for node_output in entry.get("outputs", {}).values():
        images.extend(node_output.get("images", []))
    checks = {"status_success": status == "success", "outputs_present": bool(images)}
    artifacts = []
    output_dir = Path(args.output_dir)
    for image in images:
        path = output_dir / image.get("subfolder", "") / image["filename"]
        item = {"path": str(path), "filename": image["filename"], "exists": path.is_file()}
        if path.is_file():
            try:
                item["width"], item["height"] = png_size(path)
                item["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            except (OSError, ValueError) as exc:
                item["error"] = str(exc)
        if args.prefix:
            item["prefix_matches"] = image["filename"].startswith(args.prefix)
        artifacts.append(item)

    checks["files_exist"] = bool(artifacts) and all(item["exists"] for item in artifacts)
    if args.expected_width is not None:
        checks["width_matches"] = all(item.get("width") == args.expected_width for item in artifacts)
    if args.expected_height is not None:
        checks["height_matches"] = all(item.get("height") == args.expected_height for item in artifacts)
    if args.prefix:
        checks["prefix_matches"] = bool(artifacts) and all(item.get("prefix_matches") for item in artifacts)
    report = {"pass": all(checks.values()), "prompt_id": args.prompt_id, "status": status, "checks": checks, "artifacts": artifacts}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
