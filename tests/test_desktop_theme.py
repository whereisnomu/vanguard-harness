import struct
import zlib

import pytest

from vanguard.desktop_theme import configure_material_controls, material_button_png


def test_material_surface_is_a_transparent_gradient_png():
    png = material_button_png("f9fcff", "dce8f1", "a9bdcc")
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert struct.unpack(">II", png[16:24]) == (40, 26)
    idat = png.index(b"IDAT")
    length = struct.unpack(">I", png[idat - 4:idat])[0]
    pixels = zlib.decompress(png[idat + 4:idat + 4 + length])
    assert pixels[4] == 0
    stride = 1 + 40 * 4
    assert pixels[stride * 4 + 1 + 20 * 4:stride * 4 + 4 + 20 * 4] != (
        pixels[stride * 21 + 1 + 20 * 4:stride * 21 + 4 + 20 * 4]
    )


def test_material_controls_use_ttk_interactions():
    tk = pytest.importorskip("tkinter")
    from tkinter import ttk

    try:
        window = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    try:
        window.withdraw()
        style = ttk.Style(window)
        style.theme_use("clam")
        images = configure_material_controls(tk, style, window)
        assert len(images) == 9
        assert style.layout("Primary.TButton")[0][0] == "MaterialPrimary.surface"
        assert style.layout("TNotebook.Tab")[0][0] == "MaterialTab.surface"
        calls = []
        button = ttk.Button(window, text="Run", style="Primary.TButton", command=lambda: calls.append(True))
        button.invoke()
        button.state(["disabled"])
        button.invoke()
        assert calls == [True]
    finally:
        window.destroy()
