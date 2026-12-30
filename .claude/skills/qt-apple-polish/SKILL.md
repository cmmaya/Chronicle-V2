---
name: qt-apple-polish
description: Chronicle's Apple-inspired Qt look (BU278). Use when building or restyling any PySide6 widget, dialog, card, button or animation in the Light/Dark themes, so new UI matches the spacing, radius, type, colour, shadow and motion tokens.
---

# Qt Apple polish (Chronicle, BU278)

Qt translation of the web `apple-ui-design` rules. All values live in `src/app/theme.py`;
never hard-code them. The retro pixel themes keep their own look.

## Spacing
- Scale `theme.SPACE`: none 0, xs 4, sm 8, md 16, lg 24, xl 48. Literal margins/spacings must be
  one of these numbers.
- If the pixel theme needs a different number, write `theme.px('md', 12)` (clean themes get 16, pixel
  themes keep 12). `tests/test_bu278.py::test_touched_files_use_the_space_scale` fails on 5, 6, 10, 12…

## Type
- System face via `theme.font_family()` (SF Pro, Segoe UI, Inter/Noto Sans/Cantarell).
- `theme.FONT_SIZE`: title 22, section 17, body 14 / 13, caption 12 / 11 (px).
- Bold means `theme.strong_weight()`, a real semibold or else medium. Keep 600 for titles. Body
  labels are regular.

## Colour
- Use semantic tokens only: `theme.semantic('canvas'|'surface'|'text'|'secondary'|'border'|…)`.
  Accent and primary are `workspace_primary` / `workspace_on_primary` (teal).
- Every text/background pair must pass 4.5:1 in Light and Dark. Add new pairs to `TEXT_PAIRS` in
  `tests/test_bu278.py`.

## Shape and depth
- `theme.RADIUS`: input 8, button 8, card 12, sheet 14. Primary buttons are pills (radius = height / 2).
- Borders are 1 px hairlines in `border`. Use `control_border` only where a control needs 3:1.
- Shadows only on floating surfaces (popovers, meeting card, composer). Use `ui_kit.apply_shadow(w)`
  (blur 24, offset 0,4, alpha 6% light / 50% dark). Everything else stays flat.

## Hierarchy and helpers (`src/app/ui_kit`)
- One primary action per surface: `primary_button(text)` or `primary_button_qss()`. Secondary
  actions use `ghost_button(text)`.
- Cards use `card()` or `card_qss()`. Empty/loading states use `caption_qss()`.
- Every button, list row and input needs hover, pressed and focus states (`desktop_qss()` covers
  the defaults).
- Click targets are at least 32 px (`theme.MIN_TARGET`). Reading text is at most 680 px wide
  (`theme.READING_MAX_WIDTH`).

## Motion
- 150–250 ms (`theme.MOTION_MS`), `QEasingCurve.OutCubic`, 8 px slide (`theme.MOTION_SLIDE_PX`).
- `ui_kit.fade_in(widget)` returns None and just shows the widget when `theme.reduced_motion()` is on.
  Custom animations must also check it (duration 0). No OutBack/overshoot in the clean themes.

## Verify
`QT_QPA_PLATFORM=offscreen python -m pytest tests/test_bu278.py`. Renders:
`BU278_RENDER=after BU278_RENDER_MODE=dark QT_QPA_PLATFORM=offscreen python -m pytest tests/test_bu278.py -k render`
(writes `docs/validation/bu278-renders/`). Render offscreen so no windows open on the owner's desktop.
