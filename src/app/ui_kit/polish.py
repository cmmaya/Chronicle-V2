"""Apple-inspired building blocks for the clean themes (BU278).

Cards, primary/ghost buttons, soft shadows for floating surfaces and a short
fade/slide-in. Every value comes from the tokens in ``theme`` (SPACE, RADIUS,
FONT_SIZE, SHADOW, MOTION_MS), so the look changes in one place. Animations
are skipped entirely when ``theme.reduced_motion()`` is on, and never block the
UI thread (they run on Qt's event loop).
"""
from PySide6.QtCore import QEasingCurve, QParallelAnimationGroup, QPoint, QPropertyAnimation, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame, QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QPushButton, QVBoxLayout,
)

from .. import theme


# ---------------------------------------------------------------------------
# Stylesheet fragments
# ---------------------------------------------------------------------------

def card_qss(selector="QFrame#Card", role="surface"):
    """A calm card: soft fill, 1 px hairline, 12 px corners."""
    t = theme.semantic
    return (f"{selector} {{ background: {t(role)}; border: 1px solid {t('border')};"
            f" border-radius: {theme.RADIUS['card']}px; }}")


def primary_button_qss(selector="QPushButton#PrimaryButton"):
    """The one primary action of a surface: a teal pill."""
    t = theme.semantic
    return f"""
    {selector} {{ background: {t('workspace_primary')}; color: {t('workspace_on_primary')};
        border: 1px solid {t('workspace_primary')}; border-radius: {theme.MIN_TARGET['desktop'] // 2}px;
        min-height: {theme.MIN_TARGET['desktop'] - 2}px; padding: 0 {theme.SPACE['md']}px;
        font-size: {theme.FONT_SIZE['body_small']}px; font-weight: 600; }}
    {selector}:hover {{ background: {t('workspace_accent')}; border-color: {t('focus')}; }}
    {selector}:pressed {{ background: {t('workspace_accent')}; padding-top: 1px; }}
    {selector}:focus {{ border: 2px solid {t('focus')}; }}
    {selector}:disabled {{ background: {t('surface')}; color: {t('disabled_text')};
        border-color: {t('border')}; }}
    """


def ghost_button_qss(selector="QPushButton#GhostButton"):
    """A secondary action as quiet text: no fill until hovered."""
    t = theme.semantic
    return f"""
    {selector} {{ background: transparent; color: {t('text')}; border: 1px solid transparent;
        border-radius: {theme.RADIUS['button']}px; min-height: {theme.MIN_TARGET['desktop'] - 2}px;
        padding: 0 {theme.SPACE['sm']}px; font-size: {theme.FONT_SIZE['body_small']}px; }}
    {selector}:hover {{ background: {t('hover')}; }}
    {selector}:pressed {{ background: {t('pressed')}; }}
    {selector}:focus {{ border-color: {t('focus')}; }}
    {selector}:disabled {{ color: {t('disabled_text')}; }}
    """


def caption_qss(selector="QLabel#Caption"):
    """Empty and loading states: the same small secondary caption everywhere."""
    t = theme.semantic
    return (f"{selector} {{ color: {t('secondary')}; background: transparent; border: none;"
            f" font-size: {theme.FONT_SIZE['caption']}px; }}")


# ---------------------------------------------------------------------------
# Widgets
# ---------------------------------------------------------------------------

def card(parent=None, *, object_name="Card", role="surface", margins="md", spacing="sm"):
    """A QFrame card with a vertical layout on the SPACE scale."""
    frame = QFrame(parent)
    frame.setObjectName(object_name)
    frame.setAttribute(Qt.WA_StyledBackground, True)
    if not theme.is_pixel():
        frame.setStyleSheet(card_qss(f"QFrame#{object_name}", role))
    layout = QVBoxLayout(frame)
    pad = theme.SPACE[margins]
    layout.setContentsMargins(pad, pad, pad, pad)
    layout.setSpacing(theme.SPACE[spacing])
    return frame


def primary_button(text, parent=None):
    button = QPushButton(text, parent)
    button.setObjectName("PrimaryButton")
    button.setCursor(Qt.PointingHandCursor)
    button.setMinimumHeight(theme.MIN_TARGET["desktop"])
    if not theme.is_pixel():
        button.setStyleSheet(primary_button_qss())
    return button


def ghost_button(text, parent=None):
    button = QPushButton(text, parent)
    button.setObjectName("GhostButton")
    button.setCursor(Qt.PointingHandCursor)
    button.setMinimumHeight(theme.MIN_TARGET["desktop"])
    if not theme.is_pixel():
        button.setStyleSheet(ghost_button_qss())
    return button


def apply_shadow(widget, *, blur=None, offset=None, alpha=None):
    """Soft depth for a floating surface (popover, meeting card, ask bar).

    Replaces any graphics effect the widget had; returns the effect.
    """
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(theme.SHADOW["blur"] if blur is None else blur)
    dx, dy = theme.SHADOW["offset"] if offset is None else offset
    effect.setOffset(dx, dy)
    effect.setColor(QColor(0, 0, 0, theme.shadow_alpha() if alpha is None else alpha))
    widget.setGraphicsEffect(effect)
    return effect


def fade_in(widget, *, duration=None, slide=None):
    """Show ``widget`` with a short fade and an 8 px slide-up (ease-out).

    Returns the running animation, or None when reduced motion is on (the
    widget is then simply shown). A widget that already carries a graphics
    effect (a shadow) keeps it: top-level windows fade through
    windowOpacity, shadowed children only slide.
    """
    widget.show()
    if theme.reduced_motion():
        return None
    duration = theme.MOTION_MS["base"] if duration is None else duration
    slide = theme.MOTION_SLIDE_PX if slide is None else slide
    group = QParallelAnimationGroup(widget)

    if widget.isWindow():
        fade = QPropertyAnimation(widget, b"windowOpacity", group)
        widget.setWindowOpacity(0.0)
        cleanup = None
    elif widget.graphicsEffect() is None:
        effect = QGraphicsOpacityEffect(widget)
        effect.setOpacity(0.0)
        widget.setGraphicsEffect(effect)
        fade = QPropertyAnimation(effect, b"opacity", group)

        def cleanup():
            # An opacity effect renders through an offscreen pixmap: drop it.
            if widget.graphicsEffect() is effect:
                widget.setGraphicsEffect(None)
    else:
        fade = None
        cleanup = None
    if fade is not None:
        fade.setDuration(duration)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(QEasingCurve.OutCubic)
        group.addAnimation(fade)

    if slide:
        end = widget.pos()
        move = QPropertyAnimation(widget, b"pos", group)
        move.setDuration(duration)
        move.setStartValue(end + QPoint(0, slide))
        move.setEndValue(end)
        move.setEasingCurve(QEasingCurve.OutCubic)
        group.addAnimation(move)

    if cleanup is not None:
        group.finished.connect(cleanup)
    widget._bu278_fade = group  # keep a reference while it runs
    group.start(QParallelAnimationGroup.DeleteWhenStopped)
    return group
