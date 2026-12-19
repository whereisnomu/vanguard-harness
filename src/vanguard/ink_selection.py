"""Sample a coherent sequence of observed forms for one written word."""
from functools import lru_cache
import math

from .ink_style import stroke_contact


@lru_cache(maxsize=4096)
def _ends(paths, advance, baseline, forward=False):
    matrix = (1, 0, 0, 1, 0, -baseline)
    entry = stroke_contact(paths, matrix, 0, forward)
    exit_point = stroke_contact(paths, matrix, 1, forward)
    if exit_point:
        exit_point = (exit_point[0]-advance, exit_point[1], exit_point[2])
    return entry, exit_point


def _logsum(values):
    top = max(values)
    return top + math.log(sum(math.exp(value-top) for value in values))


def select_forms(keys, bank, style, recent, rng, care=None):
    """Sample jointly, favoring smooth joins while retaining observed variants."""
    if not keys:
        return []
    choices, forwards, transitions = [], [], []
    temperature = 2.8
    for pos, key in enumerate(keys):
        options = bank[key]
        start = style.get("reference_starts", {}).get(key, len(options))
        variant_start = style.get("variant_starts", {}).get(key, start)
        specimen_start = style.get("specimen_starts", {}).get(key, start)
        variant_start = min(variant_start, specimen_start)
        indices = list(range(len(options)))
        if len(indices) > 16:
            groups = [list(range(variant_start)), list(range(variant_start, specimen_start)),
                      list(range(specimen_start, start)), list(range(start, len(options)))]
            quotas = [16, 6, 6, 2]
            # Reserve space for each source, then fill unused places from remaining forms.
            selected = [rng.sample(group, min(quota, len(group)))
                        for group, quota in zip(groups, quotas, strict=True)]
            while sum(map(len, selected)) > 16:
                selected[0].pop()
            remaining = [i for group, chosen in zip(groups, selected, strict=True)
                         for i in group if i not in chosen]
            indices = sorted([i for group in selected for i in group]
                             + rng.sample(remaining, min(16-sum(map(len, selected)), len(remaining))))
        if key in style.get("specimen_starts", {}) and len(indices) > 1:
            indices = [i for i in indices if i != recent.get(key)] or indices
        forms = []
        for index in indices:
            paths, advance, baseline = options[index]
            entry, exit_point = (_ends(tuple(paths), advance, baseline,
                                       bool(style.get("forward_contacts")))
                                 if key.isalpha() and not key.isascii() else (None, None))
            forms.append((index, entry, exit_point))
        observed_count = sum(index < variant_start for index, *_ in forms)
        variant_count = sum(variant_start <= index < specimen_start for index, *_ in forms)
        specimen_count = sum(specimen_start <= index < start for index, *_ in forms)
        variant_penalty = 1.8 + temperature*math.log(max(1, variant_count/max(1, observed_count)))
        specimen_penalty = (1.5 + temperature*math.log(max(1, specimen_count/max(1, observed_count)))
                            if observed_count else 0)
        local = [-( (16 if key in style.get("specimen_starts", {}) else 2.8
                     ) if len(options) > 1 and recent.get(key) == f[0] else 0)
                 for f in forms]
        local = [(v - (6.5 if f[0] >= start else 0)
                  - (specimen_penalty if specimen_start <= f[0] < start else 0)
                  - (variant_penalty if variant_start <= f[0] < specimen_start else 0))/temperature
                 for v, f in zip(local, forms, strict=True)]
        # In mixed mode synthetic constructions supplement available source forms.
        # Give each source family a total prior independent of its sample count.
        stroke_start = style.get("stroke_starts", {}).get(key, len(options))
        original_count = sum(index < stroke_start for index, *_ in forms)
        synthetic_count = len(forms) - original_count
        if original_count and synthetic_count:
            penalty = math.log(4 * synthetic_count / original_count)
            local = [weight - penalty if form[0] >= stroke_start else weight
                     for weight, form in zip(local, forms, strict=True)]
        if care is not None and len(key) == 1 and key.isalpha() and not key.isascii() and len(forms) > 1:
            from .ink_care import form_dispersion

            deviations = form_dispersion([options[index] for index, *_ in forms])
            # Neater writing favors the common proportions of the available samples.
            local = [weight + ((1-care)*1.0 - 9*care**2)*deviation
                     for weight, deviation in zip(local, deviations, strict=True)]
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
    previous_te = recent.get("Т")
    for key, forms, index in zip(keys, choices, selected, strict=True):
        original = forms[index][0]
        if key == "Т":
            options = bank[key]
            if (previous_te is not None and previous_te < len(options)
                    and options[original][0] == options[previous_te][0]):
                alternatives = [i for i, form in enumerate(options)
                                if form[0] != options[previous_te][0]]
                observed = [i for i in alternatives
                            if i < style.get("variant_starts", {}).get(key, len(options))]
                if alternatives:
                    original = rng.choice(observed or alternatives)
            previous_te = original
        recent[key] = original
        result.append(bank[key][original])
    return result
