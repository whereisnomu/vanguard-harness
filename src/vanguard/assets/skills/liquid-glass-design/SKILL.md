---
name: liquid-glass-design
description: Design and implement polished Liquid Glass interfaces, including Apple-inspired materials, Windows 11 Fluent adaptations, accessible fallbacks and visual verification. Use when glass styling is requested.
---

# Liquid Glass design

## Establish the direction

Identify the user, primary action, platform, content density and existing design system. Follow the requested style and preserve the product's identity. For unspecified details choose a coherent, reversible direction and state it in the handoff. Use native platform materials when available. Describe web treatments as visual adaptations.

## Build the hierarchy

1. Establish a quiet base, a readable content surface and a small set of floating controls. Reserve glass for navigation, command bars, dialogs or transient controls. Dense tables and long reading surfaces usually need solid backgrounds.
2. Choose a palette of base, surface, ink, muted ink, accent and status colors. Use one purposeful accent and a restrained ambient background. Test both bright and dark areas behind the glass.
3. Use a consistent type scale, spacing rhythm and corner radii. Prefer system fonts for platform fidelity. Make the primary action and selected state clear through shape, text and contrast.
4. Give glass a translucent fill, a fine directional edge, restrained shadow and localized blur. Keep the visual layers shallow. Avoid blur on every card or on large scrolling regions.
5. Add purposeful interaction states for hover, focus, pressed, disabled, loading, empty and error. Motion should explain a state change. Keep it short and honor reduced motion.

## Choose the implementation

- Apple native uses SwiftUI `glassEffect` and `GlassEffectContainer` or AppKit `NSGlassEffectView` where supported. Check OS availability and use standard controls first.
- Windows native uses Windows App SDK / WinUI `MicaBackdrop` for long-lived window backgrounds and Acrylic for suitable transient surfaces. Check target SDK and OS support. System settings may replace the material.
- Web starts with semantic HTML and CSS `backdrop-filter` on a translucent surface. Provide an opaque base before the support query. A browser cannot reproduce system Mica or native refraction through CSS alone.
- For complex React interactions, evaluate Radix Primitives or React Aria for behavior. Fluent UI fits a Fluent React product. Consider a third-party WebGL glass package only after checking license, dependencies, keyboard behavior, fallback and measured rendering cost.

## Verify the result

- Render the actual interface at desktop and narrow widths. Inspect screenshots for hierarchy, alignment, clipping, legibility and distinctive product content.
- Exercise primary actions, keyboard navigation, focus restoration, errors and empty states. Use visible focus and accessible names. Check contrast against the worst background. WCAG 2.2 AA specifies 4.5:1 for normal text and 3:1 for large text, subject to its exceptions.
- Support reduced motion, reduced transparency where available, forced colors and an explicit opaque fallback. Check at 200% zoom. Measure scrolling on target hardware before adding expensive effects.
- Record what was actually tested and any platform or browser limitations. Never claim native equivalence or accessibility certification from a screenshot.

## References

- Apple HIG Materials https://developer.apple.com/design/human-interface-guidelines/materials
- Apple SwiftUI https://developer.apple.com/documentation/swiftui/applying-liquid-glass-to-custom-views
- Microsoft Mica https://learn.microsoft.com/en-us/windows/apps/design/style/mica
- Microsoft Acrylic https://learn.microsoft.com/en-us/windows/apps/design/style/acrylic
- MDN backdrop-filter https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties/backdrop-filter
- WCAG contrast https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html
