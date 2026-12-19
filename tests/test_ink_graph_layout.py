import json

import pytest

pytest.importorskip("fontTools")
pytest.importorskip("matplotlib")
pytest.importorskip("reportlab")


def _bank(tmp_path):
    bank = tmp_path / "bank.svg"
    bank.write_text('<svg xmlns="http://www.w3.org/2000/svg" data-style=\''
                    '{"width": 1, "space": 1, "slopes": [0], "breaks": 0.2}\'>'
                    '<symbol data-text="а"><path d="M4 50 L30 50 L30 75 L4 75 Z"/></symbol></svg>',
                    encoding="utf-8")
    return bank


def _document(tmp_path, blocks):
    doc = tmp_path / "doc.json"
    doc.write_text(json.dumps({"title": "а", "blocks": blocks}, ensure_ascii=False),
                   encoding="utf-8")
    return doc


def test_cli_parser_defaults_to_legacy_layouts():
    from vanguard.cli import parser

    args = parser().parse_args(["document", "handwriting", "input.json", "--glyphs", "glyphs.svg",
                                "--output", "out"])
    assert args.graph_layout == "legacy"
    assert args.formula_layout == "legacy"


def test_v2_graph_layout_is_opt_in_repeatable_and_changes_plot_page(tmp_path):
    from vanguard.cli import main

    doc = _document(tmp_path, [{"text": "а"}])
    base = ["document", "handwriting", str(doc), "--glyphs", str(_bank(tmp_path)),
            "--format", "svg", "--seed", "37", "--plot", "1", "2", "-1", "4"]
    legacy, improved, repeated = tmp_path / "legacy", tmp_path / "improved", tmp_path / "repeated"
    assert main(base + ["--output", str(legacy)]) == 0
    assert main(base + ["--output", str(improved), "--graph-layout", "v2"]) == 0
    assert main(base + ["--output", str(repeated), "--graph-layout", "v2"]) == 0
    assert (tmp_path / "improved-002.svg").read_text(encoding="utf-8") == \
        (tmp_path / "repeated-002.svg").read_text(encoding="utf-8")
    assert (tmp_path / "legacy-002.svg").read_bytes() != (tmp_path / "improved-002.svg").read_bytes()


def test_v2_carnot_layout_is_opt_in_and_repeatable(tmp_path):
    from vanguard.cli import main

    doc = _document(tmp_path, [{"text": "а"}])
    base = ["document", "handwriting", str(doc), "--glyphs", str(_bank(tmp_path)),
            "--format", "svg", "--seed", "37", "--carnot", "588", "323.4", "1.33333"]
    legacy, one, two = tmp_path / "legacy", tmp_path / "one", tmp_path / "two"
    assert main(base + ["--output", str(legacy)]) == 0
    assert main(base + ["--output", str(one), "--graph-layout", "v2"]) == 0
    assert main(base + ["--output", str(two), "--graph-layout", "v2"]) == 0
    assert (tmp_path / "one-002.svg").read_text(encoding="utf-8") == \
        (tmp_path / "two-002.svg").read_text(encoding="utf-8")
    assert (tmp_path / "legacy-002.svg").read_bytes() != (tmp_path / "one-002.svg").read_bytes()


def test_v2_graph_disabled_matches_legacy_paths():
    from vanguard import ink_graph_v2, ink_plot

    legacy = ink_plot.graph(1, 2, -1, 4, seed=37, natural_ink=False)
    result = ink_graph_v2.graph(1, 2, -1, 4, seed=37, improved=False)
    assert result["paths"] == legacy
    assert result["metrics"] == result["baseline"]


def test_ink_layout_compare_command_reports_metrics(tmp_path, capsys):
    from vanguard.cli import main

    fixture = tmp_path / "fixture.json"
    fixture.write_text(json.dumps({
        "version": 1, "seed": 37, "graphs": [[1, 2, -1, 4]],
        "formulas": [r"\frac{x^2+1}{y}"], "carnot": [[588, 323.4, 1.33333]]}), encoding="utf-8")
    assert main(["document", "ink-layout-compare", str(fixture)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["version"] == 1
    graph_report = report["graphs"][0]
    assert graph_report["candidate"]["overlap_area"] <= graph_report["baseline"]["overlap_area"]
    assert graph_report["candidate"]["clipped_labels"] <= graph_report["baseline"]["clipped_labels"]
    formula_report = report["formulas"][0]
    assert formula_report["candidate"]["tight_rule_gaps"] <= formula_report["baseline"]["tight_rule_gaps"]
    carnot_report = report["carnot"][0]
    assert carnot_report["candidate"]["clipped_labels"] <= carnot_report["baseline"]["clipped_labels"]


def test_v2_layout_composes_with_writing_controls(tmp_path):
    from vanguard.cli import main

    doc = _document(tmp_path, [{"text": "а"}, {"math": r"\frac{1}{2}"}])
    slant = tmp_path / "slant.json"
    slant.write_text(json.dumps({"points": [{"at": 0, "degrees": -2}, {"at": 1, "degrees": 3}]}),
                     encoding="utf-8")
    bank = _bank(tmp_path)
    base = ["document", "handwriting", str(doc), "--glyphs", str(bank), "--style", str(bank),
            "--format", "svg", "--seed", "37", "--natural-ink", "--care-level", "60",
            "--slant-map", str(slant), "--plot", "1", "2", "-1", "4",
            "--graph-layout", "v2", "--formula-layout", "v2"]
    one, two = tmp_path / "one", tmp_path / "two"
    assert main(base + ["--output", str(one)]) == 0
    assert main(base + ["--output", str(two)]) == 0
    assert (tmp_path / "one-002.svg").is_file()
    assert (tmp_path / "one-002.svg").read_text(encoding="utf-8") == \
        (tmp_path / "two-002.svg").read_text(encoding="utf-8")


@pytest.mark.parametrize("module", ["vanguard.ink_graph_v2"])
def test_v2_formula_shim_tolerates_new_renderer_options(monkeypatch, module):
    import importlib
    import random

    target = importlib.import_module(module)
    first = target._spaced_ink_math(r"\frac{a}{b}", 22, {}, random.Random(3), None)
    second = target._spaced_ink_math(r"\frac{a}{b}", 22, {}, random.Random(3), None,
                                     handwritten_rules=True)
    assert second == first

    seen = {}

    def hermes(value, size, bank, rng, pick=None, handwritten_rules=False):
        seen["handwritten_rules"] = handwritten_rules
        return None

    monkeypatch.setattr(target, "_ink_math", hermes)
    target._spaced_ink_math(r"\frac{a}{b}", 22, {}, random.Random(3), None,
                            handwritten_rules=True)
    assert seen["handwritten_rules"] is True


def test_v2_formula_layout_adds_spacing_and_rejects_unknown_layout(tmp_path):
    from vanguard.cli import main

    doc = _document(tmp_path, [{"math": r"\frac{x^2+1}{y}"}])
    base = ["document", "handwriting", str(doc), "--glyphs", str(_bank(tmp_path)),
            "--format", "svg", "--seed", "37"]
    legacy, improved, repeated = tmp_path / "legacy", tmp_path / "improved", tmp_path / "repeated"
    assert main(base + ["--output", str(legacy)]) == 0
    assert main(base + ["--output", str(improved), "--formula-layout", "v2"]) == 0
    assert main(base + ["--output", str(repeated), "--formula-layout", "v2"]) == 0
    assert (tmp_path / "improved.svg").read_text(encoding="utf-8") == \
        (tmp_path / "repeated.svg").read_text(encoding="utf-8")
    assert (tmp_path / "legacy.svg").read_bytes() != (tmp_path / "improved.svg").read_bytes()
    with pytest.raises(SystemExit):
        main(base + ["--output", str(tmp_path / "bad"), "--formula-layout", "other"])
    assert not list(tmp_path.glob("bad*"))


@pytest.mark.parametrize("coefficients", [(1, 2, 1, 3), (float("nan"), 2, -1, 3),
                                         (10001, 2, -1, 3), (1, 0, 1.00001, 100)])
def test_v2_graph_rejects_invalid_coefficients_like_legacy(coefficients):
    from vanguard import ink_graph_v2, ink_plot

    for draw in (ink_plot.graph, ink_graph_v2.graph):
        with pytest.raises(ValueError):
            draw(*coefficients)


def test_v2_graph_includes_title_without_a_complete_bank(monkeypatch):
    from vanguard import ink_graph_v2

    titles = []
    prose = ink_graph_v2._prose

    def capture(value, *args):
        titles.append(value)
        return prose(value, *args)

    monkeypatch.setattr(ink_graph_v2, "_prose", capture)
    ink_graph_v2.graph(1, 2, -1, 4)
    assert "График системы уравнений" in titles


def test_v2_formula_layout_routes_through_public_generator(tmp_path, monkeypatch):
    from vanguard import ink_graph_v2
    from vanguard.handwriting import generate_handwriting

    doc = _document(tmp_path, [{"text": "а"}, {"math": r"\frac{1}{2}"}])
    calls = []
    layout = ink_graph_v2.layout_document

    def capture(*args, **kwargs):
        calls.append(kwargs)
        return layout(*args, **kwargs)

    monkeypatch.setattr(ink_graph_v2, "layout_document", capture)
    generate_handwriting(doc, _bank(tmp_path), tmp_path/"result", ["svg"],
                         formula_layout="v2")
    assert len(calls) == 1
