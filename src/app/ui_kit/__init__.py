"""Shared semantic Qt foundations. No network, timers or geometry animations."""
from .. import theme


def desktop_qss():
    t = theme.semantic
    r, sp = theme.RADIUS, theme.SPACE
    return theme.NATIVE_QSS + "/* semantic */" + f'''
    QWidget {{ color: {t('text')}; font-family: "{theme.font_family()}"; }}
    QMenu, QToolTip {{ background: {t('canvas')}; color: {t('text')};
        border: 1px solid {t('border')}; border-radius: {r['button']}px; padding: {sp['xs']}px; }}
    QMenu::item {{ padding: 6px {sp['md']}px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {t('hover')}; }}
    QMenu::separator {{ height: 1px; background: {t('border')}; margin: {sp['xs']}px {sp['sm']}px; }}
    QLineEdit, QComboBox, QPlainTextEdit, QTextEdit {{
        color: {t('text')}; background: {t('canvas')};
        selection-background-color: {t('blue')}; selection-color: {t('text')};
        placeholder-text-color: {t('muted')}; }}
    QComboBox#AgentCombo:enabled:hover,
    QComboBox#AgentCombo:enabled:on {{ color: {t('focus')}; }}
    QPushButton, QToolButton {{ color: {t('text')}; background: {t('surface')};
        border: 1px solid {t('control_border')}; border-radius: {r['button']}px; min-height: 30px; padding: 5px 12px; }}
    QPushButton:checked, QToolButton:checked {{ background: {t('pressed')}; font-weight: 600; }}
    QLineEdit#SessionSearchInput {{ color: {t('text')}; background: {t('canvas')};
        placeholder-text-color: {t('muted')}; selection-color: {t('on_action')};
        selection-background-color: {t('action')}; }}
    QAbstractItemView {{ color: {t('text')}; background: {t('surface')};
        selection-background-color: {t('pressed')}; selection-color: {t('text')}; }}
    QAbstractItemView::item:hover {{ background: {t('hover')}; }}
    QAbstractItemView::item:selected {{ background: {t('pressed')}; color: {t('text')}; }}
    QPushButton:hover, QToolButton:hover {{ background: {t('hover')}; }}
    QPushButton:pressed, QToolButton:pressed {{ background: {t('pressed')}; }}
    QPushButton:focus, QToolButton:focus, QLineEdit:focus, QComboBox:focus,
    QTextEdit:focus, QPlainTextEdit:focus {{ border: 2px solid {t('focus')}; }}
    QWidget:disabled {{ color: {t('disabled_text')}; }}
    QScrollBar:vertical {{ background: transparent; width: 8px; }}
    QScrollBar::handle:vertical {{ background: {t('control_border')}; min-height: 28px;
        border-radius: 4px; }}
    QScrollBar::handle:vertical:hover {{ background: {t('secondary')}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    '''


def message_box_qss():
    t = theme.semantic
    return desktop_qss() + f"""
    QMessageBox {{ background: {t('canvas')}; }}
    QMessageBox QLabel {{ background: transparent; font-size: 14px; }}
    QMessageBox QPushButton {{
        min-width: 72px; min-height: 22px; padding: 5px 12px;
        border: 2px solid {t('border')}; font-size: 13px;
    }}
    QMessageBox QPushButton:default {{
        background: {t('action')}; color: {t('on_action')};
        border-color: {t('action')}; font-weight: 600;
    }}
    QMessageBox QPushButton[destructive="true"] {{ color: {t('error')}; }}
    QMessageBox QPushButton:focus {{ border-color: {t('focus')}; }}
    """


def search_dialog_qss():
    t = theme.semantic
    return desktop_qss() + f"""
    QDialog#SearchDialog, QWidget#SearchResults {{
        background: {t('canvas')};
    }}
    QScrollArea#SearchScroll {{ border: none; background: {t('canvas')}; }}
    QLabel#SearchMuted {{ color: {t('muted')}; font-size: 12px; }}
    QLabel#SearchTips {{
        background: {t('surface')}; border: 1px solid {t('border')};
        border-radius: 10px; padding: 14px 16px; font-size: 14px;
    }}
    QLineEdit#SearchQuery {{
        border: 2px solid {t('border')}; border-radius: 8px;
        padding: 7px 10px; min-height: 24px; font-size: 15px;
        selection-background-color: {t('action')}; selection-color: {t('on_action')};
    }}
    QLineEdit#SearchQuery:focus {{ border-color: {t('focus')}; }}
    QPushButton, QToolButton {{ min-height: 20px; font-size: 13px; }}
    QToolButton#SearchKind:checked {{
        background: {t('blue')}; border-color: {t('focus')}; font-weight: 600;
    }}
    QToolButton#SearchLink {{ background: transparent; border-color: transparent; }}
    QToolButton#SearchLink:hover {{ background: {t('hover')}; }}
    QToolButton#SearchLink:focus {{ border-color: {t('focus')}; }}
    QPushButton#SearchRecent {{ text-align: left; }}
    """


def view_qss(kind):
    """Neutral reading content; only the view heading carries an accent."""
    t = theme.semantic
    return desktop_qss() + f'''
    QWidget#CompanionReading {{ background: {t('canvas')}; }}
    QLabel {{ color: {t('text')}; background: transparent; border: none; }}
    QFrame#CompanionChatEntry, QFrame#CompanionChatEntry[kind="auto"],
    QFrame#CompanionChatEntry[kind="explain"], QFrame#CompanionBubble,
    QFrame#CompanionBubble[source="mic"] {{ background: {t('canvas')};
        border: none; border-bottom: 1px solid {t('border')}; border-radius: 0; }}
    QLabel#CompanionChunk, QLabel#CompanionChatAnswer {{ color: {t('text')}; font-size: 15px; }}
    QLabel#CompanionChunk[selected="true"], QLabel#CompanionChunk[flash="true"] {{
        background: {t('hover')}; border: 1px solid {t('focus')}; }}
    QLabel#CompanionChatLabel, QLabel#CompanionBubbleHeader,
    QLabel#CompanionNotesStatus {{ color: {t('secondary')}; }}
    QLabel#CompanionChatError {{ color: {t('error')}; }}
    QScrollArea, QWidget#CompanionChatThread, QWidget#CompanionTranscriptList {{
        background: {t('canvas')}; border: none; }}
    QTextEdit#CompanionNotesEditor {{ background: {t('canvas')}; color: {t('text')};
        border: none; padding: 8px 0; }}
    '''


def companion_qss():
    t = theme.semantic
    return desktop_qss() + f'''
    QWidget#CompanionBackdrop {{ background: {t('canvas')}; }}
    QLabel#CompanionTitle {{ font-size: 21px; font-weight: 600; color: {t('text')}; }}
    QLabel#CompanionDate {{ font-size: 12px; color: {t('secondary')}; }}
    QFrame#CompanionSwitcher {{ background: transparent; border: none; }}
    QToolButton#CompanionViewButton, QToolButton#CompanionTopButton {{
        background: transparent; border: 2px solid transparent; border-radius: 0; padding: 0; }}
    QToolButton#CompanionViewButton:checked {{ border-bottom: 2px solid {t('text')}; }}
    QToolButton#CompanionViewButton:focus, QToolButton#CompanionTopButton:focus {{
        border: 2px solid {t('focus')}; }}
    QToolButton#CompanionViewButton:hover, QToolButton#CompanionTopButton:hover {{
        background: {t('hover')}; }}
    QFrame#CompanionToolbar {{ background: {t('olive')}; border: none; border-radius: 0; }}
    QFrame#CompanionToolbar[view="transcript"] {{ background: {t('beige')}; }}
    QFrame#CompanionToolbar[view="chat"] {{ background: {t('blue')}; }}
    QLabel#CompanionToolbarTitle {{ color: {t('text')}; font-weight: 600; font-size: 13px; }}
    QLabel#CompanionStatus {{ color: {t('secondary')}; font-size: 12px; }}
    QFrame#CompanionAskBar, QFrame#CompanionAskBar[idle="true"] {{
        background: {t('surface')}; border: 1px solid {t('border')};
        border-radius: {theme.RADIUS['sheet']}px; }}
    QPlainTextEdit#CompanionAsk {{ color: {t('text')}; background: transparent; border: none; }}
    QPlainTextEdit#CompanionAsk:focus {{ border-bottom: 2px solid {t('focus')}; }}
    QToolButton#CompanionAnswerType {{ background: transparent; border: none; }}
    QPushButton#CompanionStart {{ background: {t('workspace_primary')}; color: {t('workspace_on_primary')};
        border: 1px solid {t('workspace_primary')}; border-radius: {theme.MIN_TARGET['desktop'] // 2}px;
        font-weight: 600; padding: 0 {theme.SPACE['md']}px; }}
    QPushButton#CompanionStart:hover {{ background: {t('workspace_accent')}; border-color: {t('focus')}; }}
    QPushButton#CompanionStart:focus {{ border: 2px solid {t('focus')}; }}
    QPushButton#CompanionStart[live="true"] {{ background: {t('surface')}; color: {t('text')};
        border: 1px solid {t('control_border')}; font-weight: 400; }}
    QPushButton#CompanionStart[live="true"]:hover {{ background: {t('hover')}; }}
    QLabel#CompanionBadge {{ color: {t('on_action')}; background: {t('action')}; }}
    '''


# These widgets can be reused by the main workspace without companion coupling.
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton


class SemanticToolbar(QFrame):
    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setObjectName("CompanionToolbar")
        row = QHBoxLayout(self)
        pad = theme.SPACE
        row.setContentsMargins(pad['md'], pad['xs'], pad['md'], pad['xs'])
        self.heading = QLabel(title)
        self.heading.setObjectName("CompanionToolbarTitle")
        row.addWidget(self.heading)


class IconButton(QToolButton):
    """An icon-only action with a named, keyboard-accessible hit target."""
    def __init__(self, name, icon, parent=None):
        super().__init__(parent)
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setIcon(icon)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(32, 32)
        self.setCursor(Qt.PointingHandCursor)


from .polish import (  # noqa: E402  (re-exported BU278 helpers)
    apply_shadow, caption_qss, card, card_qss, fade_in, ghost_button, ghost_button_qss,
    primary_button, primary_button_qss,
)
