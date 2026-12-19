"""Pure projective geometry for mapping a worksheet to a photograph."""

import math


def _quad(points):
    if not isinstance(points, (tuple, list)) or len(points) != 4:
        raise ValueError("Expected four ordered corners")
    result = []
    for p in points:
        if (
            not isinstance(p, (tuple, list))
            or len(p) != 2
            or any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 1e6 for v in p)
        ):
            raise ValueError("Expected finite bounded coordinates")
        result.append(tuple(float(v) for v in p))
    crosses = []
    for i in range(4):
        a, b, c = (result[(i + j) % 4] for j in range(3))
        crosses.append((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]))
    if not (all(v > 1e-6 for v in crosses) or all(v < -1e-6 for v in crosses)):
        raise ValueError("Corners must form a nondegenerate convex quadrilateral")
    return result


def perspective_coefficients(output_corners, input_corners):
    """Return Pillow's eight output-to-input perspective coefficients.

    Both quadrilaterals use the same cyclic corner order, for example clockwise
    from top left. The returned transform maps output pixels to input pixels.
    """
    out, src = _quad(output_corners), _quad(input_corners)

    def winding(q):
        a, b, c = q[:3]
        return (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])

    if winding(out) * winding(src) < 0:
        raise ValueError("Corner order would mirror the image")
    rows = []
    for (x, y), (u, v) in zip(out, src):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y, u])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y, v])
    for col in range(8):
        pivot = max(range(col, 8), key=lambda r: abs(rows[r][col]))
        if abs(rows[pivot][col]) < 1e-10:
            raise ValueError("Unstable perspective transform")
        rows[col], rows[pivot] = rows[pivot], rows[col]
        divisor = rows[col][col]
        rows[col] = [v / divisor for v in rows[col]]
        for r in range(8):
            if r != col:
                factor = rows[r][col]
                rows[r] = [a - factor * b for a, b in zip(rows[r], rows[col])]
    result = tuple(row[8] for row in rows)
    if not all(math.isfinite(v) for v in result):
        raise ValueError("Unstable perspective transform")
    return result


def project(coefficients, point):
    """Map one point using Pillow-style perspective coefficients."""
    a, b, c, d, e, f, g, h = coefficients
    x, y = point
    denominator = g * x + h * y + 1
    if not math.isfinite(denominator) or abs(denominator) < 1e-10:
        raise ValueError("Point lies on the perspective horizon")
    return ((a * x + b * y + c) / denominator, (d * x + e * y + f) / denominator)
