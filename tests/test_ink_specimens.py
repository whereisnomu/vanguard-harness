import random

import pytest


def test_specimens_remain_separate_from_observed_and_reference(tmp_path):
    from vanguard.ink_specimens import add_specimens

    path = tmp_path / "generated.svg"
    path.write_text('<svg xmlns="http://www.w3.org/2000/svg" data-origin="imagegen-synthetic">'
                    '<symbol data-text="КПД"><path d="M1 1 L20 1 L20 20 Z"/></symbol>'
                    '</svg>', encoding="utf-8")
    bank = {"КПД": [(["M1 1 L2 2 Z"], 30, 75)]}
    starts = add_specimens(bank, [path])
    assert starts == {"КПД": 1}
    assert len(bank["КПД"]) == 2


def test_specimens_require_synthetic_provenance(tmp_path):
    from vanguard.ink_specimens import add_specimens

    path = tmp_path / "unknown.svg"
    path.write_text('<svg xmlns="http://www.w3.org/2000/svg">'
                    '<symbol data-text="а"><path d="M1 1 L20 1 L20 20 Z"/></symbol>'
                    '</svg>', encoding="utf-8")
    with pytest.raises(ValueError, match="provenance"):
        add_specimens({}, [path])


def test_generated_word_variants_are_used_without_immediate_repetition():
    from vanguard.ink_selection import select_forms

    forms = [([f"M{i+1} 60 L20 70 Z"], 40, 75) for i in range(3)]
    bank = {"КПД": forms}
    style = {"specimen_starts": {"КПД": 0}}
    recent = {}
    rng = random.Random(12)
    previous = None
    seen = set()
    for _ in range(100):
        current = select_forms(["КПД"], bank, style, recent, rng)[0][0][0]
        seen.add(current)
        assert current != previous
        previous = current
    assert len(seen) == 3

def test_image_generated_pairs_can_replace_only_synthetic_fallbacks():
    from vanguard.handwriting import _segments

    keys = ["ля", "л", "я"]
    assert list(_segments("ля", keys, synthetic={"ля"})) == ["л", "я"]
    assert list(_segments("ля", keys, synthetic={"ля"}, preferred={"ля"})) == ["ля"]


def test_group_fitting_preserves_baseline_and_limits_scaling():
    pytest.importorskip("fontTools")
    from vanguard.ink_specimens import _fit_group

    paths, advance, baseline = _fit_group((["M4 40 L20 75 L4 75 Z"], 30, 75), 500)
    assert advance == pytest.approx(54)
    assert baseline == 75
    assert "75" in paths[0]
