"""Local CPU-only E5 embeddings. Optional dependencies and models are loaded on demand."""

import hashlib
import json
import os
import tempfile
import time
from importlib.resources import files
from pathlib import Path

MODEL_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
MODEL_SHA256 = "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88"
TOKENIZER_SHA256 = "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"


def file_sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load_skill_keywords(path=None):
    """Read the packaged bilingual catalog and fingerprint its exact contents."""
    source = Path(path) if path else files("vanguard").joinpath("data", "skill_keywords.json")
    raw = source.read_bytes()
    keywords = json.loads(raw)
    if not isinstance(keywords, dict) or not all(
        isinstance(name, str) and isinstance(terms, list) and all(isinstance(t, str) for t in terms)
        for name, terms in keywords.items()
    ):
        raise ValueError("Invalid skill keyword catalog")
    return keywords, hashlib.sha256(raw).hexdigest()


class OnnxRunner:
    """Return normalized E5 vectors, or None when the local backend is unavailable."""

    def __init__(self, model_dir, cache_dir=None):
        self.model_dir = Path(model_dir)
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self._session = self._tokenizer = self._numpy = None

    def _load(self):
        if self._session is not None:
            return
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        model = self.model_dir / "model.onnx"
        tokenizer = self.model_dir / "tokenizer.json"
        if file_sha256(model) != MODEL_SHA256 or file_sha256(tokenizer) != TOKENIZER_SHA256:
            raise ValueError("Unexpected E5 model or tokenizer checksum")
        options = ort.SessionOptions()
        options.intra_op_num_threads = min(4, os.cpu_count() or 1)
        session = ort.InferenceSession(str(model), sess_options=options, providers=["CPUExecutionProvider"])
        tokens = Tokenizer.from_file(str(tokenizer))
        tokens.enable_truncation(max_length=512)
        pad_id = tokens.token_to_id("<pad>")
        if pad_id is None:
            raise ValueError("E5 tokenizer has no padding token")
        tokens.enable_padding(pad_id=pad_id, pad_token="<pad>")
        self._numpy, self._tokenizer, self._session = np, tokens, session

    def encode(self, texts, *, kind="query", timings=None):
        """Prefix and encode texts as query or passage. Never download or raise on backend failure."""
        try:
            if kind not in ("query", "passage") or not all(isinstance(t, str) for t in texts):
                return None
            if not texts:
                return []
            self._load()
            np = self._numpy
            result = []
            inference_seconds = 0.0
            for start in range(0, len(texts), 16):
                batch = self._tokenizer.encode_batch([kind + ": " + t for t in texts[start:start + 16]])
                inputs = {
                    "input_ids": np.asarray([t.ids for t in batch], dtype=np.int64),
                    "attention_mask": np.asarray([t.attention_mask for t in batch], dtype=np.int64),
                    "token_type_ids": np.asarray([t.type_ids for t in batch], dtype=np.int64),
                }
                feed = {item.name: inputs[item.name] for item in self._session.get_inputs()}
                started = time.perf_counter()
                hidden = self._session.run(None, feed)[0]
                inference_seconds += time.perf_counter() - started
                mask = inputs["attention_mask"][..., None].astype(np.float32)
                pooled = (hidden * mask).sum(axis=1) / np.maximum(mask.sum(axis=1), 1)
                pooled /= np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12)
                if not np.isfinite(pooled).all():
                    return None
                result.extend(pooled.tolist())
            if timings is not None:
                timings["inference_ms"] = round(inference_seconds * 1000, 3)
            return result
        except Exception:
            return None

    def skill_vectors(self, skills, *, keyword_data=None):
        """Cache vectors by skill files, model, tokenizer and keyword catalog contents."""
        try:
            keywords, keyword_hash = keyword_data if keyword_data is not None else load_skill_keywords()
            key = hashlib.sha256(json.dumps(
                ["e5-keywords-v1", MODEL_SHA256, TOKENIZER_SHA256, keyword_hash, skills],
                ensure_ascii=False, sort_keys=True
            ).encode("utf-8")).hexdigest()
            path = self.cache_dir / (key + ".json") if self.cache_dir else None
            if path and path.is_file():
                vectors = json.loads(path.read_text(encoding="utf-8"))
                if (isinstance(vectors, list) and len(vectors) == len(skills)
                        and all(isinstance(v, list) and len(v) == 384 for v in vectors)):
                    return vectors
            passages = [name + ": " + description + " " + ", ".join(keywords.get(name, []))
                        for name, description, _ in skills]
            vectors = self.encode(passages, kind="passage")
            if vectors is not None and path:
                path.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                                 delete=False) as stream:
                    temporary = Path(stream.name)
                    json.dump(vectors, stream, allow_nan=False)
                try:
                    temporary.replace(path)
                finally:
                    temporary.unlink(missing_ok=True)
            return vectors
        except Exception:
            return None
