"""Rasterize the same vector paths used by handwriting PDF and SVG output."""

import io

from .handwriting import PAGE_H, PAGE_W


def render_page(page, dpi=144):
    if not isinstance(dpi, int) or not 72 <= dpi <= 300:
        raise ValueError("PNG dpi must be an integer between 72 and 300")
    try:
        from fontTools.pens.basePen import BasePen
        from fontTools.svgLib.path import parse_path
        from matplotlib.backends.backend_agg import RendererAgg
        from matplotlib.colors import to_rgba
        from matplotlib.path import Path
        from matplotlib.transforms import Affine2D
        from PIL import Image
    except ImportError as exc:
        raise ValueError("install the handwriting extra to render PNG") from exc

    class PathPen(BasePen):
        def __init__(self):
            super().__init__(None)
            self.vertices, self.codes = [], []

        def _add(self, point, code):
            self.vertices.append(point)
            self.codes.append(code)

        def _moveTo(self, point):
            self._add(point, Path.MOVETO)

        def _lineTo(self, point):
            self._add(point, Path.LINETO)

        def _qCurveToOne(self, control, end):
            self._add(control, Path.CURVE3)
            self._add(end, Path.CURVE3)

        def _curveToOne(self, first, second, end):
            self._add(first, Path.CURVE4)
            self._add(second, Path.CURVE4)
            self._add(end, Path.CURVE4)

        def _closePath(self):
            self._add((0, 0), Path.CLOSEPOLY)

        def _endPath(self):
            pass

    scale = dpi/72
    width, height = round(PAGE_W*scale), round(PAGE_H*scale)
    renderer = RendererAgg(width, height, dpi)
    renderer.clear()
    gc = renderer.new_gc()
    gc.set_linewidth(0)
    gc.set_foreground((0, 0, 0, 0))
    page_transform = Affine2D().scale(scale, -scale).translate(0, height)
    paths = {}
    for d, matrix, *color in page:
        if d not in paths:
            pen = PathPen()
            parse_path(d, pen)
            paths[d] = Path(pen.vertices, pen.codes)
        transform = Affine2D.from_values(*matrix) + page_transform
        renderer.draw_path(gc, paths[d], transform, to_rgba(color[0] if color else "#162858"))
    gc.restore()
    ink = Image.frombytes("RGBA", (width, height), bytes(renderer.buffer_rgba()))
    paper = Image.new("RGB", ink.size, "white")
    paper.paste(ink, mask=ink.getchannel("A"))
    output = io.BytesIO()
    paper.save(output, format="PNG", dpi=(dpi, dpi))
    return output.getvalue()
