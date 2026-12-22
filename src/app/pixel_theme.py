from .theme import PALETTE as _C
from .. import paths
from . import theme


def asset_path(filename: str) -> str:
    """Path to a pixel-art SVG shipped in ``assets/pixel/<filename>``,
    recoloured for the active theme (BU129).

    A theme with its own icon set (BU155) has the same filenames under
    ``assets/themes/<theme>/icons/``; those win, unrecoloured."""
    own = theme.icon_override(filename)
    if own:
        return own
    return theme.themed_svg(paths.asset_path("pixel", filename))


def app_qss() -> str:
    return (f"""
    QMainWindow {{
        background: {_C.BLUE_850};
    }}

    QWidget {{
        background: transparent;
        color: {_C.AMBER_150_C};
        font-family: "Courier New";
        font-size: 15px;
    }}

    QLabel {{
        background: transparent;
        border: none;
        color: {_C.AMBER_150_C};
    }}

    QLabel#BrandTitle {{
        color: {_C.AMBER_150_C};
        font-size: 26px;
        font-weight: 900;
        padding: 4px 0px;
    }}

    QLabel#ScopeLabel {{
        color: {_C.AMBER_150_B};
        font-size: 13px;
    }}

    QFrame,
    QGroupBox {{
        background: transparent;
        border: none;
    }}

    QFrame#UnifiedSearchBar,
    QFrame#ChatInputBar {{
        background: {_C.AMBER_200};
        border: 2px solid {_C.BLUE_600};
        border-radius: 7px;
    }}

    QFrame#TranscriptViewport {{
        background: transparent;
        border: none;
    }}

    QListWidget {{
        background: transparent;
        border: none;
        color: {_C.AMBER_150_C};
        outline: none;
        padding: 3px 8px 3px 3px;
    }}

    QListWidget::item {{
        background: {_C.BLUE_600_A};
        color: {_C.AMBER_150_C};
        border: 2px solid {_C.BLUE_550};
        border-radius: 7px;
        padding: 8px 9px;
        margin: 3px 1px;
    }}

    QListWidget::item:selected {{
        background: {_C.BLUE_550};
        color: {_C.AMBER_150_C};
        border: 2px solid {_C.AMBER_150_B};
    }}

    QListWidget::item:hover {{
        background: {_C.BLUE_550};
    }}

    QScrollArea {{
        background: transparent;
        border: none;
    }}

    QScrollArea > QWidget {{
        background: transparent;
    }}

    QScrollArea > QWidget > QWidget {{
        background: transparent;
    }}

    QScrollBar:vertical {{
        background: {_C.BLUE_850_C};
        width: 14px;
        margin: 0px;
        border: 2px solid {_C.BLUE_600};
    }}

    QScrollBar::handle:vertical {{
        background: {_C.BLUE_300};
        min-height: 24px;
        border: 1px solid {_C.AMBER_150_C};
    }}

    QScrollBar::add-line:vertical,
    QScrollBar::sub-line:vertical {{
        height: 0px;
        background: transparent;
        border: none;
    }}

    QScrollBar:horizontal {{
        background: {_C.BLUE_850_C};
        height: 14px;
        margin: 0px;
        border: 2px solid {_C.BLUE_600};
    }}

    QScrollBar::handle:horizontal {{
        background: {_C.BLUE_300};
        min-width: 24px;
        border: 1px solid {_C.AMBER_150_C};
    }}

    QScrollBar::add-line:horizontal,
    QScrollBar::sub-line:horizontal {{
        width: 0px;
        background: transparent;
        border: none;
    }}

    QTextEdit,
    QTextBrowser,
    QLineEdit {{
        background: {_C.AMBER_200};
        color: {_C.BLUE_850_A};
        border: 2px solid {_C.BLUE_600};
        selection-background-color: {_C.BLUE_600_A};
        selection-color: {_C.AMBER_150_C};
        padding: 8px;
    }}

    QTextEdit:focus,
    QLineEdit:focus {{
        border: 3px solid {_C.AMBER_150_C};
    }}

    QTextEdit[readOnly="true"] {{
        background: {_C.BLUE_850_C};
        color: {_C.AMBER_150_C};
        border: 3px solid {_C.BLUE_600};
    }}

    QComboBox {{
        background: {_C.AMBER_200};
        color: {_C.BLUE_850_A};
        border: none;
        border-radius: 6px;
        padding: 6px 10px;
        min-height: 34px;
        font-size: 15px;
        font-weight: 700;
    }}

    QComboBox:hover {{
        background: {_C.AMBER_150};
    }}

    QComboBox::drop-down {{
        border: none;
        width: 28px;
    }}

    QComboBox::down-arrow {{
        image: none;
        width: 0;
        height: 0;
        border-left: 5px solid transparent;
        border-right: 5px solid transparent;
        border-top: 6px solid {_C.BLUE_850_A};
        margin-right: 8px;
    }}

    QComboBox QAbstractItemView {{
        background: {_C.AMBER_200};
        color: {_C.BLUE_850_A};
        border: 2px solid {_C.BLUE_600};
        selection-background-color: {_C.BLUE_600_A};
        selection-color: {_C.AMBER_150_C};
    }}

    /* Style for QCompleter popup (session search dropdown) */
    QCompleter {{
        background-color: {_C.BLUE_850_C};
        color: {_C.WHITE_A};
        border: 2px solid {_C.SKY_550_B};
    }}

    QCompleter QAbstractItemView {{
        background-color: {_C.BLUE_850_C};
        color: {_C.WHITE_A};
        border: 2px solid {_C.SKY_550_B};
        selection-background-color: {_C.SKY_550_B};
        selection-color: {_C.WHITE_A};
        font-family: "Courier New";
        font-size: 14px;
    }}

    QComboBox#ScopeCombo,
    QComboBox#AgentCombo,
    QLineEdit#SessionSearchInput {{
        background: transparent;
        color: {_C.BLUE_850_A};
        border: none;
        padding: 6px 8px;
        font-size: 15px;
        font-weight: 700;
    }}

    QComboBox#AgentCombo {{
        background: transparent;
        color: {_C.BLUE_850_A};
        border: none;
        padding: 2px 4px 2px 6px;
        min-height: 0px;
        font-size: 12px;
        font-weight: 700;
    }}

    QComboBox#AgentCombo:hover,
    QComboBox#AgentCombo:on {{
        background: transparent;
        color: {_C.BLUE_600_A};
    }}

    QComboBox#AgentCombo::drop-down {{
        border: none;
        width: 16px;
    }}

    QComboBox#AgentCombo::down-arrow {{
        image: url(__CHEVRON__);
        width: 10px;
        height: 6px;
        border: none;
        margin-right: 6px;
    }}

    QTextEdit#QuestionInput {{
        background: transparent;
        color: {_C.BLUE_850_A};
        border: none;
        padding: 8px 10px;
        font-size: 16px;
        font-weight: 700;
    }}

    QTableWidget {{
        background: {_C.BLUE_850_C};
        color: {_C.AMBER_150_C};
        border: 3px solid {_C.BLUE_600};
        gridline-color: {_C.BLUE_600};
    }}

    QHeaderView::section {{
        background: {_C.BLUE_600_A};
        color: {_C.AMBER_150_C};
        border: 2px solid {_C.BLUE_550};
        padding: 6px;
    }}

    QPushButton#AppLogsButton {{
        min-height: 46px;
        text-align: center;
        border-radius: 7px;
    }}
    """ + theme.extra_qss()).replace(
        "__CHEVRON__", asset_path("icon_chevron_down_dark.svg").replace("\\", "/")
    )
