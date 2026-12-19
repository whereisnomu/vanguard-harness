import json

import pytest


def test_atlas_builds_labeled_vector_variants_and_reports_proxies(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    pytest.importorskip("fontTools")
    from PIL import ImageDraw
    from vanguard.handwriting import load_glyphs
    from vanguard.ink_atlas import build_atlas, select_atlas

    image = Image.new("RGB", (240, 100), "white")
    draw = ImageDraw.Draw(image)
    for x in (20, 140):
        draw.line([(x, 65), (x+12, 25), (x+30, 65)], fill=(20, 30, 100), width=5)
    image.save(tmp_path / "sheet.png")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"version": 1, "origin": "imagegen", "sheets": [
        {"image": "sheet.png", "kind": "letters", "mode": "slant", "rows": [["а", "б"]]}
    ]}, ensure_ascii=False), encoding="utf-8")
    output = tmp_path / "atlas"
    result = build_atlas(manifest, output, variants=5, seed=7)
    assert result["counts"]["letters"] == 10
    bank = load_glyphs(output / "letters.svgz")
    assert len(bank["а"]) == len(bank["б"]) == 5
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    assert report["origin"] == "imagegen-derived"
    assert report["sources"][0]["metrics"]["slant_proxy_deg"] is not None
    assert len(set(tuple(form[0]) for form in bank["а"])) == 5
    selected, keys = select_atlas([output / "letters.svgz"], mode="all", slant=20, seed=3)
    assert set(keys) == {"а", "б"} and len(selected["а"]) <= 12
    with pytest.raises(ValueError):
        build_atlas(manifest, output, variants=5)


def test_atlas_rejects_bad_manifest_and_slant(tmp_path):
    from vanguard.ink_atlas import build_atlas, select_atlas

    manifest = tmp_path / "bad.json"
    manifest.write_text('{"version": 1, "origin": "imagegen", "sheets": []}', encoding="utf-8")
    with pytest.raises(ValueError):
        build_atlas(manifest, tmp_path / "out")
    with pytest.raises(ValueError):
        select_atlas([], slant=90)
    with pytest.raises(ValueError):
        select_atlas([], stroke_width=float("nan"))


def test_phrase_atlas_preview_and_natural_render(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    pytest.importorskip("fontTools")
    pytest.importorskip("matplotlib")
    from PIL import ImageDraw
    from vanguard.handwriting import layout, load_glyphs
    from vanguard.ink_atlas import build_atlas, preview_atlas, preview_sources, select_atlas
    from vanguard.ink_pace import MoodMap

    image = Image.new("RGB", (240, 100), "white")
    draw = ImageDraw.Draw(image)
    for x in (20, 70, 140, 190):
        draw.line([(x, 65), (x+12, 25), (x+30, 65)], fill="#142664", width=5)
    image.save(tmp_path/"sheet.png")
    manifest = tmp_path/"manifest.json"
    manifest.write_text(json.dumps({"version": 1, "origin": "imagegen", "sheets": [
        {"image": "sheet.png", "kind": "phrases", "mode": "focused", "rows": [["аб ба", "ба аб"]]}
    ]}, ensure_ascii=False), encoding="utf-8")
    bank_dir = tmp_path/"bank"
    build_atlas(manifest, bank_dir, variants=4, seed=3)
    bank = load_glyphs(bank_dir/"phrases.svgz")
    assert len(bank["аб ба"]) == 4
    preview_atlas(bank_dir/"phrases.svgz", tmp_path/"preview.png", ["аб ба"], columns=2)
    preview_sources(manifest, tmp_path/"sources")
    assert (tmp_path/"preview.png").is_file() and (tmp_path/"sources/sheet-01.png").is_file()
    profiles = {}
    selected, keys = select_atlas([bank_dir/"phrases.svgz"], profiles=profiles, dynamic=True)
    assert len(profiles["аб ба"]) == len(selected["аб ба"])
    base = {"а": [(["M4 35 L25 35 L25 75 L4 75 Z"], 32, 75)],
            "б": [(["M4 35 L25 35 L25 75 L4 75 Z"], 32, 75)], **selected}
    style = dict(width=1, space=1, slopes=[0], breaks=.2, atlas_keys=keys,
                 atlas_starts={key: 0 for key in keys}, atlas_profiles=profiles,
                 atlas_targets=dict(slant=0, weight=1.1, stroke_width=None))
    page = layout({"title": "аб ба", "blocks": []}, base, style=style,
                  natural_ink=True, mood_map=MoodMap.constant_care(80))
    assert len(page[0]) >= 1
    # A phrase is one outline, including its internal space.
    assert len(page[0]) == 1


def test_math_strokes_fill_common_symbols_and_keep_existing_forms():
    pytest.importorskip("fontTools")
    pytest.importorskip("matplotlib")
    from vanguard.handwriting import _ink_math
    from vanguard.ink_math_strokes import add_math_strokes
    import random

    original = [(["M0 0 L5 5 Z"], 10, 75)]
    bank = {"Т": original, "м": original, "М": original, "С": original}
    add_math_strokes(bank)
    assert bank["Т"] is original and bank["T"] is original
    assert len(bank["ν"]) == 4 and len(set(tuple(x[0]) for x in bank["ν"])) == 4
    result = _ink_math(r"\eta=1-\frac{T_2}{T_1}", 22, bank, random.Random(1),
                       lambda key, forms: forms[0], handwritten_rules=True)
    assert result is not None
    assert any("C" in path for path, _ in result[0])


def test_v2_adapter_accepts_handwritten_fraction_rules():
    pytest.importorskip("fontTools")
    pytest.importorskip("matplotlib")
    from handwriting_ink_v2.graph_formula import layout_document

    bank = {c: [(["M10 40 L20 40 L20 70 L10 70 Z"], 40, 75)] for c in "ab"}
    doc = {"title": "a", "blocks": [{"math": r"\frac{a}{b}"}]}
    pages = layout_document(doc, bank, seed=7, natural_ink=True,
                            style=dict(width=1, space=1, slopes=[0], breaks=.2))
    assert pages and pages[0]


def test_manifest_exclusions_and_path_containment(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    from PIL import ImageDraw
    from vanguard.ink_atlas import build_atlas

    image = Image.new("RGB", (240, 100), "white")
    draw = ImageDraw.Draw(image)
    for x in (20, 140):
        draw.line([(x, 65), (x+12, 25), (x+30, 65)], fill="navy", width=5)
    image.save(tmp_path/"sheet.png")
    manifest = tmp_path/"manifest.json"
    sheet = {"image": "sheet.png", "kind": "letters", "mode": "neutral",
             "rows": [["а", "б"]], "exclude": [[1, 2]]}
    def write():
        manifest.write_text(json.dumps({"version": 1, "origin": "imagegen", "sheets": [sheet]},
                                       ensure_ascii=False), encoding="utf-8")
    write()
    assert build_atlas(manifest, tmp_path/"bank", variants=1)["counts"]["letters"] == 1
    sheet["image"] = "../outside.png"
    write()
    with pytest.raises(ValueError, match="inside"):
        build_atlas(manifest, tmp_path/"other", variants=1)


@pytest.mark.parametrize("formula_layout", ["legacy", "v2"])
def test_generated_review_runs_auditor_and_records_calibration(tmp_path, monkeypatch, formula_layout):
    Image = pytest.importorskip("PIL.Image")
    pytest.importorskip("fontTools")
    pytest.importorskip("matplotlib")
    from PIL import ImageDraw
    from vanguard.handwriting import generate_handwriting
    from vanguard.ink_atlas import build_atlas

    image = Image.new("RGB", (240, 100), "white")
    draw = ImageDraw.Draw(image)
    for x in (20, 140):
        draw.line([(x, 65), (x+12, 25), (x+30, 65)], fill="#142664", width=5)
    image.save(tmp_path/"sheet.png")
    manifest = tmp_path/"manifest.json"
    manifest.write_text(json.dumps({"version": 1, "origin": "imagegen", "sheets": [
        {"image": "sheet.png", "kind": "letters", "mode": "neutral", "rows": [["а", "б"]]}
    ]}, ensure_ascii=False), encoding="utf-8")
    build_atlas(manifest, tmp_path/"bank", variants=3)
    glyphs = tmp_path/"glyphs.svg"
    glyphs.write_text('<svg xmlns="http://www.w3.org/2000/svg">'
                      '<symbol data-text="а" data-advance="35"><path d="M4 35 L25 35 L25 75 L4 75 Z"/></symbol>'
                      '<symbol data-text="б" data-advance="35"><path d="M4 35 L25 35 L25 75 L4 75 Z"/></symbol>'
                      '</svg>', encoding="utf-8")
    style = tmp_path/"style.svg"
    style.write_text("""<svg xmlns="http://www.w3.org/2000/svg"
                     data-style='{ "width": 1, "space": 1, "slopes": [0], "breaks": 0.2 }'>
                     <symbol data-text="а" data-advance="35"><path d="M4 35 L25 35 L25 75 L4 75 Z"/></symbol>
                     </svg>""",
                     encoding="utf-8")
    doc = tmp_path/"doc.json"
    doc.write_text(json.dumps({"title": "аб ба аб", "blocks": [{"math": r"\eta=1"}]},
                              ensure_ascii=False), encoding="utf-8")
    from vanguard import ink_graph_v2
    calls = []
    original = ink_graph_v2.layout_document

    def capture(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(ink_graph_v2, "layout_document", capture)
    outputs = generate_handwriting(doc, glyphs, tmp_path/"result", ["svg"], style=style,
                                   natural_ink=True, atlas_banks=[tmp_path/"bank/letters.svgz"],
                                   legibility_audit=True, ink_report=True, fit_analyzers=True, dpi=72,
                                   formula_layout=formula_layout)
    review = tmp_path/"result-legibility"
    assert str(review) in outputs
    report = json.loads((review/"report/report.json").read_text(encoding="utf-8"))
    assert report["summary"]["errors"] == 0
    calibration = json.loads((review/"calibration.json").read_text(encoding="utf-8"))
    assert calibration["after"] <= calibration["before"]
    assert (review/"manifest.json").is_file()
    fit = json.loads((tmp_path/"result-fit-report.json").read_text(encoding="utf-8"))
    assert fit["final"]["loss"] <= fit["initial"]["loss"]
    assert fit["final"]["lines"] and len(fit["attempts"]) <= 10
    if formula_layout == "v2":
        assert len(calls) >= 1 + len(fit["attempts"])
    else:
        assert not calls


def test_fit_controls_are_bounded():
    from vanguard.ink_fit import next_controls

    controls = next_controls({}, dict(median_slant_error=90, median_width_ratio=.1,
                                      median_regularity_ratio=20))
    assert controls["fit_slant"] == 12
    assert .6 <= controls["fit_pressure"] <= 1.6
    assert .6 <= controls["fit_jitter"] <= 1.5


def test_atlas_influence_controls_source_family():
    import random

    from vanguard.ink_selection import select_forms

    base = (["M0 0 L1 1 Z"], 10, 75)
    generated = (["M0 0 L2 2 Z"], 10, 75)
    bank = {"а": [base, generated]}
    for influence, expected in ((0, base), (1, generated)):
        style = dict(atlas_starts={"а": 1}, atlas_influence=influence)
        assert select_forms(["а"], bank, style, {}, random.Random(42)) == [expected]


def test_readable_atlas_enlarges_small_word_forms():
    from vanguard.ink_proportions import readable_atlas

    item = (["M4 27 L25 27 L25 75 L4 75 Z"], (.22, 0, 0, .22, 0, -16.5), 7, 0, "слово")
    result = readable_atlas([item], 22, {"слово"})[0]
    assert result[1][3] > item[1][3]
    assert result[1][3]*27 + result[1][5] == pytest.approx(-22)
