"""Explicitly download the pinned E5 CPU INT8 model and tokenizer into local storage."""

import argparse
import concurrent.futures
import shutil
import tempfile
import time
import urllib.request
from pathlib import Path

from vanguard.onnx_runner import MODEL_REVISION, MODEL_SHA256, TOKENIZER_SHA256, file_sha256

FILES = (
    ("onnx/model_qint8_avx512_vnni.onnx", "model.onnx", MODEL_SHA256),
    ("tokenizer.json", "tokenizer.json", TOKENIZER_SHA256),
)
SIZES = {"model.onnx": 118346824, "tokenizer.json": 17082730}


def download_mirror(remote, target, size):
    """Fetch bounded ranges from the mirror; the caller verifies the upstream digest."""
    url = "https://modelscope.cn/models/intfloat/multilingual-e5-small/resolve/master/" + remote
    chunk = 4 * 1024 * 1024

    def fetch(start):
        end = min(start + chunk, size) - 1
        for attempt in range(3):
            try:
                request = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end}"})
                with urllib.request.urlopen(request, timeout=90) as response:
                    if response.status != 206 or response.headers.get("Content-Range") != f"bytes {start}-{end}/{size}":
                        raise ValueError("Mirror did not honor the requested range")
                    data = response.read()
                if len(data) != end - start + 1:
                    raise ValueError("Incomplete mirror range")
                return data
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool, target.open("wb") as stream:
        for data in pool.map(fetch, range(0, size, chunk)):
            stream.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path(".vanguard/models/multilingual-e5-small"))
    parser.add_argument("--source", choices=("huggingface", "modelscope"), default="huggingface")
    args = parser.parse_args()
    directory = args.directory
    directory.mkdir(parents=True, exist_ok=True)
    for remote, local, digest in FILES:
        target = directory / local
        if target.is_file() and file_sha256(target) == digest:
            print(f"Verified {target}")
            continue
        with tempfile.TemporaryDirectory(dir=directory) as staging:
            temporary = Path(staging) / "verified.part"
            if args.source == "huggingface":
                from huggingface_hub import hf_hub_download

                downloaded = hf_hub_download("intfloat/multilingual-e5-small", remote,
                                             revision=MODEL_REVISION, local_dir=staging)
                shutil.copyfile(downloaded, temporary)
            else:
                # The mirror is accepted only when the pinned upstream SHA-256 matches.
                download_mirror(remote, temporary, SIZES[local])
            if file_sha256(temporary) != digest:
                raise ValueError(f"Checksum mismatch: {local}")
            temporary.replace(target)
            print(f"Downloaded and verified {target}")


if __name__ == "__main__":
    main()
