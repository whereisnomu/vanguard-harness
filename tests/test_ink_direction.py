import math

import pytest

from vanguard.ink_direction import DirectionMap


def test_generated_map_round_trips_and_is_bounded(tmp_path):
    direction = DirectionMap.generated(base=-4, spread=6, segments=8, seed=42)
    assert direction.as_dict() == DirectionMap.generated(-4, 6, 8, 42).as_dict()
    assert all(-10 <= direction.at(i/100) <= 2 for i in range(101))
    path = tmp_path / "direction.json"
    direction.write(path)
    assert DirectionMap.read(path).as_dict() == direction.as_dict()
    with pytest.raises(FileExistsError):
        direction.write(path)


@pytest.mark.parametrize("points", [
    [], [{"at": 0, "degrees": 0}, {"at": 1, "degrees": math.nan}],
    [{"at": 0, "degrees": 0}, {"at": 1, "degrees": 19}],
    [{"at": 0, "degrees": 0}, {"at": 0, "degrees": 1}],
    [{"at": 0, "degrees": True}, {"at": 1, "degrees": 0}],
])
def test_invalid_direction_maps_are_rejected(points):
    with pytest.raises(ValueError):
        DirectionMap(points)


def test_direction_changes_rendered_geometry_without_changing_seed():
    from vanguard.handwriting import layout

    bank = {"а": [(["M4 45 Q20 40 24 75 L4 75 Z"], 30, 75)]}
    doc = {"title": "ааа", "blocks": [{"text": "ааа аа"}]}
    left = DirectionMap([{"at": 0, "degrees": -8}, {"at": 1, "degrees": -8}])
    right = DirectionMap([{"at": 0, "degrees": 8}, {"at": 1, "degrees": 8}])
    a = layout(doc, bank, seed=5, direction_map=left)
    b = layout(doc, bank, seed=5, direction_map=right)
    assert a != b
    assert a == layout(doc, bank, seed=5, direction_map=left)
    assert a[0][0][1][2] > b[0][0][1][2]


def test_direction_command_creates_readable_json(tmp_path, capsys):
    import json

    from vanguard.cli import main

    path = tmp_path / "map.json"
    assert main(["document", "ink-direction-map", "--output", str(path), "--base", "-3"]) == 0
    assert json.loads(capsys.readouterr().out) == DirectionMap.read(path).as_dict()
