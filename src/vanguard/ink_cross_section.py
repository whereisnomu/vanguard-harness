"""Measure grayscale cross sections of an annotated pen line."""
import math
import statistics


def _pixel(image, x, y):
    if not (0 <= x < image.width-1 and 0 <= y < image.height-1):
        return 255
    left, top = int(x), int(y)
    fx, fy = x-left, y-top
    upper = (1-fx)*image.getpixel((left, top))+fx*image.getpixel((left+1, top))
    lower = (1-fx)*image.getpixel((left, top+1))+fx*image.getpixel((left+1, top+1))
    return (1-fy)*upper+fy*lower


def _smooth(values):
    return [values[0], *[statistics.median(values[i-1:i+2])
                         for i in range(1, len(values)-1)], values[-1]]


def measure_cross_sections(image, start, end, radius, threshold, count=65):
    """Estimate center, effective width and darkness along a line in a grayscale scan."""
    x0, y0 = start
    dx, dy = end[0]-x0, end[1]-y0
    length = math.hypot(dx, dy)
    if not length or count < 3 or radius < 2:
        return None
    nx, ny = -dy/length, dx/length
    steps = round(radius*2)
    positions = [i/2 for i in range(-steps, steps+1)]
    centers, widths, tones = [], [], []
    for i in range(count):
        t = i/(count-1)
        x, y = x0+dx*t, y0+dy*t
        values = [_pixel(image, x+nx*u, y+ny*u) for u in positions]
        background = statistics.median(values[:2]+values[-2:])
        runs, run = [], []
        for j, value in enumerate(values):
            if value < min(threshold, background-12):
                run.append(j)
            elif run:
                runs.append(run)
                run = []
        if run:
            runs.append(run)
        if not runs:
            centers.append(None)
            widths.append(None)
            tones.append(None)
            continue
        selected = min(runs, key=lambda r: abs(statistics.mean(positions[j] for j in r)))
        indices = range(max(0, selected[0]-1), min(len(values), selected[-1]+2))
        weights = [(j, max(0, background-values[j])) for j in indices]
        mass = sum(w for _, w in weights)
        if not mass:
            centers.append(None)
            widths.append(None)
            tones.append(None)
            continue
        center = sum(positions[j]*w for j, w in weights)/mass
        strongest = sorted((w for _, w in weights), reverse=True)[:3]
        tone = max(1, statistics.mean(strongest))
        centers.append(center)
        widths.append(mass*.5/tone)
        tones.append(tone)
    valid = [i for i, center in enumerate(centers) if center is not None]
    if len(valid) < count*.75:
        return None

    def fill(values, i):
        a = max((j for j in valid if j <= i), default=valid[0])
        b = min((j for j in valid if j >= i), default=valid[-1])
        return values[a] if a == b else values[a]+(values[b]-values[a])*(i-a)/(b-a)

    centers, widths, tones = ([fill(values, i) for i in range(count)]
                              for values in (centers, widths, tones))
    typical_width = max(.5, statistics.median(widths))
    typical_tone = max(1, statistics.median(tones))
    offsets = [(v-(centers[0]+i/(count-1)*(centers[-1]-centers[0])))/typical_width
               for i, v in enumerate(centers)]
    offsets = _smooth(offsets)
    widths, tones = _smooth(widths), _smooth(tones)
    return {"offsets": [round(max(-2, min(2, v)), 3) for v in offsets],
            "widths": [round(max(.6, min(1.5, v/typical_width)), 3) for v in widths],
            "tones": [round(max(.75, min(1.25, v/typical_tone)), 3) for v in tones]}
