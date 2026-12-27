"""Regenerate the original, deterministic topographic illustration."""
from math import exp, sin, pi
from pathlib import Path


def ridge(x, depth):
    peak = 150 * exp(-((x - (650 - 100 * depth)) / 155) ** 2)
    shoulder = 58 * exp(-((x - (360 - 75 * depth)) / 130) ** 2)
    ripple = 15 * sin(x / 82 + depth * 3) + 9 * sin(x / 42 - depth * 2)
    return 125 + 245 * depth - (peak + shoulder + ripple) * (0.76 + 0.24 * sin(pi * depth))


def curve(depth):
    points = [(x, ridge(x, depth)) for x in range(-20, 941, 20)]
    result = f"M {points[0][0]} {points[0][1]:.2f}"
    for i in range(len(points) - 1):
        p0, p1 = points[max(0, i - 1)], points[i]
        p2, p3 = points[i + 1], points[min(len(points) - 1, i + 2)]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        result += f" C {c1[0]:.2f} {c1[1]:.2f} {c2[0]:.2f} {c2[1]:.2f} {p2[0]} {p2[1]:.2f}"
    return result


parts = ['''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 920 360" preserveAspectRatio="xMidYMid slice">
<defs>
  <linearGradient id="sky" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#182346"/><stop offset=".55" stop-color="#244d68"/><stop offset="1" stop-color="#16566a"/></linearGradient>
  <linearGradient id="land" x1="0" y1="0" x2=".8" y2="1"><stop stop-color="#47d6d1"/><stop offset=".42" stop-color="#287a95"/><stop offset=".76" stop-color="#34417d"/><stop offset="1" stop-color="#191f49"/></linearGradient>
  <linearGradient id="line" x1="0" y1="0" x2="1" y2=".2"><stop stop-color="#627ed2" stop-opacity=".32"/><stop offset=".45" stop-color="#7ae7e0" stop-opacity=".85"/><stop offset=".78" stop-color="#a2f5e8"/><stop offset="1" stop-color="#6b9bdb" stop-opacity=".55"/></linearGradient>
  <radialGradient id="glow"><stop stop-color="#69d8c7" stop-opacity=".34"/><stop offset="1" stop-color="#69d8c7" stop-opacity="0"/></radialGradient>
  <pattern id="grid" width="34" height="34" patternUnits="userSpaceOnUse"><path d="M34 0H0V34" fill="none" stroke="#b4e9f2" stroke-opacity=".12" stroke-width=".7"/></pattern>
</defs>
<path fill="url(#sky)" d="M0 0h920v360H0z"/><path fill="url(#grid)" d="M0 0h920v360H0z"/>
<ellipse cx="650" cy="92" rx="290" ry="145" fill="url(#glow)"/>
<g fill="none" stroke="#9be8ed" stroke-opacity=".18" stroke-width="1"><ellipse cx="658" cy="84" rx="147" ry="43" transform="rotate(-10 658 84)"/><ellipse cx="658" cy="84" rx="177" ry="59" transform="rotate(-10 658 84)"/></g>''']
for index in range(44):
    depth = index / 43
    path = curve(depth)
    parts.append(f'<path d="{path} L 940 390 L -20 390 Z" fill="url(#land)"/>')
    parts.append(f'<path d="{path}" fill="none" stroke="url(#line)" stroke-width="{1.25 if index % 5 == 0 else .7}" opacity="{.88 if index % 5 == 0 else .65}"/>')
parts.append('<circle cx="650" cy="37" r="3" fill="#b9fff0"/><circle cx="650" cy="37" r="8" fill="none" stroke="#b9fff0" stroke-opacity=".55"/></svg>')
Path(__file__).with_name("topography.svg").write_text("\n".join(parts), encoding="utf-8")
