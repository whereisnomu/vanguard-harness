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


def pen_stroke(points, width, rng, pressure=None):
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
    left, right = [], []
    distance = 0
    for i, p in enumerate(samples):
        if i:
            distance += math.dist(p, samples[i-1])
        a, b = samples[max(0, i-1)], samples[min(len(samples)-1, i+1)]
        dx, dy = b[0]-a[0], b[1]-a[1]
        length = math.hypot(dx, dy) or 1
        taper = min(1, .72+i*.14, .72+(len(samples)-1-i)*.14)
        measured = _sample(pressure, i/max(len(samples)-1, 1)) if pressure else 1
        radius = width/2 * taper * (1 + .10*math.sin(phase+distance/21)
                                      + .035*math.sin(distance/7+phase)) * measured
        nx, ny = -dy/length*radius, dx/length*radius
        left.append((p[0]+nx, p[1]+ny))
        right.append((p[0]-nx, p[1]-ny))
    outline = left + right[::-1]
    parts = [f"M{outline[0][0]:.3f} {outline[0][1]:.3f}"]
    for _, a, b, end in _spline(outline, closed=True):
        parts.append(f"C{a[0]:.3f} {a[1]:.3f} {b[0]:.3f} {b[1]:.3f} {end[0]:.3f} {end[1]:.3f}")
    return " ".join(parts) + "Z"


def bowed_line(start, end, rng, anchors=(), roughness=.65, profile=None):
    """Keep anchors exact while introducing a slow, bounded bend between them."""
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
