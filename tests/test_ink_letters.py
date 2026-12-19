import gzip
import xml.etree.ElementTree as ET

import pytest


def test_letter_bank_has_ten_reproducible_distinct_forms(tmp_path):
    pytest.importorskip("fontTools")
    from vanguard.handwriting import load_glyphs
    from vanguard.ink_letters import add_letter_variants

    source = tmp_path / "source.svg"
    source.write_text('<svg xmlns="http://www.w3.org/2000/svg"><defs>'
                      '<symbol data-text="у" data-advance="40"><path d="M4 40 Q18 75 28 48 '
                      'L17 93 L11 92 L25 45 Q14 80 4 43 Z"/></symbol>'
                      '<symbol data-text="ля" data-advance="70"><path d="M4 40 L60 75 Z"/></symbol>'
                      '</defs></svg>', encoding="utf-8")
    from vanguard.ink_augment import augment

    first, second = tmp_path / "one.svgz", tmp_path / "two.svgz"
    augment(source, first, variants=10, seed=3, letters_only=True)
    augment(source, second, variants=10, seed=3, letters_only=True)
    assert first.read_bytes() == second.read_bytes()
    bank = load_glyphs(first)
    assert set(bank) == {"у"}
    assert len({tuple(paths) for paths, _, _ in bank["у"]}) == 10
    with gzip.open(first, "rb") as stream:
        root = ET.fromstring(stream.read())
    assert len({s.get("data-variant-style") for s in root.iter()
                if s.tag.endswith("symbol")}) >= 4
    combined = load_glyphs(source)
    assert add_letter_variants(combined, [first]) == {"у": 1}
    assert len(combined["у"]) == 11


def test_generated_variants_are_rejected_for_nonletters(tmp_path):
    from vanguard.ink_letters import add_letter_variants

    bad = tmp_path / "bad.svg"
    bad.write_text('<svg xmlns="http://www.w3.org/2000/svg"><symbol data-text="аб">'
                   '<path d="M1 1 L2 2 Z"/></symbol></svg>', encoding="utf-8")
    with pytest.raises(ValueError, match="Cyrillic"):
        add_letter_variants({}, [bad])


def test_style_selection_keeps_observed_forms_in_preference():
    import random
    from vanguard.ink_selection import select_forms

    observed = (["M1 60 L30 60 L30 70 L1 70 Z"], 40, 75)
    variant = (["M2 60 L31 60 L31 70 L2 70 Z"], 40, 75)
    bank = {"у": [observed, variant]}
    style = {"variant_starts": {"у": 1}}
    choices = [select_forms(["у"], bank, style, {}, random.Random(i))[0] for i in range(300)]
    assert choices.count(observed) > choices.count(variant)

def test_descender_extension_preserves_upper_stroke():
    pytest.importorskip("fontTools")
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.svgLib.path import parse_path
    from vanguard.ink_letters import extend_descender

    path = "M4 45 L25 45 L22 92 L12 92 Z"
    extended = extend_descender(path, 75)
    a, b = BoundsPen(None), BoundsPen(None)
    parse_path(path, a)
    parse_path(extended, b)
    assert b.bounds[1] == pytest.approx(a.bounds[1])
    assert b.bounds[3] > a.bounds[3]
    assert b.bounds[3] - a.bounds[3] <= 5


def test_problem_pairs_use_individual_letters_when_only_synthetic():
    from vanguard.handwriting import _segments

    assert list(_segments("ля", ["ля", "л", "я"], synthetic={"ля"})) == ["л", "я"]
    assert list(_segments("ля", ["ля", "л", "я"])) == ["ля"]


def test_contextual_bridge_rejects_long_gap():
    import random
    from vanguard.ink_style import join

    start, end = (0, 0, 0), (4, 0, 0)
    assert join(start, end, 20, random.Random(1)) is not None
    assert join(start, end, 20, random.Random(1), max_gap=.16) is None

def test_pace_is_bounded_reproducible_and_can_be_disabled():
    import random
    from vanguard.ink_pace import PaceState

    def sequence(amount):
        state = PaceState(amount, random.Random(42))
        values = []
        for _ in range(500):
            state.next_line()
            values.append(state.at(45, .5))
        return values

    assert sequence(0) == [0]*500
    assert sequence(.7) == sequence(.7)
    assert max(map(abs, sequence(.7))) <= .7
    assert len(set(sequence(.7))) > 20
    with pytest.raises(ValueError):
        PaceState(float("nan"), random.Random(0))

def test_lya_spacing_aligns_the_join_without_large_shifts():
    from vanguard.ink_spacing import position_offsets

    contacts = [((0, 0, 0), (12, 0, 0)), ((15, 2, 0), (25, 2, 0))]
    normal = position_offsets(contacts, [True], 20)
    aligned = position_offsets(contacts, [True], 20, pairs=["ля"])
    def gap(offsets):
        return abs((2+offsets[1][1]) - offsets[0][1])
    assert gap(aligned) < gap(normal)
    assert all(abs(y) <= 2 for _, y in aligned)

def test_letter_bank_can_include_separate_licensed_style_sources(tmp_path):
    pytest.importorskip("fontTools")
    from vanguard.ink_letters import generate_letters

    def bank(name, path):
        file = tmp_path / (name + ".svg")
        file.write_text('<svg xmlns="http://www.w3.org/2000/svg"><metadata>license</metadata>'
                        '<symbol data-text="а" data-advance="40"><path d="'+path+'"/></symbol></svg>',
                        encoding="utf-8")
        return file

    source = bank("source", "M4 45 L28 40 L32 75 L4 75 Z")
    cursive = bank("cursive", "M4 45 Q24 40 32 75 L4 75 Z")
    printed = bank("printed", "M4 40 L32 40 L32 75 L4 75 Z")
    out = tmp_path / "out.svgz"
    generate_letters(source, out, references=[cursive], printed=[printed])
    with gzip.open(out, "rb") as stream:
        root = ET.fromstring(stream.read())
    kinds = [s.get("data-source-kind") for s in root.iter() if s.tag.endswith("symbol")]
    assert kinds == ["0"]*6 + ["1"]*2 + ["2"]*2
    assert "license" in next(n.text for n in root.iter() if n.tag.endswith("metadata"))

def test_ten_variants_do_not_outvote_the_observed_letter():
    import random
    from vanguard.ink_selection import select_forms

    observed = (["M1 60 L30 60 L30 70 L1 70 Z"], 40, 75)
    variant = (["M2 60 L31 60 L31 70 L2 70 Z"], 40, 75)
    bank = {"у": [observed, *([variant]*10)]}
    style = {"variant_starts": {"у": 1}}
    choices = [select_forms(["у"], bank, style, {}, random.Random(i))[0] for i in range(500)]
    assert choices.count(observed) > choices.count(variant)

def test_forward_contact_reaches_the_selected_branch():
    pytest.importorskip("fontTools")
    from vanguard.ink_style import stroke_contact

    path = "M14 68 L30 58 L46 68 L14 68 Z"
    matrix = (1, 0, 0, 1, 0, 0)
    assert stroke_contact([path], matrix, 0, True)[0] > stroke_contact([path], matrix, 0)[0]

def test_cli_letter_bank_and_render(tmp_path, capsys):
    pytest.importorskip("fontTools")
    from xml.sax.saxutils import quoteattr
    import json
    from vanguard.cli import main

    style_data = json.dumps(dict(width=1, space=1, slopes=[0], breaks=.25))
    glyphs = tmp_path / "glyphs.svg"
    symbols = "".join(
        f'<symbol data-text="{c}" data-advance="36"><path d="M4 45 Q24 40 30 55 '
        'L25 82 L8 76 Z"/></symbol>' for c in "уля"
    )
    glyphs.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" data-style={quoteattr(style_data)}>'
        f'<defs>{symbols}</defs></svg>', encoding="utf-8"
    )
    document = tmp_path / "document.json"
    document.write_text(json.dumps({"title": "уля", "blocks": [{"text": "ля уля " * 12}]},
                                   ensure_ascii=False), encoding="utf-8")
    variants = tmp_path / "variants.svgz"
    assert main(["document", "ink-augment", str(glyphs), "--letters-only", "--variants", "10",
                 "--output", str(variants), "--seed", "41"]) == 0
    common = [str(document), "--glyphs", str(glyphs), "--style", str(glyphs),
              "--letter-variants", str(variants)]
    assert main(["document", "coverage", *common]) == 0
    assert main(["document", "handwriting", *common, "--output", str(tmp_path / "page"),
                 "--format", "svg", "--size", "24", "--pace-variation", ".5",
                 "--seed", "41"]) == 0
    assert (tmp_path / "page.svg").exists()
    assert "missing_text" in capsys.readouterr().out

def test_short_join_can_use_an_alternative_stroke_contact():
    pytest.importorskip("fontTools")
    from vanguard.ink_contacts import short_contacts

    # An outline can have a lower extreme and a higher entry close to its side.
    left = (["M0 55 Q18 53 24 72 L22 74 Q17 60 0 58 Z"], (1, 0, 0, 1, 0, 0))
    right = (["M28 56 Q33 62 30 73 L33 74 Q38 61 31 54 Z"], (1, 0, 0, 1, 0, 0))
    a, b = short_contacts(left, right, 100)
    assert 0 < b[0]-a[0] < 20
    assert abs(b[1]-a[1]) < 8
    distant = (right[0], (1, 0, 0, 1, 80, 0))
    assert short_contacts(left, distant, 100) is None

def test_styled_u_has_a_larger_body_than_an_identical_o_outline():
    pytest.importorskip("fontTools")
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.svgLib.path import parse_path
    from vanguard.handwriting import layout

    form = (["M4 50 L30 50 L30 70 L4 70 Z"], 36, 75)
    bank = {"у": [form], "о": [form]}
    style = dict(width=1, space=1, slopes=[0], breaks=.25)
    def height(letter):
        page = layout({"title": letter, "blocks": []}, bank, seed=41, style=style)[0]
        bounds = BoundsPen(None)
        for path, matrix in page:
            parse_path(path, TransformPen(bounds, matrix))
        return bounds.bounds[3]-bounds.bounds[1]
    assert height("у") > 1.05*height("о")

def test_angular_variant_straightens_handles_without_moving_endpoints():
    from vanguard.ink_letters import _bend_controls

    points = ((0, 10), (10, 0), (20, 10))
    result = _bend_controls("curveTo", points, (0, 0), .4)
    assert result[-1] == points[-1]
    assert result[0][1] < points[0][1]
    assert result[1][1] > points[1][1]
    assert _bend_controls("lineTo", ((20, 10),), (0, 0), .4) == ((20, 10),)
