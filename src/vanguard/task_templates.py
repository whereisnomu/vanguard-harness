"""Read bundled task request templates."""

import json
from importlib.resources import files


def templates():
    return json.loads(files("vanguard").joinpath("assets/task-templates.json").read_text(encoding="utf-8"))
