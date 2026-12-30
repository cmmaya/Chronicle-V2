"""Editorial chat rendering and the opt-in transcript evidence convention."""
from .theme import PALETTE as _C
from html import escape
from functools import lru_cache
import base64
import re

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt, QRectF
from PySide6.QtGui import QFont, QFontMetrics, QImage, QPainter, QColor

from ..assistant.answer_modes import TRANSCRIPT_EVIDENCE
from . import theme


_CLOCK = r"[0-9]{2,}:[0-5][0-9]:[0-5][0-9]"
_TAG = rf"{_CLOCK}(?:[ \t]*[-–—][ \t]*{_CLOCK})?"
_HEADER = re.compile(rf"^ {{0,3}}> \[Transcript: ([^\r\n]+)\] ({_TAG}(?:, {_TAG})*)[ \t]*$")
_QUOTE = re.compile(r"^ {0,3}> (.*)$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def chat_font_css() -> str:
    """Use shared UI typography with the larger chat reading size."""
    if theme.is_pixel():
        return ""
    family = theme.font_family()
    return f'font-family: "{family}"; font-size: 18px;'


@lru_cache(maxsize=512)
def _pill_image(tag: str, background: str, foreground: str, family: str):
    """Qt rich text ignores span border-radius; paint a crisp inline pill."""
    font = QFont(family)
    font.setPixelSize(13)
    font.setWeight(QFont.DemiBold)
    width = QFontMetrics(font).horizontalAdvance(tag) + 20
    height = 26
    image = QImage(width * 2, height * 2, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.scale(2, 2)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(background))
    painter.drawRoundedRect(QRectF(0, 0, width, height), height / 2, height / 2)
    painter.setFont(font)
    painter.setPen(QColor(foreground))
    painter.drawText(QRectF(0, 0, width, height), Qt.AlignCenter, tag)
    painter.end()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, 'PNG')
    return base64.b64encode(bytes(data)).decode('ascii'), width, height


def _tag_html(tag: str, link_times: bool) -> str:
    colors = (_C.TEAL_850_A, _C.GREEN_150) if theme.is_pixel() or theme.active() == theme.DARK else (
        _C.GREEN_100_A, _C.GREEN_750_A)
    encoded, width, height = _pill_image(tag, *colors, theme.font_family())
    # Keep the literal timestamp as alt/title text for accessibility.
    body = (f'<img src="data:image/png;base64,{encoded}" width="{width}" height="{height}" '
            f'alt="{escape(tag, quote=True)}" title="{escape(tag, quote=True)}" '
            f'style="vertical-align:middle;" />')
    if link_times:
        moment = re.match(_CLOCK, tag).group()
        return f'<a href="t:{moment}">{body}</a>'
    return body


def _source_html(source: str, tags: str, quote: list[str], link_times: bool) -> str:
    badge_row = " ".join(_tag_html(tag, link_times) for tag in tags.split(", "))
    citation = f'<span style="font-size:14px; font-weight:600;">{escape(source)}</span> {badge_row}'
    if quote:
        citation += "<br><i>" + "<br>".join(escape(line) for line in quote) + "</i>"
    return citation


def render_chat(text: str, markdown_line, join_lines, *, presentation=None, link_times=False):
    """Render complete citation groups while keeping Markdown and code separate.

    The caller supplies the existing Markdown renderer for ordinary text. Model
    strings in evidence groups are escaped as literal source names and wording.
    """
    lines = (text or "").splitlines() or [""]
    parts = []
    fence = None
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        marker = _FENCE.fullmatch(line)
        if fence or marker:
            parts.append(f'<span style="font-family:monospace;">{escape(line)}</span>')
            if marker:
                mark, remainder = marker.groups()
                if fence is None:
                    fence = mark
                elif mark[0] == fence[0] and len(mark) >= len(fence) and not remainder.strip():
                    fence = None
            continue

        header = _HEADER.fullmatch(line) if presentation == TRANSCRIPT_EVIDENCE else None
        if header is None or not header[1].strip():
            parts.append(markdown_line(line))
            continue

        quote = []
        while index < len(lines):
            body = _QUOTE.fullmatch(lines[index])
            # A following source header, even a malformed one, starts its own block.
            if body is None or body[1].startswith("[Transcript:"):
                break
            quote.append(body[1])
            index += 1
        parts.append(_source_html(*header.groups(), quote, link_times))

    paragraph = '<p style="margin-top:0; margin-bottom:11px; line-height:125%;">'
    paragraphs = []
    block = []
    for part in parts:
        if part:
            block.append(part)
        elif block:
            paragraphs.append(f"{paragraph}{join_lines(block)}</p>")
            block = []
    if block:
        paragraphs.append(f"{paragraph}{join_lines(block)}</p>")
    return "".join(paragraphs)
