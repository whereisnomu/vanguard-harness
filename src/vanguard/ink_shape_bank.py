"""Generate labeled synthetic curvature variants from a local SVG bank."""

import gzip
import hashlib
import html
import io
from pathlib import Path

from .handwriting import MAX_BANK_BYTES, MAX_SVGZ_EXPANDED_BYTES, load_glyphs
from .ink_care import CareStyle
from .ink_shape import shape_outline


def generate_shape_bank(source, output, levels=(0, 50, 100), per_key=2):
    target = Path(output)
    if target.suffix.lower() != ".svgz":
        raise ValueError("shape output must use .svgz")
    if target.exists():
        raise FileExistsError(target)
    if isinstance(per_key, bool) or not isinstance(per_key, int) or not 1 <= per_key <= 8:
        raise ValueError("per-key must be in 1..8")
    if not isinstance(levels, (list, tuple)) or not 1 <= len(levels) <= 8:
        raise ValueError("provide 1..8 roundness levels")
    levels = list(dict.fromkeys(CareStyle.from_percent(v).care for v in levels))
    bank = load_glyphs(source)
    digest = hashlib.sha256(Path(source).read_bytes()).hexdigest()
    data = io.BytesIO()
    count = expanded = 0
    with gzip.GzipFile(filename="", fileobj=data, mode="wb", mtime=0) as stream:
        def write(value):
            nonlocal expanded
            encoded = value.encode("utf-8")
            expanded += len(encoded)
            if expanded > MAX_SVGZ_EXPANDED_BYTES:
                raise ValueError("shape bank exceeds expanded size limit; reduce per-key")
            stream.write(encoded)

        write(f'<svg xmlns="http://www.w3.org/2000/svg" data-origin="synthetic-shape" '
              f'data-source-sha256="{digest}"><defs>')
        for key, forms in bank.items():
            for paths, advance, baseline in forms[:per_key]:
                for level in levels:
                    shaped = [shape_outline(path, level, len(key) == 1 and key.isalpha()) for path in paths]
                    if any(len(path) > 300000 for path in shaped):
                        raise ValueError("shape outline exceeds size limit")
                    phrase = ' data-phrase="true"' if " " in key else ""
                    write(f'<symbol data-text="{html.escape(key, quote=True)}"{phrase} '
                          f'data-roundness="{level*100:g}" data-advance="{advance:g}" '
                          f'data-baseline="{baseline:g}">')
                    for path in shaped:
                        write(f'<path d="{path}"/>')
                    write("</symbol>")
                    count += 1
        write("</defs></svg>")
    content = data.getvalue()
    if not count or len(content) > MAX_BANK_BYTES:
        raise ValueError("empty or oversized shape bank")
    with target.open("xb") as stream:
        stream.write(content)
    return {"output": str(target.resolve()), "forms": count, "levels": [v*100 for v in levels],
            "source_sha256": digest, "origin": "synthetic-shape"}
