"""Translate explicitly simulated writing states into renderer controls.

The coefficients are editable design heuristics. They do not measure psychology
or predict an individual writer's behavior.
"""

from .ink_shape import unit_value


def state_map(points):
    """Compile an authored timeline into shape, pace and direction controls."""
    if not isinstance(points, list) or not 2 <= len(points) <= 64:
        raise ValueError("State map requires 2..64 points")
    result = []
    for point in points:
        if not isinstance(point, dict):
            raise ValueError("State points must be objects")
        at, attention, haste, fatigue, tension = (
            unit_value(point.get(key), key) for key in ("at", "attention", "haste", "fatigue", "tension")
        )
        if result and at <= result[-1]["at"]:
            raise ValueError("State points must have increasing at values")

        def clamp(value):
            return round(max(0, min(1, value)), 4)

        result.append(dict(
            at=at, attention=attention, haste=haste, fatigue=fatigue, tension=tension,
            care=clamp(.38 + .62*attention - .32*haste - .23*fatigue - .12*tension),
            energy=clamp(.8 - .65*fatigue + .1*haste),
            roundness=clamp(.35 + .6*attention - .25*haste - .15*tension),
            joins=clamp(.58 + .28*haste - .16*attention - .19*fatigue),
            degrees=round(2.5*tension - 2*haste + 3*fatigue, 3),
        ))
    if result[0]["at"] != 0 or result[-1]["at"] != 1:
        raise ValueError("State map must start at 0 and end at 1")
    return {"points": result}


def state_preset(name):
    """Return editable fictional states. Values are illustrative, not empirical."""
    profiles = {
        "calm": [(0, .8, .15, .1, .1), (1, .75, .2, .2, .15)],
        "focused": [(0, .9, .15, .1, .2), (1, .85, .25, .2, .25)],
        "rushed": [(0, .55, .8, .25, .6), (1, .4, .9, .4, .7)],
        "tired": [(0, .5, .3, .65, .25), (1, .35, .35, .9, .3)],
        "variable": [(0, .8, .2, .1, .2), (.24, .95, .15, .15, .1),
                     (.52, .35, .8, .55, .6), (.73, .4, .65, .75, .5), (1, .7, .35, .6, .3)],
    }
    if name not in profiles:
        raise ValueError("Unknown writing state preset")
    keys = ("at", "attention", "haste", "fatigue", "tension")
    return [dict(zip(keys, row, strict=True)) for row in profiles[name]]
