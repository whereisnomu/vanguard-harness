"""Measure restrained line variation from labeled horizontal pen marks."""
import math
import statistics
from pathlib import Path


def sample_lines(rows, directory):
    from PIL import Image

    if not isinstance(rows, list) or len(rows) > 40:
        raise ValueError("Expected at most 40 labeled pen lines")
    result = []
    for row in rows:
        path = (Path(directory) / row["image"]).resolve()
        if not path.is_relative_to(Path(directory).resolve()):
            raise ValueError("Keep scans beside the map")
        start, end = row["start"], row["end"]
        x0, y0 = start
        x1, y1 = end
        radius = row.get("radius", 5)
        if not (x1 > x0 and 1 <= radius <= 15 and abs((y1-y0)/(x1-x0)) < .5):
            raise ValueError("Pen line must run left to right with a modest slope")
        with Image.open(path) as source:
            if source.width*source.height > 40000000:
                raise ValueError("Scan exceeds 40 megapixels")
            if not (0 <= x0 < x1 < source.width and radius <= min(y0, y1)
                    and max(y0, y1)+radius < source.height):
                raise ValueError("Pen line lies outside the scan")
            image = source.convert("L")
        centers, widths, densities = [], [], []
        threshold = row.get("threshold", 150)
        for i in range(17):
            t = i/16
            x, expected = round(x0+t*(x1-x0)), y0+t*(y1-y0)
            runs, run = [], []
            for y in range(round(expected)-radius, round(expected)+radius+1):
                if image.getpixel((x, y)) < threshold:
                    run.append(y)
                elif run:
                    runs.append(run)
                    run = []
            if run:
                runs.append(run)
            if not runs:
                centers.append(None)
                widths.append(None)
                densities.append(None)
                continue
            run = min(runs, key=lambda a: abs(statistics.mean(a)-expected))
            centers.append(statistics.mean(run))
            widths.append(len(run))
            densities.append(statistics.median(255-image.getpixel((x, y)) for y in run))
        valid = [i for i, center in enumerate(centers) if center is not None]
        if len(valid) < 12:
            continue
        def interpolate(values, index):
            a = max((i for i in valid if i <= index), default=valid[0])
            b = min((i for i in valid if i >= index), default=valid[-1])
            return values[a] if a == b else values[a]+(values[b]-values[a])*(index-a)/(b-a)
        centers = [interpolate(centers, i) for i in range(17)]
        widths = [interpolate(widths, i) for i in range(17)]
        densities = [interpolate(densities, i) for i in range(17)]
        typical = max(1, statistics.median(widths))
        offsets = [(v-(centers[0]+i/16*(centers[-1]-centers[0])))/typical
                   for i, v in enumerate(centers)]
        # Smooth scan noise and keep the endpoints fixed.
        offsets = [0, *[statistics.median(offsets[i-1:i+2]) for i in range(1, 16)], 0]
        if not all(math.isfinite(v) for v in offsets):
            continue
        density = max(1, statistics.median(densities))
        profile = {"offsets": [round(max(-2, min(2, v)), 3) for v in offsets],
                   "widths": [round(max(.7, min(1.4, w/typical)), 3) for w in widths],
                   "tones": [round(max(.75, min(1.25, d/density)), 3) for d in densities]}
        from .ink_cross_section import measure_cross_sections
        detail = measure_cross_sections(image, start, end, radius, threshold)
        if detail:
            profile["detail"] = detail
        result.append(profile)
    return result
