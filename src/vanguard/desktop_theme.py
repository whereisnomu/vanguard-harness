"""Light material styling for the Tk desktop, with standard ttk behavior."""

import base64
import math
import struct
import zlib


def _rgb(value):
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def _mix(a, b, amount):
    return tuple(round(x + (y - x) * amount) for x, y in zip(a, b))


def _png_chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)


def material_button_png(top, bottom, edge):
    """Render a small antialiased, scalable ttk button surface as a PNG."""
    width, height, radius, samples = 40, 26, 8, 3
    top, bottom, edge = map(_rgb, (top, bottom, edge))
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            colors = []
            for sy in range(samples):
                for sx in range(samples):
                    px, py = x + (sx + .5) / samples, y + (sy + .5) / samples
                    dx = max(radius - px, 0, px - (width - radius))
                    dy = max(radius - py, 0, py - (height - radius))
                    distance = math.hypot(dx, dy)
                    if distance > radius:
                        continue
                    color = _mix(top, bottom, py / height)
                    if distance > radius - 1 or min(px, py, width - px, height - py) < 1:
                        color = edge
                    colors.append(color)
            if colors:
                rows.extend(round(sum(c[channel] for c in colors) / len(colors)) for channel in range(3))
                rows.append(round(255 * len(colors) / (samples * samples)))
            else:
                rows.extend((0, 0, 0, 0))
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", header) + _png_chunk(b"IDAT", zlib.compress(bytes(rows))) + _png_chunk(b"IEND", b"")


def configure_material_controls(tk, style, window):
    """Install rounded surfaces and keep their Tk images alive for the window."""
    palettes = {
        "MaterialButton": (
            ("f9fcff", "dce8f1", "a9bdcc"),
            ("e6edf2", "dce4ea", "b9c6d0"),
            ("d6e8ed", "c4dbe3", "87aab7"),
            ("e6f8fa", "cce6ee", "83aeba"),
        ),
        "MaterialPrimary": (
            ("237b78", "145a63", "175b65"),
            ("b4c5c6", "a7b9ba", "9fb0b2"),
            ("145c61", "104a53", "104a53"),
            ("298b84", "176c72", "17626a"),
        ),
    }
    images = []
    for name, palette in palettes.items():
        states = []
        for colors in palette:
            data = base64.b64encode(material_button_png(*colors))
            image = tk.PhotoImage(master=window, data=data, format="png")
            images.append(image)
            states.append(image)
        normal, disabled, pressed, active = states
        style.element_create(name + ".surface", "image", normal, ("disabled", disabled),
                             ("pressed", pressed), ("active", active), border=(10, 10, 10, 10), sticky="nswe")
    for widget_style, element in (("TButton", "MaterialButton"), ("Primary.TButton", "MaterialPrimary")):
        style.layout(widget_style, [(element + ".surface", {"sticky": "nswe", "children": [
            ("Button.focus", {"sticky": "nswe", "children": [
                ("Button.padding", {"sticky": "nswe", "children": [
                    ("Button.label", {"sticky": "nswe"})]})]})]})])
    selected_tab = tk.PhotoImage(master=window, format="png", data=base64.b64encode(
        material_button_png("f5fffd", "d5eee9", "83aca8")))
    images.append(selected_tab)
    style.element_create("MaterialTab.surface", "image", images[1], ("selected", selected_tab),
                         ("active", images[3]), border=(10, 10, 10, 10), sticky="nswe")
    style.layout("TNotebook.Tab", [("MaterialTab.surface", {"sticky": "nswe", "children": [
        ("Notebook.padding", {"sticky": "nswe", "children": [
            ("Notebook.focus", {"sticky": "nswe", "children": [
                ("Notebook.label", {"sticky": "nswe"})]})]})]})])
    return images
