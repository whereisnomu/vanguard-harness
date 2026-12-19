# Local ink capture

Serve only the UI directory from the checkout root.

```powershell
python -m http.server 18743 --bind 127.0.0.1 --directory handwriting_ink_v2/capture_ui
```

Open http://127.0.0.1:18743/ locally. Start enables drawing. Stop discards an
unfinished stroke and freezes completed strokes. Pointer cancellation, loss of
capture and window blur discard the active stroke. Reset clears the entire
in-memory session. Only Export JSON creates a file. Reloading loses unsaved
work. Reset does not delete downloaded files. Keep private exports outside
the checkout. No upload, autosave, device identifiers or renderer changes.

## Version 1 contract

```json
{"version":1,"width":1200,"height":600,"strokes":[[{"x":300,"y":300,"t_ms":0,"pressure":0},{"x":302,"y":301,"t_ms":8.5,"pressure":null}]]}
```

`handwriting_ink_v2.trajectory.import_trajectory(json_text)` returns ordered
lists of point dictionaries and raises ValueError on malformed input. Coordinates
are relative to the canvas rectangle, scaled to 1200 by 600 units, clamped to
its edges. The origin is top left, with positive y down. Units carry no physical
size or DPI calibration. Each completed stroke includes down and up samples.

Times are relative to the first retained down event, in fractional milliseconds.
Gaps between strokes are preserved. Times must be finite and nondecreasing.
Pen pressure is in [0, 1], including zero. Mouse and touch pressure is null.
Pointer Events may supply fallback values for hardware without a pressure
sensor, so a numeric pen value alone cannot prove sensor support.

The recorder stops and discards the unfinished stroke when the next point or
stroke would exceed the importer's limits of 1,000,000 points, 100,000 strokes
or 32,000,000 JSON characters. The character budget includes conservative
delimiter overhead. Completed strokes remain available for explicit export.
Normal pointer movement draws only the new segment. Cancellation and reset
redraw the retained strokes to remove unfinished ink.

## Synthetic checks

```powershell
python -m unittest discover -s tests -p test_ink_v2_trajectory.py
```

The Node check exercises the session state machine when Node is installed.
The optional Edge headless check uses a loopback test server and synthetic
PointerEvents; it intercepts the download in memory. Missing tools cause their
respective checks to be skipped. Import validation runs without either tool.
Synthetic events cannot establish hardware quality.

For a human-operated check, draw two anonymous lines with different pen force
and a pause between them. Switch windows mid-third line, return and draw one
more line. Stop, export once and verify three separate strokes, the pause,
coordinates near expected edges and any variation in pressure. Repeat with a
mouse and check for null pressure. Confirm Reset disables export and reload
restores an empty canvas. Record browser and device model, observed pressure
range, timing and interruption behavior without sharing the trace. Physical
stylus behavior remains unverified until this check is performed.
