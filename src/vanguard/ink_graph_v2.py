"""Opt-in graph labels and math spacing using the existing vector renderer."""
import math
import random

from .handwriting import IDENTITY, _ink_math, _math_path, _mul
from . import ink_plot


def _bounds(item):
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.svgLib.path import parse_path
    d, matrix, *_ = item
    pen = BoundsPen(None)
    parse_path(d, TransformPen(pen, matrix))
    return pen.bounds


def _move(item, dx, dy, scale=1):
    d, matrix, *color = item
    return (d, _mul((scale, 0, 0, scale, dx, dy), matrix), *color)


def _union(items):
    boxes = [b for item in items if (b := _bounds(item))]
    if not boxes:
        return (0, 0, 0, 0)
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def _path(vertices, codes):
    from matplotlib.path import Path
    path = Path(vertices, codes)
    parts = []
    for values, code in path.iter_segments(curves=True, simplify=False):
        op = {Path.MOVETO: 'M', Path.LINETO: 'L', Path.CURVE3: 'Q',
              Path.CURVE4: 'C', Path.CLOSEPOLY: 'Z'}.get(code)
        if op:
            parts.append(op + ('' if op == 'Z' else ' '.join(f'{v:.5f}' for v in values)))
    return ' '.join(parts)


def _math_parts(value, size):
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextToPath
    if not isinstance(value, str) or not value.strip() or len(value) > 4000:
        raise ValueError('Expected a bounded nonempty math expression')
    if not math.isfinite(size) or size <= 0:
        raise ValueError('Expected positive finite size')
    glyphs, glyph_map, rects = TextToPath().get_glyphs_mathtext(
        FontProperties(family='DejaVu Sans', size=size), '$' + value + '$')
    factor = size / 100
    items = []
    for key, x, y, scale in glyphs:
        vertices, codes = glyph_map[key]
        items.append((_path(vertices, codes), (factor*scale, 0, 0, -factor*scale, factor*x, -factor*y)))
    for vertices, codes in rects:
        items.append((_path(vertices, codes), (factor, 0, 0, -factor, 0, 0)))
    return items, len(rects)


def _clearances_from_boxes(boxes, rule_count):
    if not rule_count:
        return []
    clear = []
    for i in range(len(boxes)-rule_count, len(boxes)):
        bar = boxes[i]
        if not bar:
            continue
        for j, box in enumerate(boxes):
            if i == j or not box or min(bar[2], box[2]) <= max(bar[0], box[0]):
                continue
            mid = (bar[1]+bar[3])/2
            other = (box[1]+box[3])/2
            if other < mid:
                clear.append((i, j, bar[1]-box[3]))
            elif other > mid:
                clear.append((i, j, box[1]-bar[3]))
    return clear


def _clearances(items, rule_count):
    if not rule_count:
        return []
    return _clearances_from_boxes([_bounds(item) for item in items], rule_count)


def _metrics(items, rules, size):
    gaps = _clearances(items, rules)
    return {'tight_rule_gaps': int(sum(gap < size*.12-1e-5 for _, _, gap in gaps)),
            'minimum_rule_gap': float(min(gap for _, _, gap in gaps)) if gaps else None,
            'rule_count': rules}


def _spread(items, rules, size, anchors=None):
    """Move whole glyphs and rules vertically, keeping their outlines intact."""
    if not rules:
        return items
    original = items
    boxes = [_bounds(item) for item in original]
    centers = anchors or [((box[1]+box[3])/2 if box else 0) for box in boxes]
    threshold = size*.12 - 1e-5
    def tight(delta):
        moved = [(box[0], box[1]+center*delta, box[2], box[3]+center*delta) if box else box
                 for box, center in zip(boxes, centers)]
        return any(gap < threshold for _, _, gap in _clearances_from_boxes(moved, rules))
    for step in range(40):
        delta = (1 + step*.035) - 1
        if not tight(delta):
            if not delta:
                return original
            return [_move(item, 0, center*delta) for item, center in zip(original, centers)]
    delta = (1 + 40*.035) - 1
    return [_move(item, 0, center*delta) for item, center in zip(original, centers)]


def formula(value, size=22, *, improved=True):
    """Return vector paths and measurements for standalone mathtext layout."""
    items, rules = _math_parts(value, size)
    before = _metrics(items, rules, size)
    if improved:
        items = _spread(items, rules, size)
    return {'paths': items, 'metrics': _metrics(items, rules, size), 'baseline': before}


def _call_ink_math(value, size, bank, rng, pick=None, **options):
    """Forward only keyword options that the installed renderer accepts."""
    from inspect import Parameter, signature
    try:
        parameters = signature(_ink_math).parameters
    except (TypeError, ValueError):
        parameters = {}
    if options and not any(p.kind == Parameter.VAR_KEYWORD for p in parameters.values()):
        options = {key: item for key, item in options.items() if key in parameters}
    return _ink_math(value, size, bank, rng, pick, **options)


def _spaced_ink_math(value, size, bank, rng, pick=None, **options):
    from .handwriting import _math_symbols
    ink = _call_ink_math(value, size, bank, rng, pick, **options)
    shape, symbols = _math_symbols(value, size)
    rules = len(shape.rects)
    if ink is None:
        # Match the layout callback contract even when the ink bank is incomplete.
        paths, rules = _math_parts(value, size)
        left, top, right, bottom = _union(paths)
        paths = [_move(item, -left, 0) for item in paths]
        width = right-left
        anchors = None
    else:
        paths, width, _, _ = ink
        if not rules:
            return ink
        # All paths belonging to a glyph must move together, even when the
        # writer's sample consists of multiple disjoint strokes.
        glyph_centers = [(float(x+em*.28), float(-y-em*.26)) for _, em, x, y in symbols]
        anchors = []
        for item in paths[:-rules]:
            box = _bounds(item)
            if not box or not glyph_centers:
                anchors.append(0)
                continue
            cx, cy = (box[0]+box[2])/2, (box[1]+box[3])/2
            _, gy = min(glyph_centers, key=lambda p: (p[0]-cx)**2 + (p[1]-cy)**2)
            anchors.append(gy)
        for item in paths[-rules:]:
            box = _bounds(item)
            anchors.append((box[1]+box[3])/2 if box else 0)
    paths = _spread(paths, rules, size, anchors)
    _, top, _, bottom = _union(paths)
    return paths, width, max(0, -top), max(0, bottom)


def layout_document(doc, bank, *, seed=0, size=22, **options):
    """Lay out a validated document with opt-in formula spacing.

    Use a private globals dictionary for this invocation. The legacy module and
    its defaults remain untouched, including during concurrent rendering.
    """
    from types import FunctionType
    from .handwriting import layout
    namespace = dict(layout.__globals__, _ink_math=_spaced_ink_math)
    adapted = FunctionType(layout.__code__, namespace, layout.__name__, layout.__defaults__, layout.__closure__)
    adapted.__kwdefaults__ = layout.__kwdefaults__
    return adapted(doc, bank, seed=seed, size=size, **options)


def render_document(input_path, bank, *, format='svg', plot=None, carnot=None, seed=0, size=22, **options):
    """Parse the public document schema and return rendered SVG pages or PDF bytes."""
    from .documents import parse_document
    from .handwriting import _pdf, _svg
    if format not in ('svg', 'pdf'):
        raise ValueError('format must be svg or pdf')
    doc = parse_document(input_path)
    pages = layout_document(doc, bank, seed=seed, size=size, **options)
    if plot is not None:
        pages.append(graph(*plot, bank=options.get('text_bank') or bank, seed=seed,
                           style=options.get('style'), natural_ink=options.get('natural_ink', False))['paths'])
    if carnot is not None:
        pages.append(carnot_graph(*carnot, bank=bank, seed=seed, style=options.get('style'),
                                  natural_ink=options.get('natural_ink', False))['paths'])
    return [_svg(page) for page in pages] if format == 'svg' else _pdf(pages)


def _number(value):
    if value == 0:
        return '0'
    s = repr(float(value))
    if s.endswith('.0'):
        s = s[:-2]
    if 'e' in s:
        mantissa, exp = s.split('e')
        return mantissa + r'\times 10^{' + str(int(exp)) + '}'
    return s


def _equation(m, b):
    term = {0: '', 1: 'x', -1: '-x'}.get(m, _number(m)+'x')
    if not term:
        return 'y='+_number(b)
    return 'y='+term+(('+' if b > 0 else '-')+_number(abs(b)) if b else '')


def _label(value, x, y, size, max_width=480, *, bank=None, rng=None):
    ink = _ink_math(value, size, bank, rng, lambda key, options: rng.choice(options)) if bank else None
    if ink:
        paths = ink[0]
    else:
        d, _, _, _, _ = _math_path(value, size)
        paths = [(d, IDENTITY)]
    left, _, right, _ = _union(paths)
    scale = min(1, max_width / max(right-left, 1))
    return [_move(item, x-left*scale, y, scale) for item in paths]


def _overlap(a, b):
    return max(0, min(a[2], b[2])-max(a[0], b[0])) * max(0, min(a[3], b[3])-max(a[1], b[1]))


def _header_metrics(labels):
    boxes = [_union(label) for label in labels]
    return {'overlap_area': float(sum(_overlap(a, b) for i, a in enumerate(boxes) for b in boxes[i+1:])),
            'clipped_labels': sum(b[0] < 0 or b[2] > 595 or b[1] < 0 or b[3] > 842 for b in boxes)}


def _draw_graph(m, b, n, c, *, bank, style, seed, natural_ink):
    """Use legacy plot coordinates and pen primitives with sparse, readable ticks."""
    from .ink_strokes import axis_position, bowed_line, handwritten_ink, pen_stroke, surface_ink
    rng = random.Random(seed)
    x, y = (c-b)/(m-n), m*((c-b)/(m-n))+b
    step = max(1, math.ceil(max(abs(x), max(0, b, c, y)-min(0, b, c, y))/10))
    left = math.floor((min(0, x)+max(0, x))/(2*step))-6
    low = math.floor((min(0, b, c, y)+max(0, b, c, y))/(2*step))-6
    def xy(a, h):
        return 58+40*(a/step-left), 652-40*(h/step-low)
    ox, oy = xy(0, 0)
    cx, cy = xy(x, y)
    page, occupied = [], []
    def stroke(points, width=1.35, color='#162858'):
        length = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
        if natural_ink and color == '#162858' and length > 12:
            page.extend((d, IDENTITY, shade) for d, shade in handwritten_ink(points, width*1.4, rng))
        else:
            page.append((pen_stroke(points, width, rng), IDENTITY, color))
    def line(a, z, width, anchors=(), roughness=.65):
        profiles = style.get('pen_lines', []) if style else []
        profile = rng.choice(profiles) if profiles and math.dist(a, z) > 80 else None
        detail = profile.get('detail') if profile else None
        trace = detail or profile
        points = bowed_line(a, z, rng, anchors, roughness, trace['offsets'] if trace else None,
                            width if detail else None)
        if math.dist(a, z) > 80:
            paths = (handwritten_ink(points, width*1.4, rng, detail) if natural_ink else
                     surface_ink(points, width, rng, detail, '#162858', '#344571'))
            page.extend((d, IDENTITY, shade) for d, shade in paths)
        else:
            stroke(points, width)
        return points
    def label(value, px, py, size, align=0):
        # Short axis labels retain the legacy pen forms. Use ink-bank forms when available.
        paths = None
        if bank:
            ink = _ink_math(value, size, bank, rng, lambda key, options: rng.choice(options))
            if ink:
                left_, _, right_, _ = _union(ink[0])
                paths = [_move(item, px-align*(right_-left_)-left_, py) for item in ink[0]]
        if paths is None:
            paths = []
            def collect(points, width):
                paths.append((pen_stroke(points, width, rng), IDENTITY))
            ink_plot._fallback_label(value, px, py, size, align, collect)
        box = _union(paths)
        page.extend(paths)
        occupied.append(box)
        return box
    if bank:
        from .handwriting import layout
        try:
            title = layout({'title': 'График системы уравнений', 'blocks': []}, bank,
                           seed=seed, size=26, style=style, natural_ink=natural_ink)[0]
            page.extend(title)
        except ValueError:
            page.extend(_prose('График системы уравнений', 58, 60, 24))
    else:
        page.extend(_prose('График системы уравнений', 58, 60, 24))
    headers = [_label(_equation(m, b), 70, 105, 19, bank=bank, rng=rng),
               _label(_equation(n, c), 70, 135, 19, bank=bank, rng=rng)]
    for header in headers:
        page.extend(header)
    horizontal = line((49, oy), (550, oy), 1.45, [(ox, oy)], 2.1)
    vertical = line((ox, 663), (ox, 161), 1.45, [(ox, oy)], 2.1)
    stroke([(541, oy-4.8), (546, oy-2.5), (551, oy)])
    stroke([(551, oy), (546.5, oy+2), (542, oy+5.2)])
    stroke([(ox-4.5, 170), (ox-2.2, 165), (ox, 160)])
    stroke([(ox, 160), (ox+2.2, 165), (ox+4.8, 169)])
    ticks_x, ticks_y = [], []
    for i in range(13):
        px, py = 58+40*i, 652-40*i
        vx, vy = (i+left)*step, (i+low)*step
        if vx:
            _, ay = axis_position(horizontal, px, 0)
            stroke([(px-.5, ay-4), (px+.5, ay+4)], 1.1)
            ticks_x.append((i, vx, px, ay+22))
        if vy:
            ax, _ = axis_position(vertical, py, 1)
            stroke([(ax-4, py), (ax+5, py)], 1.1)
            ticks_y.append((i, vy, ax-10, py+5))
    # Select a stride from the actual digit count. All tick marks remain present.
    max_chars = max((len(str(v)) for _, v, _, _ in ticks_x), default=1)
    stride = max(1, math.ceil((max_chars*16*.74+12)/40))
    for i, value, px, py in ticks_x:
        if i % stride == 0 and abs(px-ox) > 24:
            label(str(value), px, py, 16, .5)
    for i, value, px, py in ticks_y:
        if i % 2 == 0 and abs(py-oy) > 20:
            label(str(value), px, py, 16, 1)
    label('0', ox-8, oy+20, 16, 1)
    label('x', 554, oy+4, 20)
    label('y', ox+3, 153, 20)
    for a, z in [((cx, cy), (cx, oy)), ((cx, cy), (ox, cy))]:
        length = math.dist(a, z)
        if length < 1:
            continue
        dx, dy = (z[0]-a[0])/length, (z[1]-a[1])/length
        def at(d):
            return a[0]+d*dx, a[1]+d*dy
        d = 0
        while d < length:
            end = min(length, d+rng.uniform(3.5, 6.5))
            stroke([at(d), at(end)], rng.uniform(.72, 1.02), '#354a76')
            d = end+rng.uniform(2.2, 4.2)
    for slope, intercept in [(m, b), (n, c)]:
        start, end = left*step, (left+12)*step
        if slope:
            limits = sorted(((low*step-intercept)/slope, ((low+12)*step-intercept)/slope))
            start, end = max(start, limits[0]), min(end, limits[1])
        if start < end:
            line(xy(start, slope*start+intercept), xy(end, slope*end+intercept),
                 1.8, [(cx, cy)] if start < x < end else [], 2.2)
    ring = [(cx+3.1*math.cos(i*math.tau/13), cy+2.8*math.sin(i*math.tau/13)) for i in range(15)]
    stroke(ring, 1.3)
    choices = [(cx+10, cy-12), (cx+10, cy+25), (cx-25, cy-12), (cx-25, cy+25)]
    def penalty(pos):
        px, py = pos
        box = (px, py-18, px+16, py+3)
        return sum(_overlap(box, other) for other in occupied) + (
            10000 if box[0] < 0 or box[2] > 595 or box[1] < 145 or box[3] > 690 else 0)
    label('A', *min(choices, key=penalty), 15)
    page.extend(_label('A('+_number(x)+';'+_number(y)+')', 58, 728, 22, bank=bank, rng=rng))
    return page, headers


def graph(m, b, n, c, *, bank=None, style=None, seed=0, natural_ink=False, improved=True):
    """Return a legacy or opt-in plot with identical numeric axes and intersection."""
    if not all(math.isfinite(v) and abs(v) <= 10000 for v in (m, b, n, c)) or m == n:
        raise ValueError("Plot requires bounded coefficients and a unique intersection")
    x = (c-b)/(m-n)
    y = m*x+b
    if not math.isfinite(y) or max(abs(x), abs(y)) > 10000:
        raise ValueError("Intersection lies outside the supported plotting range")
    if improved:
        # The styled legacy page is discarded; only the unstyled baseline metrics are needed.
        reference = ink_plot.graph(m, b, n, c, seed=seed, natural_ink=False)
        original = None
    else:
        original = ink_plot.graph(m, b, n, c, bank=bank, style=style, seed=seed, natural_ink=natural_ink)
        reference = original if bank is None and not natural_ink else ink_plot.graph(
            m, b, n, c, seed=seed, natural_ink=False)
    old_labels, offset = [], 0
    for value, px in ((ink_plot._equation(m, b), 70), (ink_plot._equation(n, c), 290)):
        count = []
        ink_plot._fallback_label(value, px, 112, 19, 0, lambda coords, width: count.append(1))
        old_labels.append(reference[offset:offset+len(count)])
        offset += len(count)
    before = _header_metrics(old_labels)
    if not improved:
        return {'paths': original, 'metrics': before, 'baseline': before, 'intersection': (x, y)}
    paths, labels = _draw_graph(m, b, n, c, bank=bank, style=style, seed=seed, natural_ink=natural_ink)
    return {'paths': paths, 'metrics': _header_metrics(labels), 'baseline': before, 'intersection': (x, y)}


def _prose(value, x, y, size):
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextPath
    path = TextPath((0, 0), value, size=size, prop=FontProperties(family='DejaVu Sans'))
    return [(_path(path.vertices, path.codes), (1, 0, 0, -1, x, y))]


def _rect_distance(point, box):
    x, y = point
    return math.hypot(max(box[0]-x, 0, x-box[2]), max(box[1]-y, 0, y-box[3]))


def _carnot_metrics(labels, legend, curves):
    boxes = [_union(label) for label in labels]
    legend_boxes = [_union(line) for line in legend]
    close = sum(min(_rect_distance(p, box) for curve in curves for p in curve) < 4 for box in boxes)
    overlap = sum(_overlap(a, b) for i, a in enumerate(legend_boxes) for b in legend_boxes[i+1:])
    clipped = sum(b[0] < 0 or b[2] > 595.28 or b[1] < 0 or b[3] > 841.89
                  for b in boxes+legend_boxes)
    return {'state_labels_near_curve': int(close), 'legend_overlap_area': float(overlap),
            'clipped_labels': int(clipped)}


def carnot_graph(hot, cold, gamma, *, expansion=3.0, seed=0, bank=None, style=None,
                 natural_ink=False, improved=True):
    """Opt-in Carnot diagram using the legacy physical model and pen primitives.

    Compare label geometry against an unstyled legacy reference. State values,
    pressure laws and traversal direction come from CarnotCycle.
    """
    from . import ink_carnot
    from .ink_strokes import handwritten_ink, pen_stroke, surface_ink
    cycle = ink_carnot.CarnotCycle(hot, cold, gamma, expansion)
    states = cycle.states
    xmax = states[2][0]*1.045
    def xy(v, p):
        return 65+478*v/xmax, 520-365*p/1.1
    exact = []
    for leg in range(4):
        first, _ = states[leg]
        last, _ = states[(leg+1) % 4]
        exact.append([xy(first*math.exp(math.log(last/first)*i/80),
                         cycle.pressure(leg, first*math.exp(math.log(last/first)*i/80)))
                      for i in range(81)])
    # The unstyled legacy fallback ends with four prose paths and nine
    # state-marker/label paths. These counts follow its pen-form contract.
    reference = ink_carnot.graph(hot, cold, gamma, expansion=expansion, seed=seed)
    tail = reference[-13:-4]
    old_labels = [tail[1:2], tail[3:4], tail[5:6], tail[7:9]]
    before = _carnot_metrics(old_labels, [[p] for p in reference[-4:]], exact)
    if not improved:
        return {'paths': ink_carnot.graph(hot, cold, gamma, expansion=expansion, seed=seed,
                                          bank=bank, style=style, natural_ink=natural_ink),
                'metrics': before, 'baseline': before, 'states': states}
    rng = random.Random(seed)
    page, labels, curves = [], [], []
    def stroke(points, width):
        if natural_ink and sum(math.dist(a, b) for a, b in zip(points, points[1:])) > 12:
            page.extend((d, IDENTITY, color) for d, color in handwritten_ink(points, width*1.4, rng))
        elif sum(math.dist(a, b) for a, b in zip(points, points[1:])) > 80:
            page.extend((d, IDENTITY, color) for d, color in surface_ink(points, width, rng))
        else:
            page.append((pen_stroke(points, width, rng), IDENTITY))
    def label(value, x, y, size):
        paths = []
        def collect(points, width):
            paths.append((pen_stroke(points, width, rng), IDENTITY))
        ink_plot._fallback_label(value, x, y, size, 0, collect)
        return paths
    def prose(value, x, y, size):
        if bank:
            from .handwriting import layout
            try:
                lines = layout({'title': value, 'blocks': []}, bank, seed=seed, size=size/1.3,
                               style=style, natural_ink=natural_ink)
                if len(lines) == 1:
                    left, _, _, bottom = _union(lines[0])
                    return [_move(item, x-left, y-bottom) for item in lines[0]]
            except ValueError:
                pass
        return _prose(value, x, y, size)
    page.extend(prose('Схема цикла Карно', 31, 44, 28))
    stroke([(65, 520), (543, 520)], 1.45)
    stroke([(65, 520), (65, 150)], 1.45)
    stroke([(536, 516), (543, 520), (536, 524)], 1.45)
    stroke([(61, 158), (65, 150), (69, 158)], 1.45)
    page.extend(label('p', 49, 143, 24))
    page.extend(label('V', 548, 529, 24))
    for leg, points in enumerate(exact):
        profiles = style.get('pen_lines', []) if style else []
        trace = rng.choice(profiles).get('offsets') if profiles else None
        drawn = ink_carnot._pen_curve(points, trace, rng, roughness=4.2)
        drawn = ink_carnot._bounded_curve(points, drawn, [p for i, p in enumerate(exact) if i != leg])
        curves.append(drawn)
        stroke(drawn, 1.8)
    for index, points in enumerate(curves):
        others = [p for i, curve in enumerate(curves) if i != index for p in curve]
        k = max(range(20, 61), key=lambda i: min(12, min(math.dist(points[i], p) for p in others)))
        x, y = points[k]
        dx, dy = points[k+1][0]-points[k-1][0], points[k+1][1]-points[k-1][1]
        norm = math.hypot(dx, dy) or 1
        dx, dy = dx/norm, dy/norm
        stroke([(x-7*dx+3*dy, y-7*dy-3*dx), (x, y),
                (x-7*dx-3*dy, y-7*dy+3*dx)], 1.45)
    for index, (v, p) in enumerate(states, 1):
        x, y = xy(v, p)
        stroke([(x-1, y), (x, y-1), (x+1, y), (x, y+1), (x-1, y)], 1.8)
        choices = [(10, -8), (-23, -8), (10, 25), (-23, 25), (16, -24), (-28, 38)]
        candidates = [label(str(index), x+dx, y+dy, 23) for dx, dy in choices]
        def score(item):
            box = _union(item)
            if box[0] < 0 or box[2] > 595 or box[1] < 120 or box[3] > 550:
                return -10000
            clearance = min(_rect_distance(point, box) for curve in curves for point in curve)
            overlap = sum(_overlap(box, _union(other)) for other in labels)
            return min(clearance, 12) - 5*overlap
        chosen = max(candidates, key=score)
        labels.append(chosen)
        page.extend(chosen)
    legend = [prose(value, 31, 595+i*40, 26) for i, value in enumerate((
        '1-2. Изотерма нагревателя.', '2-3. Адиабата.',
        '3-4. Изотерма холодильника.', '4-1. Адиабата.'))]
    for line in legend:
        page.extend(line)
    return {'paths': page, 'metrics': _carnot_metrics(labels, legend, exact),
            'baseline': before, 'states': states}


def compare_fixtures(path):
    """Return JSON-compatible metrics on a frozen synthetic fixture file."""
    import json
    from pathlib import Path
    fixture = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if fixture["version"] != 1:
        raise ValueError("Unsupported fixture version")
    graphs, formulas = [], []
    for args in fixture["graphs"]:
        old = graph(*args, seed=fixture["seed"], improved=False)
        new = graph(*args, seed=fixture["seed"])
        graphs.append({"coefficients": args, "intersection": new["intersection"],
                       "baseline": old["metrics"], "candidate": new["metrics"]})
    for value in fixture["formulas"]:
        old, new = formula(value, improved=False), formula(value)
        formulas.append({"expression": value, "baseline": old["metrics"], "candidate": new["metrics"]})
    carnot = []
    for args in fixture.get("carnot", []):
        old = carnot_graph(*args, seed=fixture["seed"], improved=False)
        new = carnot_graph(*args, seed=fixture["seed"])
        carnot.append({"parameters": args, "states": new["states"],
                       "baseline": old["metrics"], "candidate": new["metrics"]})
    return {"version": 1, "seed": fixture["seed"], "graphs": graphs, "formulas": formulas,
            "carnot": carnot,
            "baseline_notes": {
                "graphs": "Unstyled legacy fallback header geometry; styled runs use this proxy.",
                "formulas": "Unadjusted mathtext vector geometry, not a handwriting-bank score.",
                "carnot": "Unstyled legacy fallback labels versus candidate labels, measured against the same sampled exact curves."}}


if __name__ == "__main__":
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture")
    args = parser.parse_args()
    print(json.dumps(compare_fixtures(args.fixture), indent=2, ensure_ascii=False))
