"""Trace filled pixel contours, including holes."""

def _contours(pixels):
    """Trace the boundaries of filled pixels, including holes."""
    edges = {}

    def edge(a, b):
        edges.setdefault(a, []).append(b)

    for x, y in pixels:
        if (x, y - 1) not in pixels:
            edge((x, y), (x + 1, y))
        if (x + 1, y) not in pixels:
            edge((x + 1, y), (x + 1, y + 1))
        if (x, y + 1) not in pixels:
            edge((x + 1, y + 1), (x, y + 1))
        if (x - 1, y) not in pixels:
            edge((x, y + 1), (x, y))
    directions = {(1, 0): 0, (0, 1): 1, (-1, 0): 2, (0, -1): 3}
    contours = []
    while edges:
        start = next(iter(edges))
        current, previous = start, None
        points = []
        while True:
            points.append(current)
            choices = edges[current]
            if previous is None:
                following = choices[0]
            else:
                direction = directions[(current[0] - previous[0], current[1] - previous[1])]

                def priority(point):
                    delta = (point[0] - current[0], point[1] - current[1])
                    turn = (directions[delta] - direction) % 4
                    return {1: 0, 0: 1, 3: 2, 2: 3}[turn]

                following = min(choices, key=priority)
            choices.remove(following)
            if not choices:
                del edges[current]
            previous, current = current, following
            if current == start:
                break
        if len(points) >= 4:
            # Remove points along straight runs.
            corners = []
            for i, point in enumerate(points):
                before, after = points[i - 1], points[(i + 1) % len(points)]
                if (point[0] - before[0]) * (after[1] - point[1]) != (
                        point[1] - before[1]) * (after[0] - point[0]):
                    corners.append(point)
            if len(corners) >= 3:
                contours.append(corners)
    return contours
