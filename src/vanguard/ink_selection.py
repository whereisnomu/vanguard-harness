"""Sample a coherent sequence of observed forms for one written word."""
from functools import lru_cache
import math

from .ink_style import stroke_contact


@lru_cache(maxsize=4096)
def _ends(paths, advance, baseline):
    matrix = (1, 0, 0, 1, 0, -baseline)
    entry = stroke_contact(paths, matrix, 0)
    exit_point = stroke_contact(paths, matrix, 1)
    if exit_point:
        exit_point = (exit_point[0]-advance, exit_point[1], exit_point[2])
    return entry, exit_point


def _logsum(values):
    top = max(values)
    return top + math.log(sum(math.exp(value-top) for value in values))


def select_forms(keys, bank, style, recent, rng):
    """Sample jointly, favoring smooth joins while retaining observed variants."""
    if not keys:
        return []
    choices, forwards, transitions = [], [], []
    temperature = 2.8
    for pos, key in enumerate(keys):
        options = bank[key]
        start = style.get("reference_starts", {}).get(key, len(options))
        indices = list(range(len(options)))
        if len(indices) > 16:
            observed = list(range(start))
            reference = list(range(start, len(options)))
            keep = min(2, len(reference))
            indices = sorted(rng.sample(observed, min(16-keep, len(observed)))
                             + rng.sample(reference, keep))
        forms = []
        for index in indices:
            paths, advance, baseline = options[index]
            entry, exit_point = (_ends(tuple(paths), advance, baseline)
                                 if key.isalpha() and not key.isascii() else (None, None))
            forms.append((index, entry, exit_point))
        local = [-( (2.8 if len(options) > 1 and recent.get(key) == f[0] else 0)
                    + (6.5 if f[0] >= start else 0) )/temperature for f in forms]
        if not pos:
            forwards.append(local)
        else:
            previous_key = keys[pos-1]
            pair = (previous_key[-1]+key[0]).lower()
            joins = (previous_key.isalpha() and key.islower()
                     and not previous_key.isascii() and not key.isascii())
            from .ink_connections import ConnectionModel
            model = style.get("connection_model") or ConnectionModel(style)
            probability = model.probability(pair) if joins else 0
            matrix = []
            for old_index, _, tail in choices[-1]:
                row = []
                for index, head, _ in forms:
                    cost = 0
                    if joins:
                        if head and tail:
                            dx, dy = head[0]-tail[0], head[1]-tail[1]
                            cost = .5*abs(dx-4) + .8*abs(dy) + 3*abs(head[2]-tail[2])
                            cost += 1.2*max(0, -dx)
                        else:
                            cost = 12
                        cost = min(cost, 30)*min(.95, .36+.65*probability)
                    if key == previous_key and index == old_index:
                        cost += 3
                    row.append(-cost/temperature)
                matrix.append(row)
            transitions.append(matrix)
            forwards.append([local[j] + _logsum([forwards[-1][i]+matrix[i][j]
                             for i in range(len(choices[-1]))]) for j in range(len(forms))])
        choices.append(forms)

    def sample(log_weights):
        top = max(log_weights)
        return rng.choices(range(len(log_weights)),
                           weights=[math.exp(v-top) for v in log_weights], k=1)[0]

    selected = [sample(forwards[-1])]
    for pos in range(len(keys)-2, -1, -1):
        next_index = selected[-1]
        selected.append(sample([value+transitions[pos][i][next_index]
                                for i, value in enumerate(forwards[pos])]))
    selected.reverse()
    result = []
    for key, forms, index in zip(keys, choices, selected, strict=True):
        original = forms[index][0]
        recent[key] = original
        result.append(bank[key][original])
    return result
