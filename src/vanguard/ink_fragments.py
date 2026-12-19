"""Extract cautiously aligned short groups from labeled cursive word crops."""
from collections import Counter


def width_model(samples):
    """Fit regularized character advances to observed word widths in x-height units."""
    words = [(word, width) for word, width in samples if len(word) >= 3 and word.isalpha()]
    letters = sorted(set("".join(word for word, _ in words)))
    widths = {letter: .65 for letter in letters}
    for _ in range(32):
        for letter in letters:
            numerator, denominator = 4*.65, 4
            for word, width in words:
                count = word.count(letter)
                if count:
                    other = sum(widths[c] for c in word if c != letter)
                    numerator += count*(width-other)
                    denominator += count*count
            widths[letter] = max(.25, min(1.45, numerator/denominator))
    return widths


def boundaries(ink, word, unit, widths):
    """Find low-ink cuts near predicted advances. Reject ambiguous vertical cuts."""
    if len(word) < 4 or ink.width < 4*len(word):
        return None
    projection = ink.point(lambda c: 255-c).getprojection()[0]
    weights = [widths.get(c, .65) for c in word]
    total = sum(weights)
    target = 0
    previous = {0: (0, [])}
    for i, weight in enumerate(weights[:-1], 1):
        target += weight/total*ink.width
        radius = max(2, round(unit*.32))
        candidates = range(max(1, round(target)-radius), min(ink.width, round(target)+radius+1))
        current = {}
        for cut in candidates:
            # A connecting line may cross a cut. A whole stem usually makes it unreliable.
            density = sum(projection[max(0, cut-1):cut+1])/max(2*unit, 1)
            if density > .28:
                continue
            best = None
            expected = weight/total*ink.width
            for last, (cost, path) in previous.items():
                distance = cut-last
                if distance < unit*.22:
                    continue
                score = cost + 2.8*density + .35*((cut-target)/radius)**2
                score += .5*((distance-expected)/max(expected, 1))**2
                if best is None or score < best[0]:
                    best = score, [*path, cut]
            if best:
                current[cut] = best
        if not current:
            return None
        previous = current
    feasible = [(cost, path) for last, (cost, path) in previous.items()
                if ink.width-last >= unit*.22]
    return [0, *min(feasible)[1], ink.width] if feasible else None


def fragments(words, folder, limit=120):
    """Return additional glyph entries. Word images and baselines remain local."""
    import re
    if limit <= 0:
        return []

    eligible = [(key, crop, unit, baseline) for key, crop, unit, baseline in words
                if re.fullmatch("[а-яё]{4,16}", key)]
    samples = [(key, crop.point(lambda c: 255-c).getbbox()[2] -
                crop.point(lambda c: 255-c).getbbox()[0], unit)
               for key, crop, unit, _ in eligible]
    model = width_model([(key, width/unit) for key, width, unit in samples])
    candidates = []
    observed_keys = {key for key, *_ in words}
    frequency = Counter(key[i:i+n] for key, *_ in eligible
                        for n in (2, 3) for i in range(len(key)-n+1))
    for key, crop, unit, baseline in eligible:
        bounds = crop.point(lambda c: 255-c).getbbox()
        left, _, right, _ = bounds
        word_image = crop.crop((left, 0, right, crop.height))
        cuts = boundaries(word_image, key, unit, model)
        if not cuts:
            continue
        for n in (2, 3):
            for i in range(len(key)-n+1):
                # Full observed words are already in the bank.
                if n == len(key):
                    continue
                part = key[i:i+n]
                if part in observed_keys:
                    continue
                piece = word_image.crop((cuts[i], 0, cuts[i+n], word_image.height))
                box = piece.point(lambda c: 255-c).getbbox()
                if not box:
                    continue
                _, top, _, bottom = box
                height = 31*(bottom-top)/unit
                descent = max(0, 31*(bottom-baseline)/unit)
                if not 10 <= height <= 70 or descent > min(height, 23):
                    continue
                cut_cost = sum(word_image.crop((cut-1, 0, cut+1, word_image.height)).histogram()[0]
                               for cut in (cuts[i], cuts[i+n]) if 0 < cut < word_image.width) / unit
                candidates.append((frequency[part], cut_cost, part, piece, height, descent, key))
    # Prefer frequent groups, with at most two observed variants per group.
    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
    counts, origins, result = Counter(), set(), []
    for _, _, key, image, height, descent, source in candidates:
        if counts[key] >= 2 or (key, source) in origins:
            continue
        origins.add((key, source))
        name = f"fragment-{len(result)}.png"
        image.save(folder / name)
        result.append(dict(text=key, image=name, height=height, descent=descent))
        counts[key] += 1
        if len(result) >= limit:
            break
    return result
