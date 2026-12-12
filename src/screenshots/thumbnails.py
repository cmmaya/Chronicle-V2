"""Small, disposable filmstrip thumbnails stored beside their source images."""
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile, QSize, Qt
from PySide6.QtGui import QImage, QImageReader


THUMBNAIL_SIZE = QSize(256, 256)


def thumbnail_path(path: str | Path) -> Path:
    source = Path(path)
    return source.with_name(f".{source.name}.thumb.jpg")


def get_thumbnail(path: str | Path, image: QImage | None = None) -> QImage:
    """Read a cached thumbnail, or create it from the source or supplied image."""
    source = Path(path)
    cache = thumbnail_path(source)
    try:
        source_mtime = source.stat().st_mtime_ns
    except OSError:
        return QImage()
    try:
        if cache.stat().st_mtime_ns >= source_mtime:
            cached = QImage(str(cache))
            if not cached.isNull():
                return cached
    except OSError:
        pass

    if image is None:
        reader = QImageReader(str(source))
        reader.setAutoTransform(True)
        size = reader.size()
        if size.isValid() and (size.width() > 256 or size.height() > 256):
            reader.setScaledSize(size.scaled(THUMBNAIL_SIZE, Qt.KeepAspectRatio))
        image = reader.read()
    if image.isNull():
        return image
    if image.width() > 256 or image.height() > 256:
        image = image.scaled(THUMBNAIL_SIZE, Qt.KeepAspectRatio, Qt.SmoothTransformation)

    output = QSaveFile(str(cache))
    if output.open(QIODevice.WriteOnly) and image.save(output, "JPEG", 80):
        output.commit()
    return image
