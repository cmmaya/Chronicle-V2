"""Live Markdown editor for session notes.

Notes are stored as Markdown, one line per block, so search, the assistant
and Enhance notes keep reading plain Markdown. While editing, the syntax is
rendered and hidden as you type, like Typora or Notion:

* ``# `` … ``###### `` become headings, ``- `` / ``* `` bullets, ``1. ``
  numbered items, ``- [ ] `` checkboxes (click to tick), ``> `` quotes and
  ``---`` (then Enter) a divider. Backspace at the start of such a line turns
  it back into a paragraph; Tab / Shift+Tab nest list items.
* ``**bold**``, ``*italic*``, ```code```, ``~~strike~~`` and
  ``[text](url)`` are applied when the closing mark is typed.
* ``![alt](path)`` shows the image, centred and scaled to the width.

``toPlainText()`` returns the Markdown so callers see what is stored.
"""
from .theme import PALETTE as _C
from dataclasses import dataclass, field
import os
import re

from PySide6.QtCore import QTimer, QUrl, Qt, Signal
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QImage, QTextBlockFormat, QTextCharFormat, QTextCursor,
    QTextDocument, QTextFormat, QTextImageFormat, QTextListFormat,
)
from PySide6.QtWidgets import QTextEdit

KIND = QTextFormat.UserProperty + 1      # block: "quote" / "rule"
INLINE = QTextFormat.UserProperty + 2    # char: frozenset of inline marks
IMAGE_ALT = QTextFormat.UserProperty + 3  # image: alt text

HEADING_SIZE = {1: 3, 2: 2, 3: 1, 4: 0, 5: 0, 6: 0}
OBJECT = "￼"
MAX_IMAGE_HEIGHT = 520
# Qt reads file:// images straight from disk at full size, so images use their
# own scheme and the scaled copy registered as a document resource.
IMAGE_SCHEME = "chronicle-note-image"


def image_url(path):
    url = QUrl()
    url.setScheme(IMAGE_SCHEME)
    url.setPath(path)
    return url


def image_path(name):
    url = QUrl(name)
    return url.path() if url.scheme() == IMAGE_SCHEME else (url.toLocalFile() or name)

_BLOCK = re.compile(
    r"^(?P<indent> *)(?:"
    r"(?P<heading>#{1,6})\s+"
    r"|[-+*]\s+\[(?P<task>[ xX])\]\s+"
    r"|(?P<bullet>[-+*])\s+"
    r"|(?P<number>\d{1,9})[.)]\s+"
    r"|(?P<quote>>)\s?)")
_RULE = re.compile(r"^ *(?:-{3,}|\*{3,}|_{3,}) *$")
_INLINE = re.compile(
    r"(?P<image>!\[(?P<alt>[^\]]*)\]\((?:<(?P<ipath>[^>]+)>|(?P<ipath2>[^)<>]+?))\))"
    r"|(?P<link>\[(?P<ltext>[^\]]+)\]\((?P<href>[^)\s]+)\))"
    r"|`(?P<code>[^`]+)`"
    r"|\*\*(?=\S)(?P<bold>.+?)(?<=\S)\*\*"
    r"|(?<![\w_])__(?=\S)(?P<bold2>.+?)(?<=\S)__(?![\w_])"
    r"|~~(?=\S)(?P<strike>.+?)(?<=\S)~~"
    r"|(?<!\*)\*(?![\s*])(?P<italic>[^*]+?)(?<![\s*])\*(?!\*)"
    r"|(?<![\w_])_(?![\s_])(?P<italic2>[^_]+?)(?<![\s_])_(?![\w_])")


@dataclass
class Span:
    text: str
    marks: frozenset = frozenset()
    href: str = ""
    image: str = ""  # local file path for an image span


@dataclass
class LineSpec:
    heading: int = 0
    quote: bool = False
    rule: bool = False
    list_style: int = 0  # 0, or a QTextListFormat.Style value
    indent: int = 1
    marker: QTextBlockFormat.MarkerType = QTextBlockFormat.MarkerType.NoMarker
    spans: list = field(default_factory=list)

    @property
    def text(self):
        return "".join(OBJECT if span.image else span.text for span in self.spans)

    @property
    def image_only(self):
        return len(self.spans) == 1 and bool(self.spans[0].image)


def parse_inline(text, marks=frozenset(), href=""):
    spans = []
    position = 0
    for match in _INLINE.finditer(text):
        if match.start() > position:
            spans.append(Span(text[position:match.start()], marks, href))
        position = match.end()
        kind = match.lastgroup if match.group("image") is None else "image"
        if match.group("image") is not None:
            spans.append(Span(match.group("alt"), marks, href,
                              image=match.group("ipath") or match.group("ipath2")))
        elif match.group("link") is not None:
            spans += parse_inline(match.group("ltext"), marks, match.group("href"))
        elif match.group("code") is not None:
            spans.append(Span(match.group("code"), marks | {"code"}, href))
        else:
            name = {"bold2": "bold", "italic2": "italic"}.get(kind, kind)
            spans += parse_inline(match.group(kind), marks | {name}, href)
    if position < len(text):
        spans.append(Span(text[position:], marks, href))
    return spans


def parse_line(line, *, rules=True):
    """Markdown line -> LineSpec (what the block should look like)."""
    spec = LineSpec()
    if rules and _RULE.match(line):
        spec.rule = True
        return spec
    match = _BLOCK.match(line)
    body = line
    if match:
        body = line[match.end():]
        indent = len(match.group("indent")) // 2 + 1
        if match.group("heading"):
            spec.heading = len(match.group("heading"))
        elif match.group("quote"):
            spec.quote = True
        else:
            spec.indent = indent
            spec.list_style = (QTextListFormat.Style.ListDecimal if match.group("number")
                               else QTextListFormat.Style.ListDisc)
            if match.group("task") is not None:
                spec.marker = (QTextBlockFormat.MarkerType.Unchecked if match.group("task") == " "
                               else QTextBlockFormat.MarkerType.Checked)
    spec.spans = parse_inline(body)
    return spec


def _image_markdown(alt, path):
    target = f"<{path}>" if re.search(r"[\s()<>]", path) else path
    return f"![{alt}]({target})"


def inline_markdown(block):
    """Rebuild the Markdown of a block's text from its fragments."""
    pieces = []  # (text, marks, href) with neighbours merged
    iterator = block.begin()
    while not iterator.atEnd():
        fragment = iterator.fragment()
        iterator += 1
        if not fragment.isValid():
            continue
        fmt = fragment.charFormat()
        if fmt.isImageFormat():
            image = fmt.toImageFormat()
            path = image_path(image.name())
            alt = image.property(IMAGE_ALT) or ""
            pieces.extend((_image_markdown(alt, path), None, "") for _ in fragment.text())
            continue
        marks = fmt.property(INLINE) or frozenset()
        href = fmt.anchorHref() if fmt.isAnchor() else ""
        text = fragment.text().replace(" ", " ").replace(" ", " ")
        if pieces and pieces[-1][1] is not None and pieces[-1][1:] == (marks, href):
            pieces[-1] = (pieces[-1][0] + text, marks, href)
        else:
            pieces.append((text, frozenset(marks), href))
    out = []
    for text, marks, href in pieces:
        if marks is None:
            out.append(text)
            continue
        if "code" in marks:
            text = f"`{text}`"
        if "italic" in marks:
            text = f"*{text}*"
        if "bold" in marks:
            text = f"**{text}**"
        if "strike" in marks:
            text = f"~~{text}~~"
        if href:
            text = f"[{text}]({href})"
        out.append(text)
    return "".join(out)


def block_markdown(block):
    fmt = block.blockFormat()
    if fmt.property(KIND) == "rule" and not block.text():
        return "---"
    text = inline_markdown(block)
    text_list = block.textList()
    if text_list is not None:
        list_format = text_list.format()
        indent = "  " * max(0, list_format.indent() - 1)
        marker = fmt.marker()
        if marker == QTextBlockFormat.MarkerType.Checked:
            prefix = "- [x] "
        elif marker == QTextBlockFormat.MarkerType.Unchecked:
            prefix = "- [ ] "
        elif list_format.style() == QTextListFormat.Style.ListDecimal:
            prefix = f"{text_list.itemNumber(block) + 1}. "
        else:
            prefix = "- "
        return indent + prefix + text
    if fmt.headingLevel():
        return "#" * fmt.headingLevel() + " " + text
    if fmt.property(KIND) == "quote":
        return "> " + text
    return text


def _signature(block):
    fmt = block.blockFormat()
    text_list = block.textList()
    listing = None
    if text_list is not None:
        listing = (text_list.format().style(), text_list.format().indent(), fmt.marker())
    return (fmt.headingLevel(), fmt.property(KIND) == "quote", fmt.property(KIND) == "rule",
            listing, block.text())


def _spec_signature(spec):
    listing = (spec.list_style, spec.indent, spec.marker) if spec.list_style else None
    return spec.heading, spec.quote, spec.rule, listing, spec.text


class MarkdownEditor(QTextEdit):
    """Rich editor whose source of truth is one Markdown line per block."""

    # Formatting changed without text being typed (checkbox ticked, nesting).
    structure_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptRichText(False)
        self.setTabChangesFocus(False)
        self.image_saver = None  # callable(QImage) -> path, for pasted images
        document = self.document()
        document.setIndentWidth(22)
        document.setDocumentMargin(6)
        self._images = {}  # path -> full-size QImage
        self._fit_timer = QTimer(self, singleShot=True, interval=60)
        self._fit_timer.timeout.connect(self._fit_images)
        self._fitted_width = 0
        self.quiet = False  # True while only the layout of images is refreshed

    # -- Markdown in and out --------------------------------------------------

    def toPlainText(self):
        return "\n".join(self.markdown_lines())

    def markdown_lines(self):
        lines = []
        block = self.document().firstBlock()
        while block.isValid():
            lines.append(block_markdown(block))
            block = block.next()
        return lines

    def setPlainText(self, text):
        self.set_markdown(text.split("\n"))

    def set_markdown(self, lines):
        document = self.document()
        document.setUndoRedoEnabled(False)
        self.clear()
        cursor = QTextCursor(document)
        cursor.beginEditBlock()
        for index, line in enumerate(lines or [""]):
            if index:
                cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
            self._render(cursor.block(), parse_line(line))
            cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.endEditBlock()
        document.setUndoRedoEnabled(True)
        self.moveCursor(QTextCursor.MoveOperation.End)

    # -- Rendering one block --------------------------------------------------

    def _base_format(self, spec):
        fmt = QTextCharFormat()
        fmt.setProperty(INLINE, frozenset())
        if spec.heading:
            fmt.setFontWeight(QFont.Weight.Bold)
            fmt.setProperty(QTextFormat.FontSizeAdjustment, HEADING_SIZE[spec.heading])
        else:
            fmt.setFontWeight(QFont.Weight.Normal)
            fmt.setProperty(QTextFormat.FontSizeAdjustment, 0)
        fmt.setFontItalic(spec.quote)
        return fmt

    def _span_format(self, base, span):
        fmt = QTextCharFormat(base)
        fmt.setProperty(INLINE, span.marks)
        if "bold" in span.marks:
            fmt.setFontWeight(QFont.Weight.Bold)
        if "italic" in span.marks:
            fmt.setFontItalic(True)
        if "strike" in span.marks:
            fmt.setFontStrikeOut(True)
        if "code" in span.marks:
            fmt.setFontFamilies(["monospace"])
            fmt.setFontFixedPitch(True)
            fmt.setBackground(QColor(127, 127, 127, 60))
        if span.href:
            fmt.setAnchor(True)
            fmt.setAnchorHref(span.href)
            fmt.setFontUnderline(True)
            fmt.setForeground(QColor(_C.BLUE_250))  # readable on the dark themes
            fmt.setToolTip(f"{span.href}\nCtrl+click to open")
        return fmt

    def _render(self, block, spec):
        cursor = QTextCursor(block)
        cursor.beginEditBlock()
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
        if block.textList() is not None:
            block.textList().remove(block)
        block_format = QTextBlockFormat()
        block_format.setHeadingLevel(spec.heading)
        if spec.heading:
            block_format.setTopMargin(6)
            block_format.setBottomMargin(2)
        if spec.quote:
            block_format.setProperty(KIND, "quote")
            block_format.setLeftMargin(14)
        if spec.rule:
            block_format.setProperty(KIND, "rule")
            block_format.setProperty(QTextFormat.BlockTrailingHorizontalRulerWidth, 1)
        if spec.image_only:
            block_format.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            block_format.setTopMargin(4)
            block_format.setBottomMargin(4)
        cursor.setBlockFormat(block_format)
        base = self._base_format(spec)
        cursor.setBlockCharFormat(base)
        if spec.list_style:
            self._join_list(cursor, spec)
            if spec.marker != QTextBlockFormat.MarkerType.NoMarker:
                block_format = cursor.blockFormat()
                block_format.setMarker(spec.marker)
                cursor.setBlockFormat(block_format)
        for span in spec.spans:
            if span.image and self._insert_image(cursor, span, base):
                continue
            if span.image:  # missing file: keep the Markdown visible
                cursor.insertText(_image_markdown(span.text, span.image), base)
                continue
            cursor.insertText(span.text, self._span_format(base, span))
        cursor.setCharFormat(base)
        cursor.endEditBlock()

    def _join_list(self, cursor, spec):
        block = cursor.block()
        previous = block.previous()
        while previous.isValid() and previous.textList() is not None:
            candidate = previous.textList()
            list_format = candidate.format()
            if list_format.indent() == spec.indent and list_format.style() == spec.list_style:
                candidate.add(block)
                return
            if list_format.indent() < spec.indent:
                break
            previous = previous.previous()
        list_format = QTextListFormat()
        list_format.setStyle(spec.list_style)
        list_format.setIndent(spec.indent)
        cursor.createList(list_format)

    # -- Images ---------------------------------------------------------------

    def _image_size(self, path):
        """Display size of ``path``: fit the width, at most MAX_IMAGE_HEIGHT tall."""
        image = self._images.get(path)
        if image is None:
            image = QImage(path)
            if image.isNull():
                return None
            self._images[path] = image
        width, height = image.width(), image.height()
        available = max(80, self.viewport().width() - 2 * int(self.document().documentMargin()) - 14)
        scale = min(1.0, available / width, MAX_IMAGE_HEIGHT / height)
        return max(1, int(width * scale)), max(1, int(height * scale))

    def _publish_image(self, path):
        """Register a scaled copy as the document resource for ``path``.

        Images are sized through their resource, not their format, so a window
        resize never edits the document (no undo steps, no autosave)."""
        size = self._image_size(path)
        if size is None:
            return None
        ratio = self.devicePixelRatioF() or 1.0
        scaled = self._images[path].scaled(
            int(size[0] * ratio), int(size[1] * ratio),
            Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        scaled.setDevicePixelRatio(ratio)
        name = image_url(path)
        self.document().addResource(QTextDocument.ResourceType.ImageResource, name, scaled)
        return name.toString()

    def _insert_image(self, cursor, span, base):
        path = os.path.abspath(os.path.expanduser(span.image))
        name = self._publish_image(path)
        if name is None:
            return False
        fmt = QTextImageFormat()
        fmt.setName(name)
        fmt.setProperty(IMAGE_ALT, span.text)
        fmt.setToolTip("Double-click to open the image")
        cursor.insertImage(fmt)
        cursor.setCharFormat(base)
        return True

    def insert_image_block(self, path, alt="Screenshot"):
        """Put ``path`` on its own centred line at the cursor."""
        cursor = self.textCursor()
        cursor.beginEditBlock()
        if cursor.block().text().strip():
            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
        self._render(cursor.block(), parse_line(_image_markdown(alt, path)))
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
        self._render(cursor.block(), LineSpec())
        cursor.endEditBlock()
        self.setTextCursor(cursor)
        self.ensureCursorVisible()
        self.structure_changed.emit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._images and abs(self.viewport().width() - self._fitted_width) > 4:
            self._fit_timer.start()

    def _fit_images(self):
        self._fitted_width = self.viewport().width()
        for path in list(self._images):
            self._publish_image(path)
        document = self.document()
        self.quiet = True
        try:
            document.markContentsDirty(0, document.characterCount())
        finally:
            self.quiet = False

    def _image_at(self, pos):
        cursor = self.cursorForPosition(pos)
        for offset in (0, 1):
            probe = QTextCursor(cursor)
            probe.setPosition(max(0, cursor.position() - offset) + 1)
            fmt = probe.charFormat()
            if fmt.isImageFormat():
                return image_path(fmt.toImageFormat().name())
        return None

    # -- Live formatting while typing ----------------------------------------

    def refresh_block(self, block, *, rules=False, prefix=None):
        """Re-render ``block`` if its Markdown now means something else.

        ``prefix`` replaces the block style Qt copied into it (pasted lines
        carry their own); None keeps the block's current style."""
        if prefix is None:
            source = block_markdown(block)
        else:
            source = prefix + inline_markdown(block)
        spec = parse_line(source, rules=rules)
        if _spec_signature(spec) == _signature(block):
            return False
        cursor = self.textCursor()
        inside = block.contains(cursor.position())
        from_end = block.position() + block.length() - 1 - cursor.position()
        self._render(block, spec)
        if inside:
            end = block.position() + block.length() - 1
            cursor.setPosition(max(block.position(), end - max(0, from_end)))
            cursor.setCharFormat(self._base_format(spec))
            self.setTextCursor(cursor)
        return True

    def insertPlainText(self, text):
        cursor = self.textCursor()
        start = cursor.selectionStart()
        block = self.document().findBlock(start)
        markdown = block_markdown(block)
        prefix = markdown[:len(markdown) - len(inline_markdown(block))]
        at_start = start == block.position()
        super().insertPlainText(text)
        document = self.document()
        block = document.findBlock(start)
        last = document.findBlock(self.textCursor().position())
        if block == last:
            self.refresh_block(block, rules=True)
            return
        # The line's own style stays with its original text: on the first
        # new line when typing after its start, else on the last one.
        first = block
        while block.isValid():
            own = prefix if block == (last if at_start else first) else ""
            self.refresh_block(block, rules=True, prefix=own)
            if block == last:
                break
            block = block.next()

    def canInsertFromMimeData(self, source):
        return source.hasImage() or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source):
        if source.hasImage() and self.image_saver is not None:
            image = QImage(source.imageData())
            path = self.image_saver(image) if not image.isNull() else None
            if path:
                self.insert_image_block(path)
            return
        if source.hasText():
            self.insertPlainText(source.text())

    def _set_block_spec(self, block, spec):
        cursor = self.textCursor()
        from_end = block.position() + block.length() - 1 - cursor.position()
        self._render(block, spec)
        end = block.position() + block.length() - 1
        cursor.setPosition(max(block.position(), end - max(0, from_end)))
        self.setTextCursor(cursor)
        self.structure_changed.emit()

    def keyPressEvent(self, event):
        key = event.key()
        cursor = self.textCursor()
        block = cursor.block()
        spec = parse_line(block_markdown(block))
        plain = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier in (
            Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier)

        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not cursor.hasSelection():
            if (spec.list_style or spec.quote) and not block.text():
                spec.list_style = 0
                spec.quote = False
                spec.marker = QTextBlockFormat.MarkerType.NoMarker
                self._set_block_spec(block, spec)  # empty item: leave the list
                return
            if _RULE.match(block.text()) and block.textList() is None:
                self._render(block, parse_line("---"))
            cursor = self.textCursor()
            cursor.beginEditBlock()
            cursor.insertBlock()
            new_block = cursor.block()
            new_spec = parse_line(inline_markdown(new_block))
            if spec.list_style and not spec.rule:
                new_spec.list_style, new_spec.indent = spec.list_style, spec.indent
                if spec.marker != QTextBlockFormat.MarkerType.NoMarker:
                    new_spec.marker = QTextBlockFormat.MarkerType.Unchecked
            new_spec.quote = spec.quote
            self._render(new_block, new_spec)
            cursor.endEditBlock()
            cursor.setPosition(new_block.position())
            self.setTextCursor(cursor)
            self.ensureCursorVisible()
            return

        if (key == Qt.Key.Key_Backspace and not cursor.hasSelection() and cursor.atBlockStart()
                and (spec.list_style or spec.heading or spec.quote)):
            if spec.list_style and spec.indent > 1:
                spec.indent -= 1
            else:
                spec.list_style = spec.heading = 0
                spec.quote = False
                spec.marker = QTextBlockFormat.MarkerType.NoMarker
            self._set_block_spec(block, spec)
            return

        if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab) and spec.list_style:
            back = key == Qt.Key.Key_Backtab or event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            spec.indent = max(1, min(6, spec.indent + (-1 if back else 1)))
            self._set_block_spec(block, spec)
            return

        super().keyPressEvent(event)
        if plain and event.text() and event.text().isprintable():
            self.refresh_block(self.textCursor().block())

    # -- Mouse: checkboxes, links, images ------------------------------------

    def _marker_hit(self, pos):
        cursor = self.cursorForPosition(pos)
        block = cursor.block()
        if block.blockFormat().marker() == QTextBlockFormat.MarkerType.NoMarker:
            return None
        start = QTextCursor(block)
        text_left = self.cursorRect(start).left()
        rect = self.cursorRect(start)
        if rect.top() - 2 <= pos.y() <= rect.bottom() + 2 and text_left - 26 <= pos.x() < text_left:
            return block
        return None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            block = self._marker_hit(event.position().toPoint())
            if block is not None:
                cursor = QTextCursor(block)
                fmt = block.blockFormat()
                checked = fmt.marker() == QTextBlockFormat.MarkerType.Checked
                fmt.setMarker(QTextBlockFormat.MarkerType.Unchecked if checked
                              else QTextBlockFormat.MarkerType.Checked)
                cursor.setBlockFormat(fmt)
                self.structure_changed.emit()
                return
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                href = self.anchorAt(event.position().toPoint())
                if href:
                    QDesktopServices.openUrl(QUrl.fromUserInput(href))
                    return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        path = self._image_at(event.position().toPoint())
        if path and os.path.exists(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
            return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        point = event.position().toPoint()
        pointer = self._marker_hit(point) is not None or (
            event.modifiers() & Qt.KeyboardModifier.ControlModifier and self.anchorAt(point))
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if pointer
                                  else Qt.CursorShape.IBeamCursor)


__all__ = ["MarkdownEditor", "block_markdown", "parse_line", "parse_inline", "QTextDocument"]
