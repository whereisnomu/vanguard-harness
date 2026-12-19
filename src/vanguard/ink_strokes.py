"""Restrained, continuous pen strokes for vector diagrams."""
import math


def _spline(points, closed=False):
    """Cubic Catmull–Rom segments through the supplied points."""
    n = len(points)
    result = []
    for i in range(n if closed else n - 1):
        p0 = points[(i-1) % n] if closed or i else points[0]
        p1, p2 = points[i], points[(i+1) % n]
        p3 = points[(i+2) % n] if closed or i+2 < n else points[-1]
        a = tuple(p1[k] + (p2[k]-p0[k])/6 for k in (0, 1))
        b = tuple(p2[k] - (p3[k]-p1[k])/6 for k in (0, 1))
        result.append((p1, a, b, p2))
    return result


def _point(segment, t):
    a, b, c, d = segment
    u = 1-t
    return tuple(u**3*a[k] + 3*u*u*t*b[k] + 3*u*t*t*c[k] + t**3*d[k] for k in (0, 1))


def _sample(values, t):
    position = min(len(values)-1, max(0, t*(len(values)-1)))
    i = int(position)
    j = min(i+1, len(values)-1)
    return values[i]+(values[j]-values[i])*(position-i)


def axis_position(points, coordinate, axis):
    """Interpolate the drawn axis so short tick marks meet its actual trace."""
    for a, b in zip(points, points[1:]):
        if min(a[axis], b[axis]) <= coordinate <= max(a[axis], b[axis]):
            span = b[axis]-a[axis]
            t = (coordinate-a[axis])/span if span else 0
            return tuple(a[k]+t*(b[k]-a[k]) for k in (0, 1))
    return min(points, key=lambda p: abs(p[axis]-coordinate))


def pen_stroke(points, width, rng, pressure=None, sampled=False, cap_start=True, cap_end=True):
    """Turn a pen trajectory into a gently varying filled outline."""
    if len(points) < 2 or width <= 0:
        raise ValueError("A pen stroke needs two points and a positive width")
    samples = []
    for segment in _spline(points):
        length = sum(math.dist(segment[i], segment[i+1]) for i in range(3))
        count = max(3, math.ceil(length/5))
        samples.extend(_point(segment, i/count) for i in range(count))
    samples.append(points[-1])
    phase = rng.uniform(0, 6.28)
    total_distance = sum(math.dist(a, b) for a, b in zip(samples, samples[1:])) or 1
    left, right = [], []
    distance = 0
    for i, p in enumerate(samples):
        if i:
            distance += math.dist(p, samples[i-1])
        a, b = samples[max(0, i-1)], samples[min(len(samples)-1, i+1)]
        dx, dy = b[0]-a[0], b[1]-a[1]
        length = math.hypot(dx, dy) or 1
        taper = min(1, .72+i*.14 if cap_start else 1,
                    .72+(len(samples)-1-i)*.14 if cap_end else 1)
        measured = _sample(pressure, distance/total_distance) if pressure else 1
        variation = 1 if sampled else (1 + .10*math.sin(phase+distance/21)
                                      + .035*math.sin(distance/7+phase))
        radius = width/2 * taper * variation * measured
        nx, ny = -dy/length*radius, dx/length*radius
        left.append((p[0]+nx, p[1]+ny))
        right.append((p[0]-nx, p[1]-ny))
    outline = left + right[::-1]
    parts = [f"M{outline[0][0]:.3f} {outline[0][1]:.3f}"]
    for _, a, b, end in _spline(outline, closed=True):
        parts.append(f"C{a[0]:.3f} {a[1]:.3f} {b[0]:.3f} {b[1]:.3f} {end[0]:.3f} {end[1]:.3f}")
    return " ".join(parts) + "Z"


def ink_core(points, width, rng, profile, dark, light):
    """Render a sampled ink core with small, overlapping changes in color."""
    distances = [0]
    for a, b in zip(points, points[1:]):
        distances.append(distances[-1]+math.dist(a, b))
    total = distances[-1] or 1
    dark_rgb = bytes.fromhex(dark.lstrip("#"))
    light_rgb = bytes.fromhex(light.lstrip("#"))
    result = []
    stride = max(1, math.ceil((len(points)-1)/8))
    for start in range(0, len(points)-1, stride):
        end = min(len(points)-1, start+stride)
        a, b = max(0, start-1), min(len(points)-1, end+1)
        t0, t1 = distances[a]/total, distances[b]/total
        pressure = [_sample(profile["widths"], t0+(t1-t0)*i/4) for i in range(5)]
        tone = _sample(profile["tones"], (t0+t1)/2)
        blend = max(0, min(1, (1.15-tone)/.4))
        color = "#" + "".join(f"{round(d+(light_channel-d)*blend):02x}"
                              for d, light_channel in zip(dark_rgb, light_rgb))
        path = pen_stroke(points[a:b+1], width, rng, pressure, True, a == 0, b == len(points)-1)
        result.append((path, color))
    return result


def surface_ink(points, width, rng, detail=None, dark="#162858", light="#344571"):
    """Layer a narrow, uneven ink core over the edge of a long pen stroke."""
    if detail is None:
        widths = [rng.uniform(.78, 1.23) for _ in range(9)]
        tones = [rng.uniform(.78, 1.15) for _ in range(9)]
        detail = {"widths": widths, "tones": tones}
    edge = pen_stroke(points, width, rng, detail["widths"], True)
    return [(edge, light), *ink_core(points, width*.52, rng, detail, dark, light)]


def nib_profile(points, rng, detail=None, *, expressive=False):
    """Model slow pressure changes along a drawn line in arc-length coordinates."""
    distances = [0]
    for a, b in zip(points, points[1:]):
        distances.append(distances[-1]+math.dist(a, b))
    total = distances[-1] or 1
    count = max(3, min(10, math.ceil(total/65)+1))
    knots = [rng.uniform(.52, 1.52) if expressive else rng.uniform(.72, 1.35)
             for _ in range(count)]
    angle = rng.uniform(-.7, .7)
    widths, tones = [], []
    segment = 0
    from bisect import bisect_right
    for i in range(65):
        t = i/64
        distance = t*total
        segment = min(len(points)-2, max(0, bisect_right(distances, distance)-1))
        a, b = points[segment], points[segment+1]
        direction = math.atan2(b[1]-a[1], b[0]-a[0])
        k = min(count-2, int(t*(count-1)))
        f = t*(count-1)-k
        f = f*f*(3-2*f)
        pressure = knots[k]*(1-f)+knots[k+1]*f
        # A small directional component follows the pen angle on the page.
        direction_factor = 1+(.25 if expressive else .17)*math.cos(2*(direction-angle))
        measured = _sample(detail["widths"], t) if detail else 1
        tone = _sample(detail["tones"], t) if detail else 1
        widths.append(max(.42 if expressive else .52, min(1.75 if expressive else 1.65,
                          pressure*direction_factor*(.65+.35*measured))))
        tones.append(max(.75, min(1.22, tone + .13*(1-pressure))))
    return {"widths": widths, "tones": tones}


def handwritten_ink(points, width, rng, detail=None, *, expressive=False):
    """Draw a diagram stroke with a pressure-varying blue ink body and core."""
    profile = nib_profile(points, rng, detail, expressive=expressive)
    body = pen_stroke(points, width, rng, profile["widths"], True)
    return [(body, "#273963"), *ink_core(points, width*.48, rng, profile,
                                      "#142349", "#415276")]


def _measured_line(start, end, rng, anchors, roughness, profile, scale):
    vertices = [start, *anchors, end]
    spans = [math.dist(a, b) for a, b in zip(vertices, vertices[1:])]
    total = sum(spans) or 1
    result, traveled = [start], 0
    for a, b, span in zip(vertices, vertices[1:], spans):
        if span < 1e-8:
            continue
        dx, dy = b[0]-a[0], b[1]-a[1]
        count = max(4, math.ceil(span/total*(len(profile)-1)))
        first = _sample(profile, traveled/total)
        last = _sample(profile, (traveled+span)/total)
        # A slow hand movement carries across each span of the stroke.
        bow = rng.choice((-1, 1))*rng.uniform(.42, .78)*roughness
        asymmetry = rng.uniform(-.18, .18)*roughness
        for i in range(1, count):
            t = i/count
            measured = _sample(profile, (traveled+t*span)/total) - ((1-t)*first+t*last)
            bend = math.sin(math.pi*t)*bow + math.sin(math.tau*t)*asymmetry
            offset = max(-roughness, min(roughness, measured*scale + bend))
            result.append((a[0]+t*dx-dy/span*offset, a[1]+t*dy+dx/span*offset))
        result.append(b)
        traveled += span
    return result


def bowed_line(start, end, rng, anchors=(), roughness=.65, profile=None, profile_scale=None):
    """Keep anchors exact while introducing a slow, bounded bend between them."""
    if profile and profile_scale is not None:
        return _measured_line(start, end, rng, anchors, roughness, profile, profile_scale)
    vertices = [start, *anchors, end]
    lengths = [math.dist(a, b) for a, b in zip(vertices, vertices[1:])]
    total = sum(lengths) or 1
    traveled = 0
    result = [start]
    for a, b, span in zip(vertices, vertices[1:], lengths):
        dx, dy = b[0]-a[0], b[1]-a[1]
        length = math.hypot(dx, dy)
        if length < 1e-8:
            continue
        count = max(4 if profile else 1, math.ceil(length/(35 if profile else 70)))
        bow = rng.uniform(-roughness, roughness) * (.35 if profile else 1)
        asymmetry = rng.uniform(-.45, .45)*roughness
        if profile:
            first = _sample(profile, traveled/total)
            last = _sample(profile, (traveled+span)/total)
        for i in range(1, count):
            t = i/count
            measured = 0
            if profile:
                # Use one trace along the whole line, correcting it at each exact anchor.
                measured = (_sample(profile, (traveled+t*span)/total)
                            - ((1-t)*first+t*last))*roughness*.8
            offset = (math.sin(math.pi*t)*(bow+measured)
                      + math.sin(math.tau*t)*asymmetry
                      + rng.uniform(-.08, .08)*roughness*math.sin(math.pi*t))
            result.append((a[0]+t*dx-dy/length*offset, a[1]+t*dy+dx/length*offset))
        result.append(b)
        traveled += span
    return result
