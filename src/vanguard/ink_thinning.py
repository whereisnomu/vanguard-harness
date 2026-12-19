"""Limit ink thinning while retaining connected strokes and endpoints."""


def thin_pixels(pixels, iterations):
    """Apply bounded Zhang–Suen thinning, protecting narrow strokes."""
    pixels = set(pixels)
    for _ in range(iterations):
        changed = False
        for phase in (0, 1):
            remove = set()
            for x, y in pixels:
                neighbors = [(x, y-1) in pixels, (x+1, y-1) in pixels,
                             (x+1, y) in pixels, (x+1, y+1) in pixels,
                             (x, y+1) in pixels, (x-1, y+1) in pixels,
                             (x-1, y) in pixels, (x-1, y-1) in pixels]
                # Keep narrow writing and small marks intact while reducing broad strokes.
                if not 5 <= sum(neighbors) <= 6:
                    continue
                if sum(not a and b for a, b in zip(neighbors, neighbors[1:]+neighbors[:1])) != 1:
                    continue
                north, _, east, _, south, _, west, _ = neighbors
                if phase == 0:
                    keep = (north and east and south) or (east and south and west)
                else:
                    keep = (north and east and west) or (north and south and west)
                if not keep:
                    remove.add((x, y))
            pixels.difference_update(remove)
            changed |= bool(remove)
        if not changed:
            break
    return pixels
