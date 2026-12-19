(function (root) {
  "use strict";
  // Match trajectory.py. The character budget includes conservative JSON delimiters.
  const MAX_POINTS = 1000000, MAX_STROKES = 100000, MAX_CHARS = 32000000;
  class InkSession {
    constructor(limits = {}) {
      this.limits = { points: Math.min(limits.points ?? MAX_POINTS, MAX_POINTS),
        strokes: Math.min(limits.strokes ?? MAX_STROKES, MAX_STROKES),
        chars: Math.min(limits.chars ?? MAX_CHARS, MAX_CHARS) };
      this.reset();
    }
    reset() {
      this.recording = false; this.strokes = []; this.active = null;
      this.points = 0; this.chars = 100; this.origin = null; this.limitReached = false;
    }
    start() { this.recording = true; this.limitReached = false; }
    stop() { this.recording = false; this.active = null; }
    limit() { this.active = null; this.recording = false; this.limitReached = true; return false; }
    pointChars(point, origin) {
      return JSON.stringify({ ...point, t_ms: point.t_ms - origin }).length + 1;
    }
    point(x, y, time, pressure) {
      if (![x, y, time].every(Number.isFinite) || time < 0 ||
          x < 0 || x > 1200 || y < 0 || y > 600 ||
          !(pressure === null || (Number.isFinite(pressure) && pressure >= 0 && pressure <= 1))) return null;
      return { x, y, t_ms: time, pressure };
    }
    down(id, point) {
      if (!this.recording || this.active || !point) return false;
      const last = this.strokes.at(-1)?.at(-1);
      if (last && point.t_ms < last.t_ms) return false;
      const origin = this.origin ?? point.t_ms;
      const chars = 3 + this.pointChars(point, origin);
      if (this.strokes.length >= this.limits.strokes || this.points + 1 > this.limits.points ||
          this.chars + chars > this.limits.chars) return this.limit();
      this.active = { id, points: [point], chars, origin };
      return true;
    }
    move(id, point) {
      if (!this.active || this.active.id !== id || !point ||
          point.t_ms < this.active.points.at(-1).t_ms) return false;
      const chars = this.pointChars(point, this.active.origin);
      if (this.points + this.active.points.length + 1 > this.limits.points ||
          this.chars + this.active.chars + chars > this.limits.chars) return this.limit();
      this.active.chars += chars;
      this.active.points.push(point);
      return true;
    }
    up(id, point) {
      if (!this.active || this.active.id !== id) return false;
      if (!this.move(id, point)) { this.active = null; return false; }
      this.points += this.active.points.length; this.chars += this.active.chars;
      this.origin = this.active.origin;
      this.strokes.push(this.active.points);
      this.active = null;
      return true;
    }
    cancel(id) { if (this.active && this.active.id === id) this.active = null; }
    export() {
      if (!this.strokes.length) return null;
      const origin = this.strokes[0][0].t_ms;
      return { version: 1, width: 1200, height: 600,
        strokes: this.strokes.map(s => s.map(p => ({ ...p, t_ms: p.t_ms - origin }))) };
    }
  }
  if (typeof module !== "undefined" && module.exports) module.exports = { InkSession };
  if (!root.document) return;
  const doc = root.document, pad = doc.getElementById("pad"), ctx = pad.getContext("2d");
  const session = new InkSession();
  const button = id => doc.getElementById(id);
  function refresh() {
    button("start").disabled = session.recording;
    button("stop").disabled = !session.recording;
    button("export").disabled = !session.strokes.length || session.recording;
    button("status").textContent = (session.limitReached ? "Достигнут предел записи" :
      session.recording ? "Запись" : "Ожидание") +
      " · штрихов " + session.strokes.length;
  }
  function drawSegment(a, b) {
    ctx.strokeStyle = "#193b69"; ctx.lineWidth = 2.5;
    ctx.lineCap = "round"; ctx.lineJoin = "round";
    ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
  }
  function redraw() {
    ctx.clearRect(0, 0, 1200, 600);
    for (const stroke of [...session.strokes, ...(session.active ? [session.active.points] : [])]) {
      for (let i = 1; i < stroke.length; i++) drawSegment(stroke[i-1], stroke[i]);
    }
  }
  function appendPoint(e, finish) {
    const active = session.active;
    if (!active || active.id !== e.pointerId) return;
    const previous = active.points.at(-1), next = point(e);
    const accepted = finish ? session.up(e.pointerId, next) : session.move(e.pointerId, next);
    if (accepted) drawSegment(previous, next);
    if (!session.active && !accepted) redraw();
    refresh();
  }
  function point(e) {
    const r = pad.getBoundingClientRect();
    if (!r.width || !r.height) return null;
    const clamp = (n, max) => Math.min(max, Math.max(0, n));
    const pressure = e.pointerType === "pen" && Number.isFinite(e.pressure) ? e.pressure : null;
    return session.point(clamp((e.clientX-r.left)*1200/r.width,1200),
      clamp((e.clientY-r.top)*600/r.height,600), e.timeStamp, pressure);
  }
  pad.addEventListener("pointerdown", e => {
    if (e.button !== 0) return;
    if (!session.down(e.pointerId, point(e))) { refresh(); return; }
    try { pad.setPointerCapture(e.pointerId); } catch (_) { session.cancel(e.pointerId); }
    if (!session.active) redraw();
    refresh();
  });
  pad.addEventListener("pointermove", e => appendPoint(e, false));
  pad.addEventListener("pointerup", e => appendPoint(e, true));
  for (const type of ["pointercancel", "lostpointercapture"])
    pad.addEventListener(type, e => { session.cancel(e.pointerId); redraw(); refresh(); });
  root.addEventListener("blur", () => {
    if (session.active) { session.cancel(session.active.id); redraw(); }
    refresh();
  });
  button("start").onclick = () => { session.start(); refresh(); };
  button("stop").onclick = () => { session.stop(); redraw(); refresh(); };
  button("reset").onclick = () => { session.reset(); redraw(); refresh(); };
  button("export").onclick = () => {
    if (session.recording) return;
    const data = session.export(); if (!data) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(data)], { type: "application/json" }));
    const a = doc.createElement("a"); a.href = url; a.download = "ink-session.json"; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  refresh();
})(typeof window !== "undefined" ? window : globalThis);
