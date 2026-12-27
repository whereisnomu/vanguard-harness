import hashlib

import pytest

from vanguard.artifacts import ArtifactCollector


def test_collect_explicit_safe_bytes_and_validate_digest(tmp_path):
    collector = ArtifactCollector(tmp_path)
    pointer = collector.collect(
        b"screen evidence", name="screen.txt", media_type="text/plain", collector="controller-ui"
    )

    assert pointer == {
        "path": "artifacts/screen.txt",
        "sha256": hashlib.sha256(b"screen evidence").hexdigest(),
        "size": len(b"screen evidence"),
        "media_type": "text/plain",
        "collector": "controller-ui",
    }
    assert collector.validate(pointer) == pointer


@pytest.mark.parametrize("name", ["../escape.txt", "C:/outside.txt", "sub/escape.txt"])
def test_collect_rejects_unsafe_names(tmp_path, name):
    collector = ArtifactCollector(tmp_path)
    with pytest.raises(ValueError):
        collector.collect(b"safe", name=name, media_type="text/plain", collector="controller")


def test_validate_rejects_missing_digest_mismatch_and_oversize(tmp_path):
    collector = ArtifactCollector(tmp_path, max_bytes=4)
    with pytest.raises(ValueError):
        collector.validate({"path": "artifacts/missing", "sha256": "0" * 64, "size": 1,
                            "media_type": "text/plain", "collector": "controller"})
    with pytest.raises(ValueError):
        collector.collect(b"12345", name="large", media_type="text/plain", collector="controller")

    pointer = collector.collect(b"ok", name="ok.txt", media_type="text/plain", collector="controller")
    (tmp_path / pointer["path"]).write_bytes(b"no")
    with pytest.raises(ValueError):
        collector.validate(pointer)
