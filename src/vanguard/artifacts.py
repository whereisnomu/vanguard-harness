"""Collect explicitly supplied, already-sanitized run evidence bytes."""

import hashlib
import re
import stat
from pathlib import Path, PurePosixPath

_MAX_ARTIFACT_BYTES = 10 * 1024 * 1024
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}\Z")
_COLLECTOR = re.compile(r"[a-z][a-z0-9-]{0,39}\Z")


def _linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


class ArtifactCollector:
    """Store bytes explicitly provided by a trusted collector; never reads worker paths."""

    def __init__(self, run_root, *, max_bytes=_MAX_ARTIFACT_BYTES):
        if type(max_bytes) is not int or not 1 <= max_bytes <= _MAX_ARTIFACT_BYTES:
            raise ValueError("Invalid artifact size limit")
        self.root = Path(run_root)
        self.max_bytes = max_bytes

    def _checked_file(self, relative):
        parts = PurePosixPath(relative)
        if (parts.is_absolute() or len(parts.parts) != 2 or parts.parts[0] != "artifacts"
                or ".." in parts.parts or "\\" in relative or ":" in relative or "\x00" in relative):
            raise ValueError("Unsafe artifact path")
        path = self.root
        for part in parts.parts:
            path = path / part
            try:
                info = path.lstat()
            except FileNotFoundError as error:
                raise ValueError("Missing artifact") from error
            if _linked(info):
                raise ValueError("Linked artifact path")
        if not stat.S_ISREG(info.st_mode) or info.st_size > self.max_bytes:
            raise ValueError("Invalid or oversized artifact")
        return path, info

    def collect(self, data, *, name, media_type, collector):
        """Persist caller-sanitized bytes under a generated run-relative artifacts path."""
        if not isinstance(data, bytes):
            raise ValueError("Artifact input must be explicitly supplied bytes")
        if len(data) > self.max_bytes:
            raise ValueError("Artifact exceeds size limit")
        if not isinstance(name, str) or not _NAME.fullmatch(name) or name in {".", ".."}:
            raise ValueError("Unsafe artifact name")
        if not isinstance(media_type, str) or not re.fullmatch(r"[a-z0-9.+-]+/[a-z0-9.+-]+", media_type):
            raise ValueError("Invalid media type")
        if not isinstance(collector, str) or not _COLLECTOR.fullmatch(collector):
            raise ValueError("Invalid collector kind")

        root = self.root
        if root.exists() and _linked(root.lstat()):
            raise ValueError("Linked run root")
        directory = root / "artifacts"
        directory.mkdir(parents=True, exist_ok=True)
        if _linked(directory.lstat()):
            raise ValueError("Linked artifacts directory")
        relative = f"artifacts/{name}"
        target = directory / name
        try:
            target.lstat()
        except FileNotFoundError:
            pass
        else:
            raise ValueError("Artifact already exists")
        # Exclusive creation avoids replacing a link or an existing artifact.
        with target.open("xb") as stream:
            stream.write(data)
        return {"path": relative, "sha256": hashlib.sha256(data).hexdigest(),
                "size": len(data), "media_type": media_type, "collector": collector}

    def validate(self, pointer):
        """Re-read artifact bytes and verify all pointer metadata before accepting it."""
        fields = {"path", "sha256", "size", "media_type", "collector"}
        if not isinstance(pointer, dict) or set(pointer) != fields:
            raise ValueError("Invalid artifact pointer")
        path_value = pointer["path"]
        if (not isinstance(path_value, str) or not isinstance(pointer["sha256"], str)
                or not re.fullmatch(r"[a-f0-9]{64}", pointer["sha256"])
                or type(pointer["size"]) is not int or not 0 <= pointer["size"] <= self.max_bytes
                or not isinstance(pointer["media_type"], str)
                or not re.fullmatch(r"[a-z0-9.+-]+/[a-z0-9.+-]+", pointer["media_type"])
                or not isinstance(pointer["collector"], str)
                or not _COLLECTOR.fullmatch(pointer["collector"])):
            raise ValueError("Invalid artifact metadata")
        path, info = self._checked_file(path_value)
        if info.st_size != pointer["size"]:
            raise ValueError("Artifact size mismatch")
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as stream:
            while chunk := stream.read(64 * 1024):
                size += len(chunk)
                if size > self.max_bytes:
                    raise ValueError("Artifact exceeds size limit")
                digest.update(chunk)
        if size != pointer["size"] or digest.hexdigest() != pointer["sha256"]:
            raise ValueError("Artifact digest mismatch")
        return dict(pointer)
