"""Render bounded, structured documents with local tools."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


_MATH_COMMANDS = frozenset("""
alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu xi
pi varpi rho varrho sigma varsigma tau upsilon phi varphi chi psi omega
Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega
frac dfrac tfrac sqrt sum prod int iint iiint oint lim sin cos tan cot log ln exp min max
sup inf det gcd mod bmod pmod operatorname mathrm mathit mathbf mathbb mathcal mathsf mathtt
text left right middle big Big bigg Bigg bigl bigr Bigl Bigr
cdot times div pm mp neq ne le leq ge geq approx sim equiv propto in notin subset subseteq
supset supseteq cup cap emptyset forall exists neg land lor implies iff to mapsto
rightarrow leftarrow leftrightarrow Rightarrow Leftarrow Leftrightarrow
infty partial nabla degree circ prime overline underline hat widehat bar vec dot ddot
begin end limits nolimits underbrace overbrace binom dbinom tbinom
""".split())
_MATH_ENVS = frozenset(
    "matrix pmatrix bmatrix Bmatrix vmatrix Vmatrix aligned gathered cases smallmatrix".split()
)
_SYMBOL_COMMANDS = frozenset("\\{} ,;!:|_%#&")
_TEX_ESCAPES = {
    "\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "$": r"\$", "&": r"\&",
    "#": r"\#", "%": r"\%", "_": r"\_", "^": r"\textasciicircum{}",
    "~": r"\textasciitilde{}", "\n": r"\newline{}", "\r": "",
}


def _text(value, label, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{label} must contain 1..{limit} characters")
    if any(ord(c) < 32 and c not in "\n\r\t" for c in value):
        raise ValueError(f"{label} contains control characters")
    return value


def _math(value):
    value = _text(value, "math", 4000)
    if any(c in value for c in "$%#~") or "^^" in value or any(ord(c) < 32 for c in value):
        raise ValueError("math contains unsupported TeX syntax")
    for match in re.finditer(r"\\([A-Za-z]+|[^A-Za-z]|$)", value):
        command = match.group(1)
        if command in ("begin", "end"):
            env = re.match(r"\{([A-Za-z]+)\}", value[match.end():])
            if not env or env.group(1) not in _MATH_ENVS:
                raise ValueError("unsupported math environment")
        elif command not in _MATH_COMMANDS and command not in _SYMBOL_COMMANDS:
            raise ValueError(f"unsupported math command: {command}")
    return value


def parse_document(path):
    """Read the public JSON format. No paths or commands are taken from its contents."""
    path = Path(path)
    if path.stat().st_size > 1024 * 1024:
        raise ValueError("document JSON exceeds 1 MiB")
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(doc, dict) or set(doc) - {"title", "blocks"}:
        raise ValueError("document must contain title and blocks")
    title = _text(doc.get("title"), "title", 200)
    blocks = doc.get("blocks")
    if not isinstance(blocks, list) or not 1 <= len(blocks) <= 500:
        raise ValueError("blocks must contain 1..500 entries")
    for index, block in enumerate(blocks):
        if not isinstance(block, dict) or len(block) != 1:
            raise ValueError("each block must have exactly one field")
        kind, value = next(iter(block.items()))
        if kind in ("heading", "text"):
            _text(value, kind, 8000)
        elif kind == "math":
            _math(value)
        elif kind == "page_break":
            if (value is not True or index == len(blocks)-1
                    or index > 0 and isinstance(blocks[index-1], dict) and "page_break" in blocks[index-1]):
                raise ValueError("page_break must be true and cannot be trailing or consecutive")
        elif kind == "paragraph":
            if not isinstance(value, list) or not 1 <= len(value) <= 200:
                raise ValueError("paragraph must contain 1..200 parts")
            for part in value:
                if not isinstance(part, dict) or len(part) != 1:
                    raise ValueError("each paragraph part must have exactly one field")
                if "text" in part:
                    # Spaces between inline formulas are meaningful.
                    if not isinstance(part["text"], str) or not 1 <= len(part["text"]) <= 8000:
                        raise ValueError("invalid paragraph text")
                    _text("x" + part["text"], "paragraph text", 8001)
                elif "math" in part:
                    _math(part["math"])
                else:
                    raise ValueError("paragraph parts must contain text or math")
        else:
            raise ValueError(f"unknown block type: {kind}")
    return {"title": title, "blocks": blocks}


def _tex_text(value):
    return "".join(_TEX_ESCAPES.get(c, c) for c in value)


def _md_text(value):
    return re.sub(r"([\\`*_{}\[\]<>#$|])", r"\\\1", value)


_MARKDOWN_PAGE_BREAK = '<div style="break-after: page; page-break-after: always;"></div>'
_WORD_PAGE_BREAK = '```{=openxml}\n<w:p><w:r><w:br w:type="page"/></w:r></w:p>\n```'


def render_source(doc, format_name):
    """Render a validated document as Markdown or LaTeX."""
    tex = format_name == "tex"
    if not tex and format_name != "md":
        raise ValueError("source format must be tex or md")
    escape = _tex_text if tex else _md_text
    title = escape(doc["title"])
    if tex:
        lines = [
            r"\documentclass[12pt,a4paper]{article}",
            r"\usepackage[margin=25mm]{geometry}",
            r"\usepackage{fontspec}",
            r"\usepackage{amsmath,amssymb}",
            r"\IfFileExists{body.ttf}{\setmainfont{body.ttf}}{\setmainfont{Times New Roman}}",
            r"\begin{document}",
            r"\section*{" + title + "}",
        ]
    else:
        lines = ["# " + title, ""]
    for block in doc["blocks"]:
        kind, value = next(iter(block.items()))
        if kind == "heading":
            lines.append(r"\subsection*{" + escape(value) + "}" if tex else "## " + escape(value))
        elif kind == "text":
            lines.append(escape(value))
        elif kind == "page_break":
            lines.append(r"\newpage" if tex else _MARKDOWN_PAGE_BREAK)
        elif kind == "math":
            lines.append((r"\[" + value + r"\]") if tex else "$$\n" + value + "\n$$")
        else:
            parts = []
            for part in value:
                if "text" in part:
                    parts.append(escape(part["text"]))
                else:
                    parts.append("$" + part["math"] + "$")
            lines.append("".join(parts))
        lines.append("")
    if tex:
        lines.append(r"\end{document}")
    return "\n".join(lines) + "\n"


def _default_font():
    candidates = [
        Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/times.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"),
        Path("/System/Library/Fonts/Supplemental/Times New Roman.ttf"),
    ]
    return next((p for p in candidates if p.is_file()), None)


def _tool(name, argv, cwd):
    executable = shutil.which(name)
    if not executable:
        raise ValueError(f"{name} is required and must be on PATH")
    try:
        result = subprocess.run([executable, *argv], cwd=cwd, capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=180, check=False)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"{name} exceeded 180 seconds") from exc
    if result.returncode:
        diagnostic = (result.stderr or result.stdout)[-2000:].strip()
        raise ValueError(f"{name} failed ({result.returncode}): {diagnostic}")


def generate_document(input_path, output_stem, formats, font=None, fetch=False):
    """Generate requested files without replacing existing files."""
    doc = parse_document(input_path)
    formats = list(dict.fromkeys(formats))
    if not formats or set(formats) - {"md", "tex", "pdf", "docx"}:
        raise ValueError("formats must be selected from md, tex, pdf, docx")
    stem = Path(output_stem).expanduser().resolve()
    if not stem.parent.is_dir():
        raise ValueError("output directory must already exist")
    outputs = {fmt: Path(str(stem) + "." + fmt) for fmt in formats}
    for path in outputs.values():
        if path.exists():
            raise FileExistsError(f"output already exists: {path}")
    with tempfile.TemporaryDirectory(prefix="vanguard-document-") as directory:
        work = Path(directory)
        (work / "document.tex").write_text(render_source(doc, "tex"), encoding="utf-8")
        (work / "document.md").write_text(render_source(doc, "md"), encoding="utf-8")
        if "pdf" in formats:
            selected_font = Path(font).expanduser().resolve() if font else _default_font()
            if not selected_font or not selected_font.is_file():
                raise ValueError("PDF requires a Unicode TrueType font; pass --font")
            if selected_font.suffix.lower() != ".ttf":
                raise ValueError("--font must be a TrueType .ttf file")
            shutil.copyfile(selected_font, work / "body.ttf")
            options = ["--untrusted", "--outdir", str(work)]
            if not fetch:
                options.append("--only-cached")
            _tool("tectonic", [*options, "document.tex"], work)
        if "docx" in formats:
            markdown = render_source(doc, "md").replace(_MARKDOWN_PAGE_BREAK, _WORD_PAGE_BREAK)
            (work / "document-word.md").write_text(markdown, encoding="utf-8")
            _tool("pandoc", ["--from=markdown+tex_math_dollars", "--to=docx",
                             "--output=document.docx", "document-word.md"], work)
        created = []
        try:
            for fmt, destination in outputs.items():
                source = work / ("document." + fmt)
                with destination.open("xb") as target:
                    created.append(destination)
                    with source.open("rb") as stream:
                        shutil.copyfileobj(stream, target)
        except Exception:
            for destination in created:
                destination.unlink(missing_ok=True)
            raise
    return {fmt: str(path) for fmt, path in outputs.items()}


def generate_project_document(repo_path, input_path, output_stem, formats, font_path=None):
    """Render explicit project-relative paths without fetching or replacing files."""
    from .prompt_context import _root

    root = _root(repo_path, require_absolute=True).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Expected a local project directory")

    def project_path(value):
        if not isinstance(value, str) or not value.strip() or len(value) > 4096:
            raise ValueError("Expected a project-relative path")
        path = Path(value)
        if path.anchor or ".." in path.parts or any(ord(char) < 32 for char in value):
            raise ValueError("Expected a project-relative path without traversal")
        resolved = (root / path).resolve()
        if not resolved.is_relative_to(root):
            raise ValueError("Document path escapes the selected project")
        return resolved

    source = project_path(input_path)
    destination = project_path(output_stem)
    if destination == root:
        raise ValueError("Output stem must be a name inside the selected project")
    font = project_path(font_path) if font_path is not None else None
    return generate_document(source, destination, formats, font=font, fetch=False)
