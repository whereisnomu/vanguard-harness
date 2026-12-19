import json
import math

import pytest


def test_roundness_changes_handles_and_corners_without_scaling():
    pytest.importorskip("fontTools")
    from vanguard.ink_shape import shape_outline

    path = "M4 35 Q18 18 28 40 L28 75 L4 75 Z"
    angular, rounded = (shape_outline(path, r) for r in (0, 1))
    assert angular != rounded
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.svgLib.path import parse_path

    def bounds(svg):
        pen = BoundsPen(None)
        parse_path(svg, pen)
        return pen.bounds

    assert bounds(angular) == pytest.approx(bounds(rounded), abs=3)
    assert "Q" in rounded and "Z" in rounded
    assert shape_outline(path, 1) == rounded
    with pytest.raises(ValueError):
        shape_outline(path, math.nan)


def test_shape_map_interpolates_and_rejects_bad_points(tmp_path):
    from vanguard.ink_shape import ShapeMap

    points = [{"at": 0, "roundness": 0, "joins": 1}, {"at": 1, "roundness": 1, "joins": 0}]
    shape = ShapeMap(points)
    assert shape.at(.5) == pytest.approx((.5, .5))
    path = tmp_path / "shape.json"
    path.write_text(json.dumps(shape.as_dict()), encoding="utf-8")
    assert ShapeMap.read(path).at(1) == (1, 0)
    with pytest.raises(ValueError):
        ShapeMap([points[0], points[0]])
    with pytest.raises(ValueError):
        ShapeMap([points[0], {"at": 1, "roundness": True, "joins": 0}])


def test_roundness_controls_rendered_outlines_at_fixed_care():
    pytest.importorskip("fontTools")
    from vanguard.handwriting import layout
    from vanguard.ink_pace import MoodMap

    bank = {"а": [(["M4 35 Q18 18 28 40 L28 75 L4 75 Z"], 35, 75)]}
    doc = {"title": "ааа", "blocks": []}
    style = {"width": 1, "space": 1, "slopes": [0], "breaks": .2}
    def render(roundness):
        return layout(doc, bank, seed=3, style=style, natural_ink=True,
                      mood_map=MoodMap.constant_care(50), roundness=roundness)

    assert render(0) == render(0)
    assert render(0)[0][0][0] != render(1)[0][0][0]
    # The readability guard may slightly reposition or enlarge a word after shaping.
    assert render(0)[0][0][1][0] == pytest.approx(render(1)[0][0][1][0], rel=.05)


def test_writing_scenarios_are_repeatable_and_readable_by_both_maps(tmp_path):
    from vanguard.ink_pace import MoodMap
    from vanguard.ink_shape import ShapeMap, writing_scenario

    data = writing_scenario("variable", seed=42)
    assert data == writing_scenario("variable", seed=42)
    assert data != writing_scenario("variable", seed=43)
    assert data != writing_scenario("deliberate", seed=42)
    path = tmp_path / "scenario.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    shape, mood = ShapeMap.read(path), MoodMap.read(path)
    assert shape.at(0)[0] > shape.at(.48)[0]
    assert mood.at(0) != mood.at(.48)
    with pytest.raises(ValueError):
        writing_scenario("unknown")


def test_state_map_controls_shape_pace_and_direction_without_inferring_emotion(tmp_path):
    from vanguard.ink_direction import DirectionMap
    from vanguard.ink_pace import MoodMap
    from vanguard.ink_shape import ShapeMap
    from vanguard.ink_state import state_map

    points = [{"at": 0, "attention": .9, "haste": .1, "fatigue": .1, "tension": .2},
              {"at": 1, "attention": .2, "haste": .8, "fatigue": .8, "tension": .7}]
    result = state_map(points)
    assert result["points"][0]["care"] > result["points"][1]["care"]
    assert result["points"][0]["roundness"] > result["points"][1]["roundness"]
    assert result["points"][0]["degrees"] != result["points"][1]["degrees"]
    path = tmp_path / "state.json"
    path.write_text(json.dumps(result), encoding="utf-8")
    assert ShapeMap.read(path).at(0)[0] > ShapeMap.read(path).at(1)[0]
    assert MoodMap.read(path).at(0)[1] > MoodMap.read(path).at(1)[1]
    assert DirectionMap.read(path).at(0) != DirectionMap.read(path).at(1)
    assert state_map(points) == result
    with pytest.raises(ValueError):
        state_map([points[0], dict(points[1], fatigue=2)])
    with pytest.raises(ValueError):
        state_map([points[1], points[0]])


def test_bank_report_measures_variants_without_personality_claims(tmp_path):
    pytest.importorskip("fontTools")
    from vanguard.ink_bank_report import bank_report

    source = tmp_path / "bank.svg"
    source.write_text('<svg xmlns="http://www.w3.org/2000/svg" data-origin="synthetic-test">'
                      '<symbol data-text="а" data-advance="40"><path d="M0 0 L20 0 L20 40 L0 40 Z"/></symbol>'
                      '<symbol data-text="а" data-advance="40"><path d="M0 0 L20 0 L20 40 L0 40 Z"/></symbol>'
                      '<symbol data-text="б" data-advance="40"><path d="M0 0 L30 0 L30 40 L0 40 Z"/></symbol>'
                      '</svg>', encoding="utf-8")
    report = bank_report(source)
    assert report["origin"] == "synthetic-test"
    assert report["keys"]["а"]["forms"] == 2
    assert report["keys"]["а"]["distinct_path_sets"] == 1
    assert report["keys"]["б"]["height"]["median"] == 40


def test_mixed_selection_prefers_source_forms():
    import random

    from vanguard.ink_selection import select_forms

    original = (["M0 0 L10 0 L10 40 Z"], 20, 75)
    synthetic = (["M0 0 L20 0 L20 40 Z"], 20, 75)
    bank = {"a": [original, synthetic, synthetic, synthetic, synthetic]}
    results = [select_forms(["a"], bank, {"stroke_starts": {"a": 1}}, {}, random.Random(i))[0]
               for i in range(300)]
    assert 20 < results.count(synthetic) < 100


def test_shape_bank_and_photo_import(tmp_path):
    pytest.importorskip("fontTools")
    Image = pytest.importorskip("PIL.Image")
    from PIL import ImageDraw
    from vanguard.handwriting import load_glyphs
    from vanguard.ink_photo import photo_bank
    from vanguard.ink_shape_bank import generate_shape_bank

    image = Image.new("RGB", (80, 80), "white")
    ImageDraw.Draw(image).line((20, 50, 40, 20, 55, 50), fill=(20, 35, 130), width=4)
    image.save(tmp_path / "scan.png")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"samples": [{"text": "а", "box": [10, 10, 70, 65]}]}), encoding="utf-8")
    bank = tmp_path / "photo.svg"
    assert photo_bank(tmp_path / "scan.png", manifest, bank)["samples"] == 1
    generated = tmp_path / "shapes.svgz"
    assert generate_shape_bank(bank, generated)["forms"] == 3
    assert len(load_glyphs(generated)["а"]) == 3
    with pytest.raises(ValueError):
        photo_bank(tmp_path / "scan.png", manifest, bank)


def test_stroke_families_change_construction_and_preserve_other_entries(tmp_path):
    pytest.importorskip("fontTools")
    from vanguard.ink_strokes_bank import CAPS, CURSIVE, PRINT, apply_stroke_bank, generate_stroke_bank
    from vanguard.handwriting import load_glyphs

    assert set(CURSIVE) == set(PRINT) and len(CURSIVE) == len(CAPS) == 33
    source = tmp_path / "source.svg"
    source.write_text('<svg xmlns="http://www.w3.org/2000/svg">'
                      '<symbol data-text="т"><path d="M4 45 Q20 35 30 45 L28 75 L4 75 Z"/></symbol>'
                      '</svg>', encoding="utf-8")
    output = tmp_path / "stroke.svgz"
    assert generate_stroke_bank(source, output, variants=1)["forms"] == 2
    original = load_glyphs(source)
    cursive = {key: list(value) for key, value in original.items()}
    printed = {key: list(value) for key, value in original.items()}
    apply_stroke_bank(cursive, output, "cursive")
    apply_stroke_bank(printed, output, "print")
    assert cursive["т"] != printed["т"]
    assert len(cursive["т"]) == len(printed["т"]) == 1
    mixed = {key: list(value) for key, value in original.items()}
    apply_stroke_bank(mixed, output, "mixed")
    assert len(mixed["т"]) == 3
