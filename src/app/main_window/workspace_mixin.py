"""MainWindow layout and workspace building methods, moved verbatim from src/app/window.py (BU273)."""
from ..theme import PALETTE as _C
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QStatusBar, QListWidget, QComboBox, QScrollArea, QGridLayout, QFrame, QAbstractItemView, QLineEdit, QCompleter, QToolButton, QBoxLayout, QSizePolicy, QStackedWidget,
)
from PySide6.QtCore import (
    Qt, QTimer, QSize, QModelIndex,
)
from PySide6.QtGui import (
    QIcon, QShortcut, QKeySequence, QFont, QStandardItemModel,
)
from ..pixel_theme import app_qss, asset_path
from .. import theme
from ... import paths
from ..pixel_widgets import (
    PixelPanel, PixelSectionTitle, PixelButton, PixelToolButton, PixelConversationDelegate, PixelChatInput, PixelDocumentsChip, PixelTitleBar, PixelResizeFrame, set_accent, corporate_button_qss,
)
from ..settings_dialog import interface_text
from ..main_window.sidebar import SessionSuggestionDelegate
from ..workspace import WorkspaceSidebar, semantic_icon
from ..ui_kit.editorial import ResponsiveActionRow, editorial_action, editorial_font
from ..workspace.docking import DockWorkspace

# Looked up on window.py at each use, so patches of src.app.window.<name> apply (BU272).
from . import WindowName
QMenu = WindowName("QMenu")


class WorkspaceMixin:
    """Mixed into MainWindow; uses its widgets and state."""

    def _make_icon(self, filename: str) -> QIcon:
        """Load a pixel SVG icon from src/assets/pixel."""
        try:
            if not theme.is_pixel():
                icon = semantic_icon(filename)
                if icon is not None:
                    return icon
            return QIcon(asset_path(filename))
        except Exception:
            return QIcon()

    def _create_icon_tool_button(self, icon_filename: str, fallback_text: str, tooltip: str, callback) -> QToolButton:
        """Create a square pixel icon tool button with SVG fallback text."""
        button = PixelToolButton()
        button.setToolTip(tooltip)
        button.setIcon(self._make_icon(icon_filename))
        button.setText(fallback_text)
        size = 28 if theme.is_pixel() else 16
        button.setIconSize(QSize(size, size))
        button.setAccessibleName(tooltip)
        button.setMinimumSize(self._rail_button_size, self._rail_button_size)
        button.clicked.connect(callback)
        return button

    def _create_central_widget(self):
        """Create the pixel-art three-column Chronicle workspace."""
        self.setStyleSheet(app_qss())

        # Frameless window: a pixel-art title bar replaces the Windows chrome,
        # and the backdrop's outer margin is the resize grip.
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint)
        # Has its own title bar; the app-wide PixelWindowChrome skips it.
        self.setProperty('pixelChrome', False)
        backdrop = PixelResizeFrame(self)
        # Explicit blue backdrop behind the three panels (was reading as black).
        backdrop.setObjectName("CentralBackdrop")
        backdrop.setAttribute(Qt.WA_StyledBackground, True)
        backdrop.setStyleSheet(f"QWidget#CentralBackdrop {{ background: {_C.BLUE_750_A}; }}")
        self.setCentralWidget(backdrop)
        grip = PixelResizeFrame.GRIP
        backdrop_layout = QVBoxLayout(backdrop)
        backdrop_layout.setContentsMargins(grip, 0, grip, grip)
        backdrop_layout.setSpacing(0)
        self._backdrop_layout = backdrop_layout
        self.title_bar = PixelTitleBar(self, 'Chronicle')
        # The sidebar already shows the name; the bar only carries the buttons.
        self.title_bar.title_label.hide()
        backdrop_layout.addWidget(self.title_bar, 0)

        central_widget = QWidget()
        backdrop_layout.addWidget(central_widget, 1)
        central_layout = QHBoxLayout(central_widget)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(8)
        self.central_layout = central_layout

        self.left_shell = self._build_left_sidebar()
        self.center_shell = self._build_center_workspace()
        self.right_shell = self._build_transcripts_panel()

        # Three zones:
        # - left_shell is collapsible
        # - right_shell remains fixed
        # - center_shell is the only column with horizontal stretch
        # Inside center_shell, only the answers viewport consumes the extra width.
        central_layout.addWidget(self.left_shell, 0)
        if not theme.is_pixel():
            # Boring Corporate (BU157): the columns sit flush on one black
            # canvas, separated by hairlines instead of floating boxes.
            central_layout.setSpacing(0)
            self._sidebar_divider = self._make_column_divider()
            central_layout.addWidget(self._sidebar_divider, 0)
        self.workspace_stack = QStackedWidget()
        self.dock_workspace = DockWorkspace(self.center_shell, self.right_shell)
        self.dock_workspace.set_corner(self._mute_row)
        workspace_page = QFrame()
        workspace_page.setObjectName("TealWorkspace")
        workspace_layout = QVBoxLayout(workspace_page)
        workspace_layout.setContentsMargins(0, 0, 0, 0)
        workspace_layout.setSpacing(0)
        if not theme.is_pixel():
            workspace_page.setStyleSheet(theme.NATIVE_QSS + f"""
                QFrame#TealWorkspace {{ background: {theme.semantic('canvas')};
                    border: 1px solid {theme.semantic('workspace_edge')}; border-radius: {theme.RADIUS['sheet']}px; }}
            """)
            workspace_layout.setContentsMargins(theme.px('sm', 10), theme.px('sm', 10), theme.px('sm', 10), theme.px('sm', 10))
            workspace_layout.setSpacing(8)
            self._sidebar_divider.hide()
        workspace_layout.addWidget(self.workspace_header)
        self._init_chat_agenda(self._chat_agenda_layout, workspace_layout)
        self._init_meeting_detector(workspace_layout)
        workspace_layout.addWidget(self.dock_workspace, 1)
        self.workspace_stack.addWidget(workspace_page)
        self.workspace_stack.addWidget(self._build_sessions_workspace())
        self._workspace_name = "chat"
        central_layout.addWidget(self.workspace_stack, 1)

        self._wire_pane_focus()
        self._wire_find_bar()

    @staticmethod
    def _make_column_divider() -> QWidget:
        """A 1px vertical hairline between two flush columns (BU157)."""
        divider = QWidget()
        divider.setFixedWidth(1)
        divider.setAttribute(Qt.WA_StyledBackground, True)
        divider.setStyleSheet(theme.NATIVE_QSS + f"QWidget {{ background: {_C.GREY_850_A}; }}")
        return divider

    def _layout_rows(self, layout):
        return [
            layout.itemAt(i).widget()
            for i in range(layout.count())
            if layout.itemAt(i).widget() is not None
        ]

    def _build_left_sidebar(self) -> QWidget:
        """Build the left Chronicle sidebar: brand, actions, history, controls."""
        panel = WorkspaceSidebar()
        panel.setMinimumWidth(self._sidebar_expanded_min_width)
        panel.setMaximumWidth(self._sidebar_expanded_max_width)
        # Same type as the session cards in the All Sessions window:
        # Courier New, bold, 11pt, cream.
        panel.setStyleSheet(
            "QListWidget, QPushButton, QToolButton { font-family: 'Courier New';"
            f" font-size: 11pt; font-weight: 700; color: {_C.AMBER_150_C}; }}"
        )
        corporate = not theme.is_pixel()
        if corporate:
            panel.setStyleSheet(theme.NATIVE_QSS + (
                "QWidget { background: transparent; }"
                f"QListWidget {{ font-size: 16px; font-weight: 400; color: {theme.semantic('text')}; }}"))
        layout = QVBoxLayout(panel)
        margins = (20, 8, 10, 10) if corporate else (10, 10, 10, 10)
        layout.setContentsMargins(*margins)
        layout.setSpacing(5 if corporate else 10)
        self._sidebar_layout = layout
        nav_icon = QSize(20, 20) if corporate else QSize(28, 28)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        self.sidebar_brand = QLabel("Chronicle")
        self.sidebar_brand.setObjectName("BrandTitle")
        if corporate:
            self.sidebar_brand.setStyleSheet("QLabel#BrandTitle { font-weight: 400; }")
            editorial_font(self.sidebar_brand, 2.2)
            self.sidebar_brand.setStyleSheet(self.sidebar_brand.styleSheet() +
                "QLabel#BrandTitle { font-size: 27px; font-weight: 700; }")
        header.addWidget(self.sidebar_brand, 1)

        self.sidebar_menu_button = PixelToolButton()
        self.sidebar_menu_button.setIcon(self._make_icon("icon_menu.svg"))
        self.sidebar_menu_button.setIconSize(QSize(30, 30))
        self.sidebar_menu_button.setText("☰")
        self.sidebar_menu_button.setToolTip("Collapse sidebar")
        self.sidebar_menu_button.setMinimumSize(50, 50)
        if corporate:
            self.sidebar_menu_button.setText("")
            self.sidebar_menu_button.setIconSize(nav_icon)
            self.sidebar_menu_button.setFixedSize(36, 36)
        self.sidebar_menu_button.clicked.connect(self._toggle_left_sidebar)
        set_accent(self.sidebar_menu_button, "menu")
        header.addWidget(self.sidebar_menu_button, 0)
        self.sidebar_header_layout = header
        layout.addLayout(header)
        if corporate:
            layout.addSpacing(theme.px('md', 14))

        track = QFrame()
        track.setObjectName("WorkspaceSwitch")
        track.setStyleSheet(f"QFrame#WorkspaceSwitch {{ background: {theme.semantic('hover')}; border-radius: 15px; }}")
        switch = QHBoxLayout(track)
        switch.setContentsMargins(theme.px('xs', 3), theme.px('xs', 3), theme.px('xs', 3), theme.px('xs', 3))
        switch.setSpacing(theme.px('xs', 2))
        self.chat_workspace_button = QPushButton("Chat")
        self.sessions_workspace_button = QPushButton("Sessions")
        for button, name in ((self.chat_workspace_button, "chat"),
                             (self.sessions_workspace_button, "sessions")):
            button.setCheckable(True)
            editorial_action(button, name, segment=True, size=18 if corporate else 14)
            if corporate:
                button.setStyleSheet(button.styleSheet() + "QPushButton { font-size: 16px; }")
            if corporate and name == "chat":
                button.setStyleSheet(button.styleSheet() + f"""
                    QPushButton:checked {{ background: {theme.semantic('workspace_chat_strip')};
                        color: {theme.semantic('workspace_accent')}; }}
                """)
            button.setAccessibleName(name.title() + " workspace")
            button.clicked.connect(lambda checked=False, n=name: self._show_workspace(n))
            switch.addWidget(button)
        self.chat_workspace_button.setChecked(True)
        layout.addWidget(track)
        self.recording_indicator = QLabel("")
        self.recording_indicator.hide()
        self.recording_indicator.setWordWrap(True)
        if corporate:
            self.recording_indicator.setStyleSheet("font-size: 15px;")
        self.recording_indicator.setAccessibleName("Recording status")
        layout.addWidget(self.recording_indicator)
        if corporate:
            layout.addSpacing(theme.px('md', 12))
        self._recording_status_timer = QTimer(self)
        self._recording_status_timer.timeout.connect(self._refresh_recording_indicator)
        self._recording_status_timer.start(1000)

        self.new_chat_button = PixelButton("  New Chat", sidebar=True)
        self.new_chat_button.setIcon(self._make_icon(
            "icon_grid_light.svg" if theme.is_classic() else "icon_grid.svg"))
        set_accent(self.new_chat_button, "primary")
        self.new_chat_button.setIconSize(nav_icon)
        self.new_chat_button.clicked.connect(self._on_new_chat_clicked)
        layout.addWidget(self.new_chat_button)

        self.search_chats_button = PixelButton("  Search Chats", sidebar=True)
        self.search_chats_button.setIcon(self._make_icon(
            "icon_search_light.svg" if theme.is_classic() else "icon_search_synth.svg"))
        self.search_chats_button.setIconSize(nav_icon)
        self.search_chats_button.clicked.connect(self._open_search_dialog)
        layout.addWidget(self.search_chats_button)

        self.settings_button = PixelButton("  Settings", sidebar=True)
        self.settings_button.setIcon(self._make_icon(
            "icon_settings.svg" if theme.is_classic() else "icon_settings_synth.svg"))
        self.settings_button.setIconSize(nav_icon)
        self.settings_button.clicked.connect(self._open_settings_dialog)
        layout.addWidget(self.settings_button)

        self._sidebar_action_buttons = [
            (self.new_chat_button, "  New Chat", "New chat"),
            (self.search_chats_button, "  Search Chats", "Search chats"),
            (self.settings_button, "  Settings", "Settings"),
        ]

        if corporate:
            for button, _, _ in self._sidebar_action_buttons:
                button.setStyleSheet(button.styleSheet() + "QPushButton#PixelButton { font-size: 16px; }")
                button.setMinimumHeight(42)

        self.sidebar_history_panel = PixelPanel(inner=True)
        history_panel = self.sidebar_history_panel
        history_layout = QVBoxLayout(history_panel)
        history_layout.setContentsMargins(8, 8, 8, 8)
        history_layout.setSpacing(theme.px('sm', 6))
        if corporate:
            # Flush on the sidebar under a small grey "Chats" label.
            history_panel.set_flat(True)
            history_layout.setContentsMargins(0, theme.px('md', 18), 0, 0)
            history_layout.setSpacing(theme.px('xs', 2))
            layout.addSpacing(theme.px('sm', 6))
        history_label = QLabel("Conversations")
        history_label.setStyleSheet(f"font-size: {15 if corporate else 12}px; font-weight: 600;")
        history_layout.addWidget(history_label)

        self.conversations_list = QListWidget()
        self.conversations_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.conversations_list.setSpacing(4)
        self.conversations_list.setItemDelegate(
            PixelConversationDelegate(self.conversations_list)
        )
        self.conversations_list.setUniformItemSizes(True)
        self.conversations_list.itemClicked.connect(self._on_conversation_selected)
        self.conversations_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.conversations_list.customContextMenuRequested.connect(
            self._show_conversation_context_menu
        )
        history_layout.addWidget(self.conversations_list, 1)
        layout.addWidget(history_panel, 1)

        self.sidebar_collapse_spacer = QWidget()
        self.sidebar_collapse_spacer.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Expanding)
        self.sidebar_collapse_spacer.setVisible(False)
        layout.addWidget(self.sidebar_collapse_spacer, 1)

        if corporate:
            # Session controls sit under a hairline, like a chat app's
            # account area at the foot of the sidebar.
            rule = QWidget()
            rule.setFixedHeight(1)
            rule.setAttribute(Qt.WA_StyledBackground, True)
            rule.setStyleSheet(theme.NATIVE_QSS + f"QWidget {{ background: {_C.GREY_850_A}; }}")
            layout.addSpacing(theme.px('sm', 6))
            layout.addWidget(rule)
            layout.addSpacing(4)

        controls = QHBoxLayout()
        controls.setContentsMargins(0, 4, 0, 0)
        controls.setSpacing(8)
        self.sidebar_controls_layout = controls

        self.play_stop_button = self._create_icon_tool_button("icon_play.svg", "▶", interface_text("Start Session"), self._on_play_stop_clicked)
        controls.addWidget(self.play_stop_button)

        self.stop_visual_button = self._create_icon_tool_button("icon_stop.svg", "■", "Stop Session", self._on_stop_session)
        controls.addWidget(self.stop_visual_button)

        self.screenshot_icon_button = self._create_icon_tool_button("icon_camera.svg", "▣", "Take Screenshot", self._on_take_screenshot)
        controls.addWidget(self.screenshot_icon_button)

        self.view_summary_icon_button = self._create_icon_tool_button("icon_summary.svg", "▤", "View Summary", self._on_view_summary_icon_clicked)
        controls.addWidget(self.view_summary_icon_button)

        self.view_screenshots_icon_button = self._create_icon_tool_button("icon_export.svg", "□", "View Screenshots", self._on_view_screenshots_icon_clicked)
        self.view_screenshots_icon_button.setVisible(False)
        controls.addWidget(self.view_screenshots_icon_button)

        self._cloud_transcription_icon = QLabel("☁")
        self._cloud_transcription_icon.setAlignment(Qt.AlignCenter)
        self._cloud_transcription_icon.hide()
        controls.addWidget(self._cloud_transcription_icon)

        self._sidebar_session_control_buttons = [
            self.play_stop_button,
            self.stop_visual_button,
            self.screenshot_icon_button,
            self.view_summary_icon_button,
            self.view_screenshots_icon_button,
        ]

        if corporate:
            for button in self._sidebar_session_control_buttons:
                button.setIconSize(nav_icon)
        layout.addLayout(controls)
        return panel

    def _set_style_property(self, widget: QWidget, name: str, value):
        """Set a dynamic Qt style property and force QSS to re-evaluate it."""
        widget.setProperty(name, value)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()

    def _toggle_left_sidebar(self):
        """Collapse/expand the left navigation panel."""
        self._set_left_sidebar_collapsed(not self._sidebar_collapsed)

    def _set_left_sidebar_collapsed(self, collapsed: bool):
        """
        Collapsed layout contract:
        - the left rail becomes icon-only;
        - New Chat, Search Chats and Settings remain visible as icons;
        - session controls remain visible as icon buttons at the bottom;
        - history/brand text disappear;
        - the right transcript panel and center control bars keep their dimensions;
        - only the answer scroll viewport receives the reclaimed horizontal space.
        """
        self._sidebar_collapsed = collapsed

        self.chat_workspace_button.setText("C" if collapsed else "Chat")
        self.sessions_workspace_button.setText("S" if collapsed else "Sessions")
        self.recording_indicator.setVisible(bool(self.recording_indicator.text()))
        if collapsed:
            self.left_shell.setMinimumWidth(self._sidebar_collapsed_width)
            self.left_shell.setMaximumWidth(self._sidebar_collapsed_width)
            self.sidebar_brand.setVisible(False)
            self.sidebar_history_panel.setVisible(False)
            self.sidebar_collapse_spacer.setVisible(True)

            rail = self._rail_button_size
            self.sidebar_menu_button.setText("›" if theme.is_pixel() else "")
            self.sidebar_menu_button.setToolTip("Expand sidebar")
            self.sidebar_menu_button.setMinimumSize(rail, rail)
            self.sidebar_menu_button.setMaximumSize(rail, rail)

            for button, _expanded_text, tooltip in self._sidebar_action_buttons:
                button.setText("")
                button.setToolTip(tooltip)
                self._set_style_property(button, "iconOnly", True)
                button.setMinimumSize(rail, rail)
                button.setMaximumSize(rail, rail)
                self._sidebar_layout.setAlignment(button, Qt.AlignHCenter)
            self.sidebar_header_layout.setAlignment(self.sidebar_menu_button, Qt.AlignHCenter)

            self.sidebar_controls_layout.setDirection(QBoxLayout.TopToBottom)
            self.sidebar_controls_layout.setAlignment(Qt.AlignHCenter | Qt.AlignBottom)
            self.sidebar_controls_layout.setSpacing(8)
            for button in self._sidebar_session_control_buttons:
                button.setMinimumSize(rail, rail)
                button.setMaximumSize(rail, rail)
                self.sidebar_controls_layout.setAlignment(button, Qt.AlignHCenter)

            self._answer_layout.setContentsMargins(theme.px('lg', 32), theme.px('md', 18), theme.px('lg', 32), theme.px('md', 18))
        else:
            self.left_shell.setMinimumWidth(self._sidebar_expanded_min_width)
            self.left_shell.setMaximumWidth(self._sidebar_expanded_max_width)
            self.sidebar_brand.setVisible(True)
            self.sidebar_history_panel.setVisible(True)
            self.sidebar_collapse_spacer.setVisible(False)

            self.sidebar_menu_button.setToolTip("Collapse sidebar")
            if theme.is_pixel():
                self.sidebar_menu_button.setText("☰")
                self.sidebar_menu_button.setMinimumSize(50, 50)
                self.sidebar_menu_button.setMaximumSize(16777215, 16777215)
            else:
                self.sidebar_menu_button.setFixedSize(36, 36)

            for button, expanded_text, tooltip in self._sidebar_action_buttons:
                button.setText(expanded_text)
                button.setToolTip(tooltip)
                self._set_style_property(button, "iconOnly", False)
                button.setMinimumHeight(52 if theme.is_pixel() else 42)
                button.setMaximumSize(16777215, 16777215)
                self._sidebar_layout.setAlignment(button, Qt.Alignment())
            self.sidebar_header_layout.setAlignment(self.sidebar_menu_button, Qt.Alignment())

            self.sidebar_controls_layout.setDirection(QBoxLayout.LeftToRight)
            self.sidebar_controls_layout.setAlignment(Qt.AlignLeft | Qt.AlignBottom)
            self.sidebar_controls_layout.setSpacing(8)
            for button in self._sidebar_session_control_buttons:
                button.setMinimumSize(self._rail_button_size, self._rail_button_size)
                button.setMaximumSize(16777215, 16777215)
                if not theme.is_pixel():
                    button.setMaximumSize(self._rail_button_size, self._rail_button_size)
                self.sidebar_controls_layout.setAlignment(button, Qt.Alignment())

            self._answer_layout.setContentsMargins(theme.px('xl', 42), theme.px('md', 18), theme.px('xl', 42), theme.px('md', 18))

        self.left_shell.updateGeometry()
        self.center_shell.updateGeometry()
        self._answer_scroll_area.updateGeometry()

    def _build_center_workspace(self) -> QWidget:
        """Build the central answers/chat workspace."""
        panel = PixelPanel()
        panel.set_backdrop(theme.background_image())  # None in the classic theme
        panel.setMinimumWidth(0)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(theme.px('md', 12), 4, theme.px('md', 12), theme.px('sm', 10))
        layout.setSpacing(theme.px('sm', 10))

        # Unified top selector/search bar: visually one cream control like the mockup,
        # while preserving the existing combo, search input and button attributes.
        top_bar_frame = QFrame()
        top_bar_frame.setObjectName("UnifiedSearchBar")
        top_bar_frame.setMinimumWidth(360)
        top_bar_frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        top_bar_frame.setMinimumHeight(54)
        top_bar = QHBoxLayout(top_bar_frame)
        top_bar.setContentsMargins(theme.px('md', 12), 4, 8, 4)
        top_bar.setSpacing(8)
        if not theme.is_pixel():
            top_bar_frame.setMinimumHeight(48)
            top_bar_frame.setStyleSheet(theme.NATIVE_QSS +
                "QFrame#UnifiedSearchBar { background: transparent; border: none; }")
            top_bar.setContentsMargins(4, 0, 4, 0)

        self.scope_combo = QComboBox()
        self.scope_combo.setObjectName("ScopeCombo")
        self.scope_combo.addItem(interface_text("Specific Session"), "current")
        self.scope_combo.addItem(interface_text("Any Session"), "any")
        self.scope_combo.setCurrentIndex(1)
        self._refresh_folder_scope_items()
        self.scope_combo.currentIndexChanged.connect(self._on_scope_changed)
        self.scope_combo.activated.connect(self._activate_folder_scope)
        self.scope_combo.setMinimumHeight(46 if theme.is_pixel() else 40)
        self.scope_combo.setMinimumWidth(140)
        self.scope_combo.setMaximumWidth(210)
        if theme.is_pixel():
            top_bar.addWidget(self.scope_combo, 0)
        else:
            scope_control = QFrame()
            scope_control.setObjectName("WorkspaceScope")
            scope_control.setStyleSheet(theme.NATIVE_QSS + f"""
                QFrame#WorkspaceScope {{ border: 1px solid {theme.semantic('workspace_edge')};
                    border-radius: 11px; }}
                QLabel {{ font-size: 14px; }}
            """)
            scope_layout = QHBoxLayout(scope_control)
            scope_layout.setContentsMargins(theme.px('sm', 10), 0, theme.px('xs', 3), 0)
            scope_layout.setSpacing(8)
            scope_label = QLabel("Scope")
            scope_label.setBuddy(self.scope_combo)
            scope_layout.addWidget(scope_label)
            scope_layout.addWidget(self.scope_combo)
            self.scope_combo.setAccessibleName("Scope")
            from ... import paths
            chevron_name = "icon_chevron_down_dark.svg" if theme.active() == theme.DARK else "icon_chevron_down_light.svg"
            chevron = paths.asset_path("themes", "boring_corporate", "icons", chevron_name).as_posix()
            self.scope_combo.setStyleSheet(theme.NATIVE_QSS + f"""
                QComboBox#ScopeCombo {{ background: transparent; border: 1px solid transparent;
                    padding: 0 20px 0 5px; font-size: 14px; border-radius: 6px; }}
                QComboBox#ScopeCombo:focus {{ border-color: {theme.semantic('focus')}; }}
                QComboBox#ScopeCombo::drop-down {{ subcontrol-origin: padding;
                    subcontrol-position: top right; width: 20px; border: none; }}
                QComboBox#ScopeCombo::down-arrow {{ image: url("{chevron}");
                    width: 12px; height: 12px; border: none; margin: 0; }}
            """)
            top_bar.addWidget(scope_control)
        search_row_layout = top_bar
        if not theme.is_pixel():
            top_bar.addStretch(1)
            search_field = QFrame()
            search_field.setObjectName("WorkspaceSessionField")
            search_field.setMaximumWidth(410)
            search_field.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            search_field.setStyleSheet(theme.NATIVE_QSS + f"""
                QFrame#WorkspaceSessionField {{ border: 1px solid {theme.semantic('control_border')};
                    background: {theme.semantic('canvas')}; border-radius: 12px; }}
            """)
            search_row_layout = QHBoxLayout(search_field)
            search_row_layout.setContentsMargins(theme.px('sm', 10), theme.px('none', 1), theme.px('xs', 3), theme.px('none', 1))
            search_row_layout.setSpacing(theme.px('sm', 6))
            from ..workspace import semantic_icon
            magnifier = QLabel()
            magnifier.setPixmap(semantic_icon("icon_search_dark.svg", "workspace_accent").pixmap(16, 16))
            search_row_layout.addWidget(magnifier)
            top_bar.addWidget(search_field, 4)

        self.session_search_input = QLineEdit()
        self.session_search_input.setObjectName("SessionSearchInput")
        self.session_search_input.setPlaceholderText("Search sessions...")
        self.session_search_input.setMinimumHeight(46 if theme.is_pixel() else 40)
        search_row_layout.addWidget(self.session_search_input, 1)
        if not theme.is_pixel():
            self.session_search_input.setMinimumWidth(60)
            self._workspace_session_date = QLabel()
            self._workspace_session_date.setStyleSheet(theme.NATIVE_QSS +
                f"color: {theme.semantic('secondary')}; font-size: 12px;")
            self._workspace_session_date.hide()
            search_row_layout.addWidget(self._workspace_session_date)

        self.session_search_button = PixelToolButton()
        self.session_search_button.setIcon(self._make_icon("icon_search_dark.svg"))
        self.session_search_button.setIconSize(QSize(28, 28))
        self.session_search_button.setText("⌕")
        self.session_search_button.setToolTip("Show all sessions")
        self.session_search_button.clicked.connect(lambda: self._show_workspace("sessions"))
        self.session_search_button.setStyleSheet(f"QToolButton {{ background: transparent; color: {_C.BLUE_850_B}; border: none; min-width: 46px; min-height: 46px; max-width: 50px; max-height: 50px; }}")
        if not theme.is_pixel():
            self.session_search_button.setStyleSheet(
                corporate_button_qss("ghost", "QToolButton", 34, padding="0px"))
            self.session_search_button.setFixedSize(34, 34)
        if not theme.is_pixel():
            self.session_search_button.setIcon(semantic_icon("icon_chevron_down_dark.svg", "workspace_accent"))
            self.session_search_button.setIconSize(QSize(12, 12))
            self.session_search_button.setAccessibleName("Show all sessions")
        search_row_layout.addWidget(self.session_search_button, 0)
        self.show_all_sessions_button = self.session_search_button

        self._session_completer_map = {}
        self._session_completer_model = QStandardItemModel(self)
        self._session_completer = QCompleter(self._session_completer_model, self)
        self._session_completer.setCompletionMode(QCompleter.UnfilteredPopupCompletion)
        self._session_completer.setMaxVisibleItems(5)
        self._session_completer.activated[QModelIndex].connect(
            lambda index: self._on_session_completer_selected(index.data(Qt.UserRole))
        )
        self._session_completer.setWidget(self.session_search_input)
        self.session_search_input.installEventFilter(self)
        self.session_search_input.textEdited.connect(self._on_workspace_session_query_edited)
        popup = self._session_completer.popup()
        popup.setAccessibleName("Session suggestions")
        popup.setMouseTracking(True)
        popup.setUniformItemSizes(True)
        popup.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        popup.setItemDelegate(SessionSuggestionDelegate(self.session_search_input, popup))
        background, edge = (_C.BLUE_850_C, _C.SKY_550_B) if theme.is_pixel() else (
            theme.semantic("surface"), theme.semantic("workspace_edge")
        )
        popup.setStyleSheet(theme.NATIVE_QSS + f"""
            QAbstractItemView {{ background: {background}; border: 1px solid {edge}; outline: none; }}
        """)
        if not theme.is_pixel():
            self.session_search_input.setStyleSheet(theme.NATIVE_QSS + f"""
                QLineEdit#SessionSearchInput {{ background: transparent; border: 1px solid transparent;
                    border-radius: 6px; padding: 0 3px; font-size: 14px; }}
                QLineEdit#SessionSearchInput:focus {{ border-color: {theme.semantic('focus')}; }}
            """)
        self._refresh_session_completer()

        # Keep capture controls in their own row below the scope bar.
        header_grid = QGridLayout()
        header_grid.setContentsMargins(0, 0, 0, 0)
        header_grid.setVerticalSpacing(0)
        # The mute toggles sit in the tab strip's free right end (see
        # DockWorkspace.set_corner), not in a row of their own.
        self._mute_row = self._build_mute_toggle_row()
        # Centred, but free to widen up to its cap: an AlignHCenter cell would
        # pin it to its size hint, which is narrower than the chat column.
        top_bar_frame.setMaximumWidth(16777215)
        search_row = QHBoxLayout()
        search_row.setContentsMargins(0, 0, 0, 0)
        search_row.addWidget(top_bar_frame, 1)
        header_grid.addLayout(search_row, 0, 0, Qt.AlignTop)
        self.workspace_header = QWidget()
        self.workspace_header.setLayout(header_grid)
        layout.addWidget(self.workspace_header, 0)

        # Tab buttons removed - keeping UI cleaner
        # Original tabs: ANSWERS and CHAT

        self._scope_label = QLabel("Scope: Any session")
        self._scope_label.setObjectName("ScopeLabel")
        self._scope_label.setAlignment(Qt.AlignCenter)
        self._scope_label.setStyleSheet(f"color: {_C.SKY_600_A}; font-weight: bold;")
        self._scope_label.setVisible(True)
        # "📄 N documents" (BU150): beside the label, only for a Specific
        # Session that has documents.
        self._documents_chip = PixelDocumentsChip()
        self._documents_chip.clicked.connect(self._open_scoped_session_documents)
        scope_row = QHBoxLayout()
        scope_row.setContentsMargins(0, 0, 0, 0)
        scope_row.addStretch(1)
        scope_row.addWidget(self._documents_chip)
        scope_row.addStretch(1)
        if theme.is_pixel():
            top_bar.insertWidget(0, self._scope_label, 1)
        self._scope_label.setMinimumWidth(100)
        self._scope_label.setWordWrap(True)
        self._scope_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._scope_label.setStyleSheet("font-size: 16px; font-weight: 600;")
        self.scope_combo.setMinimumWidth(180)
        self.scope_combo.setMaximumWidth(420)
        self.scope_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.scope_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.scope_combo.setMinimumContentsLength(16)
        if theme.is_pixel():
            self.session_search_input.setMaximumWidth(220)
        else:
            self.scope_combo.setMinimumWidth(135)
            self.scope_combo.setMaximumWidth(175)
            self.scope_combo.setMinimumHeight(36)
            self.session_search_input.setMinimumHeight(34)
        self.scope_combo.setItemText(0, "Current session")
        self.scope_combo.setItemText(1, "Any session")
        clear_scope = QPushButton("Clear")
        if not theme.is_pixel():
            clear_scope.setStyleSheet(corporate_button_qss("ghost", "QPushButton", 34, padding="0 8px", font_px=14)
                + f"QPushButton:enabled {{ color: {theme.semantic('workspace_accent')}; }}")
        self.workspace_clear_scope = clear_scope
        clear_scope.setToolTip("Search across any session, including while recording")
        clear_scope.clicked.connect(self._clear_scope)
        top_bar.addWidget(clear_scope)
        layout.addLayout(scope_row)
        self.workspace_session_heading = QLabel()
        self.workspace_session_heading.setStyleSheet('font-size: 21px; font-weight: 600;')
        self.workspace_session_heading.setWordWrap(True)
        self.workspace_session_heading.hide()
        layout.addWidget(self.workspace_session_heading)
        self.chat_name_label = QLabel("New conversation")
        self.chat_name_label.setStyleSheet("font-size: 12px;")
        self.chat_name_label.hide()

        self.session_name_label = QLabel("Session Name:")
        self.session_name_label.setVisible(False)
        self.session_name_input = QLabel("New Session")
        self.session_name_input.setVisible(False)

        self.status_label = QLabel("Ready")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setObjectName("ScopeLabel")
        self.status_label.setVisible(False)
        layout.addWidget(self.status_label)

        self._answer_scroll_area = QScrollArea()
        self._answer_scroll_area.setWidgetResizable(True)
        self._answer_scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._answer_container = QWidget()
        self._answer_layout = QVBoxLayout(self._answer_container)
        self._answer_layout.setSpacing(theme.px('lg', 20))
        self._answer_layout.setContentsMargins(theme.px('xl', 38), 16, theme.px('xl', 38), 16)
        self._answer_layout.addStretch()
        self._answer_scroll_area.setWidget(self._answer_container)
        if not theme.is_pixel():
            self._answer_layout.setSpacing(16)
        # Same pinning as the transcript stream: follow the bottom while the
        # user is there, re-pinning once the new bubble has its real height.
        self._answer_autoscroll = True
        self._answer_scroll_area.verticalScrollBar().valueChanged.connect(
            self._on_answer_scroll_changed
        )
        self._answer_scroll_area.verticalScrollBar().rangeChanged.connect(
            self._on_answer_range_changed
        )
        layout.addWidget(self._answer_scroll_area, 1)
        self.answer_display = None

        input_bar = QFrame()
        self.chat_input_bar = input_bar
        input_bar.setObjectName("ChatInputBar")
        input_bar.setMinimumWidth(0)
        input_bar.setMaximumWidth(self._center_control_max_width)
        input_bar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        input_bar.setMinimumHeight(64)
        input_layout = QHBoxLayout(input_bar)
        input_layout.setContentsMargins(16, theme.px('sm', 7), theme.px('md', 12), theme.px('sm', 7))
        input_layout.setSpacing(8)
        if not theme.is_pixel():
            # A 60px pill: radius 30 in the theme QSS needs this exact height.
            input_bar.setFixedHeight(60)
            input_bar.setStyleSheet(theme.NATIVE_QSS + f"""
                QFrame#ChatInputBar {{ background: {theme.semantic('canvas')};
                    border: 1px solid {theme.semantic('control_border')};
                    border-radius: {theme.RADIUS['sheet']}px; }}
            """)
            from ..ui_kit import apply_shadow
            apply_shadow(input_bar)  # BU278: floating composer, soft token shadow
            input_layout.setContentsMargins(theme.px('sm', 7), theme.px('sm', 6), theme.px('sm', 6), theme.px('sm', 6))
            input_layout.setSpacing(theme.px('sm', 6))

        self.question_input = PixelChatInput()
        self.question_input.setObjectName("QuestionInput")
        self.question_input.setPlaceholderText("Ask…")
        self.question_input.setAccessibleName("Ask a question")
        self.question_input.setMinimumWidth(84)
        self.question_input.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        if theme.is_pixel():
            self.question_input.setFixedHeight(50)
        else:
            self.question_input.setMinimumHeight(48)
            self.question_input.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.question_input.submitted.connect(self._on_ask_clicked)
        input_layout.addWidget(self.question_input, 1)

        self.agent_combo = QComboBox()
        self.agent_combo.setObjectName("AgentCombo")
        # The answer modes from Settings > AI > Answer modes (Research Helper,
        # Concise Helper, ... and the user's own); the choice is remembered.
        self._fill_answer_mode_combo(self.agent_combo)
        self.agent_combo.currentIndexChanged.connect(self._on_agent_combo_changed)
        # A compact, background-less agent label + chevron hugging the bar's
        # right edge, sized to its text rather than a fixed 140px block.
        self.agent_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.agent_combo.setFixedHeight(34)
        self.agent_combo.setMinimumWidth(124)
        self.agent_combo.setMaximumWidth(155)
        self.agent_combo.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.agent_combo.setCursor(Qt.PointingHandCursor)
        self.agent_combo.setToolTip("How the answer is written - edit these in Settings > AI > Answer modes")
        input_layout.addWidget(self.agent_combo, 0, Qt.AlignVCenter | Qt.AlignRight)

        self.ask_button = PixelButton("Ask")
        self.ask_button.clicked.connect(self._on_ask_clicked)
        self.ask_button.setVisible(False)
        input_layout.addWidget(self.ask_button, 0)

        # Boring Corporate (BU157): a round send button closes the pill, as
        # in a chat app. It asks exactly like Ctrl+Enter does.
        self.send_button = None
        if not theme.is_pixel():
            self.send_button = QToolButton()
            self.send_button.setObjectName("SendButton")
            self.send_button.setText("→")
            self.send_button.setAccessibleName("Send question")
            self.send_button.setIconSize(QSize(18, 18))
            self.send_button.setFixedSize(36, 36)
            self.send_button.setCursor(Qt.PointingHandCursor)
            self.send_button.setToolTip("Send (Ctrl+Enter)")
            self.send_button.setStyleSheet(
                corporate_button_qss("primary", "QToolButton#SendButton", 36, padding="0px")
                + f"""QToolButton#SendButton:enabled:!hover:!pressed {{
                    background: {theme.semantic('workspace_primary')};
                    color: {theme.semantic('workspace_on_primary')}; border-radius: 10px; }}
                QToolButton#SendButton:disabled {{ border-radius: 10px; }}""")
            self.send_button.clicked.connect(self._on_ask_clicked)
            self.question_input.textChanged.connect(self._sync_send_button)
            input_layout.addWidget(self.send_button, 0, Qt.AlignVCenter)
            self._sync_send_button()

        self.detach_assistant_button = PixelButton("Detach")
        self.detach_assistant_button.clicked.connect(lambda: self._open_companion(view='chat'))
        self.detach_assistant_button.setVisible(False)
        input_layout.addWidget(self.detach_assistant_button, 0)

        # Keep the cleaned visual bar usable without the visible Ask button.
        self.ask_shortcut = QShortcut(QKeySequence("Ctrl+Return"), self.question_input)
        self.ask_shortcut.activated.connect(self._on_ask_clicked)
        self.ask_enter_shortcut = QShortcut(QKeySequence("Ctrl+Enter"), self.question_input)
        self.ask_enter_shortcut.activated.connect(self._on_ask_clicked)

        # Fixed-width horizontal container for input bar
        input_bar_container = QHBoxLayout()
        input_bar_container.setContentsMargins(0, 0, 0, 0)
        # Let the composer use the full narrow pane. Side spacers center it
        # once the bar reaches its maximum width.
        input_bar_container.addStretch()
        input_bar_container.addWidget(input_bar, 1)
        input_bar_container.addStretch()
        if not theme.is_pixel():
            self._build_empty_chat_state(layout)
        layout.addLayout(input_bar_container, 0)
        self.chat_calendar = QWidget()
        self.chat_calendar.setLayout(QVBoxLayout())
        self.chat_calendar.layout().setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.chat_calendar)
        self.chat_calendar.hide()
        self._chat_agenda_layout = layout
        self.home_actions = QWidget()
        actions = QHBoxLayout(self.home_actions)
        actions.addStretch()
        home_buttons = []
        for label, callback in (("Record", self._on_play_stop_clicked),
                                ("Import", self._home_import),
                                ("Search sessions", lambda: self._show_workspace("sessions"))):
            button = QPushButton(label)
            button.setMinimumHeight(38)
            if label == "Record" and not theme.is_pixel():
                button.setStyleSheet(corporate_button_qss("primary", "QPushButton", 38, font_px=14)
                    + f"""QPushButton:enabled:!hover:!pressed {{
                        background: {theme.semantic('workspace_primary')};
                        color: {theme.semantic('workspace_on_primary')}; border-radius: 9px; }}""")
            button.ensurePolished()
            button.setMinimumWidth(max(95, button.sizeHint().width() + 12))
            button.clicked.connect(callback)
            actions.addWidget(button)
            home_buttons.append(button)
        actions.addStretch()
        self._home_action_reflow = ResponsiveActionRow(self.home_actions, actions, home_buttons)
        layout.addWidget(self.home_actions)
        self.home_actions.setVisible(self._chat_is_empty())
        self.chat_input_bar.setFixedHeight(88 if self._chat_is_empty() else 68)
        if not theme.is_pixel():
            layout.addWidget(self._empty_chat_bottom, 3)

        self.candidate_group = PixelPanel(inner=True)
        candidate_layout = QVBoxLayout(self.candidate_group)
        candidate_layout.setContentsMargins(theme.px('sm', 10), theme.px('sm', 10), theme.px('sm', 10), theme.px('sm', 10))
        self._candidate_title = PixelSectionTitle("SELECT A SESSION")
        candidate_layout.addWidget(self._candidate_title)
        self._candidate_list_widget = QListWidget()
        self._candidate_list_widget.setSelectionMode(QAbstractItemView.SingleSelection)
        self._candidate_list_widget.setMaximumHeight(112)
        self._candidate_list_widget.itemClicked.connect(self._on_candidate_selected)
        candidate_layout.addWidget(self._candidate_list_widget)
        self.use_candidate_button = PixelButton("Use Selected Session")
        self.use_candidate_button.clicked.connect(self._on_use_candidate_clicked)
        self.use_candidate_button.setEnabled(False)
        candidate_layout.addWidget(self.use_candidate_button)
        self.candidate_group.setVisible(False)
        layout.addWidget(self.candidate_group)

        # App Logs widget - muestra solo el último log (una línea)
        self.app_logs_container = QWidget()
        self.app_logs_container.setObjectName("AppLogsContainer")
        self.app_logs_container.setMaximumWidth(1620)
        self.app_logs_container.setMinimumHeight(30)
        # Hiding the log line must not move the chat bar: keep its slot.
        retain = self.app_logs_container.sizePolicy()
        retain.setRetainSizeWhenHidden(True)
        self.app_logs_container.setSizePolicy(retain)
        self.app_logs_layout = QVBoxLayout(self.app_logs_container)
        self.app_logs_layout.setContentsMargins(0, 0, 0, 0)
        self.app_logs_layout.setSpacing(0)
        self.app_logs_layout.addStretch()

        # Establecer fuente un poco más pequeña
        log_font = QFont("Courier New")
        log_font.setPointSize(10)
        log_font.setBold(True)
        self.app_logs_container.setFont(log_font)

        layout.addWidget(self.app_logs_container, 0, Qt.AlignBottom | Qt.AlignHCenter)
        # The menu action was restored from preferences before this existed.
        self._apply_app_logs_visibility(self.show_app_logs_action.isChecked())

        # Almacenar mensajes de log para referencia (solo guardamos el último)
        self._app_logs_messages = []

        return panel

    def _build_empty_chat_state(self, layout):
        """"Where should we begin?" over the input pill, both centred in the
        column while the chat is empty, as in a chat app's start page.

        Two expanding spacers around the heading and the input bar push them
        to the middle; they and the heading are shown only while the answers
        list holds no message, and the answers area is hidden meanwhile.
        """
        self._empty_chat_top = QWidget()
        self._empty_chat_top.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        self._empty_chat_heading = QLabel(self._home_greeting())
        self._empty_chat_heading.setWordWrap(True)
        self._empty_chat_heading.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._empty_chat_heading.setAlignment(Qt.AlignCenter)
        self._empty_chat_heading.setStyleSheet(theme.NATIVE_QSS + (
            f"QLabel {{ color: {theme.semantic('text')}; background: transparent; border: none;"
            f" font-family: '{theme.display_font_family()}'; font-size: 25px;"
            " font-weight: 600; padding-bottom: 25px; }"))
        self._empty_chat_bottom = QWidget()
        self._empty_chat_bottom.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        layout.addWidget(self._empty_chat_top, 2)
        layout.addWidget(self._empty_chat_heading, 0)
        self._answer_container.installEventFilter(self)
        self._empty_chat_shown = None
        self._sync_empty_chat_state()

    def _chat_is_empty(self) -> bool:
        # Children, not layout items: rows are reparented into the container
        # before the layout lists them, and a cleared row stays a child until
        # its deleteLater runs - ChildAdded / ChildRemoved bracket both.
        container = getattr(self, '_answer_container', None)
        if container is None:
            return False
        return not any(isinstance(child, QWidget) and not child.isWindow()
                       for child in container.children())

    def _sync_empty_chat_state(self):
        if getattr(self, '_empty_chat_heading', None) is None:
            return
        empty = self._chat_is_empty()
        if empty == self._empty_chat_shown:
            return
        self._empty_chat_shown = empty
        if hasattr(self, 'home_actions'):
            self.home_actions.setVisible(empty)
        if hasattr(self, "chat_calendar"):
            self.chat_calendar.setVisible(empty and self.chat_calendar.layout().count() > 0)
        if hasattr(self, "chat_agenda"):
            self._refresh_chat_agenda(fetch=False)
        if hasattr(self, "chat_input_bar"):
            self.chat_input_bar.setFixedHeight(88 if empty else 68)
        self._answer_scroll_area.setVisible(not empty)
        self._empty_chat_top.setVisible(empty)
        self._empty_chat_heading.setVisible(empty)
        self._empty_chat_bottom.setVisible(empty)

    def _sync_send_button(self):
        if self.send_button is not None:
            self.send_button.setEnabled(bool(self.question_input.toPlainText().strip()))

    @staticmethod
    def _make_inserted_caption(alignment) -> QLabel:
        """Small muted "Inserted Transcript" label under a transcripts title
        (BU138 main panel, BU139 detached window). Starts hidden."""
        caption = QLabel("Inserted Transcript")
        caption.setAlignment(alignment)
        caption.setStyleSheet(
            f"QLabel {{ color: {_C.BLUE_350}; background: transparent; border: none; }}"
        )
        font = QFont("Courier New")
        font.setPointSize(9)
        font.setBold(True)
        caption.setFont(font)
        caption.setVisible(False)
        return caption

    def _add_filter_actions(self, menu: QMenu, combo: QComboBox, current: str):
        """One checkable action per filter option; choosing one selects it in ``combo``."""
        for value, label in self._transcript_filter_options():
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(current == value)
            action.triggered.connect(
                lambda _checked=False, v=value: combo.setCurrentIndex(max(combo.findData(v), 0)))

    def _create_status_bar(self):
        """Create the status bar."""
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage('Ready')
        self.status_bar.hide()
        self._perf_label = QLabel('')
        self.status_bar.addPermanentWidget(self._perf_label)
        self._perf_timer = QTimer(self)
        self._perf_timer.setInterval(2000)
        self._perf_timer.timeout.connect(self._update_perf_readout)
        self._perf_meter = None
        self._apply_perf_readout()

    def _apply_perf_readout(self):
        """Show or hide the optional Performance readout (BU182)."""
        from ... import perf_monitor
        on = bool(self._get_preference('show_performance_readout', False))
        self._perf_label.setVisible(on)
        if on:
            if self._perf_meter is None:
                self._perf_meter = perf_monitor.CpuMeter()
            self.status_bar.show()
            self._update_perf_readout()
            self._perf_timer.start()
        else:
            self._perf_timer.stop()
            self.status_bar.hide()

    def _update_perf_readout(self):
        from ... import perf_monitor
        text, tip = perf_monitor.readout(self._perf_meter or perf_monitor.CpuMeter())
        self._perf_label.setText(text)
        self._perf_label.setToolTip(tip)
