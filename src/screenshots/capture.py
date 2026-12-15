import json
import logging
import sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path
from datetime import datetime
from typing import Optional

from PySide6.QtGui import QGuiApplication, QCursor, QImage, QImageWriter
from PySide6.QtWidgets import QInputDialog, QLineEdit
from PySide6.QtCore import QIODevice, QRect, QSaveFile

from .. import paths
from .thumbnails import get_thumbnail, thumbnail_path
from .snipping import SnippingOverlay

logger = logging.getLogger(__name__)


DEFAULT_FORMAT = "webp"
DEFAULT_QUALITY = 90
SCREENSHOT_FORMATS = {"webp": "WEBP", "png": "PNG", "jpeg": "JPEG"}
EXTENSIONS = {"WEBP": ".webp", "PNG": ".png", "JPEG": ".jpg"}


def screenshot_format(preference: str) -> str:
    format_name = SCREENSHOT_FORMATS.get(preference, "WEBP")
    if format_name == "WEBP" and b"webp" not in QImageWriter.supportedImageFormats():
        return "JPEG"
    return format_name


def _write_image(image: QImage, path: Path, format_name: str, quality: int):
    output = QSaveFile(str(path))
    if not output.open(QIODevice.WriteOnly):
        raise OSError(f"Could not save screenshot. Check free space and folder permissions: {path}")
    quality = -1 if format_name == "PNG" else quality
    if not image.save(output, format_name, quality) or not output.commit():
        raise OSError(f"Could not save screenshot. Check free space and folder permissions: {path}")


def convert_existing_screenshots(db, preference: str, quality: int) -> dict:
    """Convert tracked PNGs on a worker, switching all matching paths in one transaction."""
    conn = db.connection
    format_name = screenshot_format(preference)
    result = {"converted": 0, "skipped": 0, "failed": 0, "bytes_saved": 0}
    if format_name == "PNG":
        return result
    sources = conn.execute(
        "SELECT DISTINCT filepath FROM screenshots WHERE lower(filepath) LIKE '%.png'"
    ).fetchall()
    for (filepath,) in sources:
        source = Path(filepath)
        target = source.with_suffix(EXTENSIONS[format_name])
        published = False
        try:
            original_size = source.stat().st_size
            image = QImage(str(source))
            if image.isNull():
                raise OSError(f"Could not read screenshot: {source}")
            with TemporaryDirectory(dir=source.parent, ignore_cleanup_errors=True) as directory:
                staged = Path(directory) / target.name
                _write_image(image, staged, format_name, quality)
                savings = original_size - staged.stat().st_size
                if savings <= 0:
                    result["skipped"] += 1
                    continue
                with conn:
                    updated = conn.execute(
                        "UPDATE screenshots SET filepath = ? WHERE filepath = ?",
                        (str(target), filepath),
                    ).rowcount
                    if not updated:
                        continue
                    if target.exists():
                        raise FileExistsError(target)
                    staged.replace(target)
                    published = True
        except (OSError, sqlite3.Error):
            if published:
                try:
                    target.unlink()
                except OSError:
                    logger.warning("Could not remove incomplete conversion %s", target, exc_info=True)
            logger.warning("Could not convert screenshot %s", source, exc_info=True)
            result["failed"] += 1
            continue

        result["converted"] += 1
        try:
            source.unlink()
            result["bytes_saved"] += savings
            thumbnail_path(source).unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not remove original screenshot or thumbnail %s", source, exc_info=True)
            result["failed"] += 1
        get_thumbnail(target, image)
    return result


def _grab_full_screen(screen) -> QImage:
    """Whole screen as a QImage; on Wayland through grim (Qt gets nothing there)."""
    from .system_capture import is_wayland, wayland_tools, MISSING_TOOLS
    if is_wayland():
        import subprocess
        tools = wayland_tools()
        if tools is None:
            raise RuntimeError(MISSING_TOOLS)
        output = subprocess.run([tools[1], "-t", "png", "-"], capture_output=True, timeout=10)
        image = QImage.fromData(output.stdout, "PNG")
    else:
        image = screen.grabWindow(0).toImage()
    if image.isNull():
        raise RuntimeError("Could not read the screen.")
    image.setDevicePixelRatio(1)
    return image


class ScreenshotCapture:
    """
    Capturador de pantallas con soporte correcto para HiDPI.
    Utiliza la metodología de test_screenshots.py.
    """
    def __init__(self, session_path: str = '/tmp/sessions/session_001', db=None):
        self.session_path = Path(session_path)
        self.screenshots_path = self.session_path / 'screenshots'
        self.screenshots_path.mkdir(parents=True, exist_ok=True)
        self.db = db
        self.start_time = datetime.now()
        self.session_name = None  # Nombre de la sesión para el nombre del archivo

    def get_start_time(self) -> datetime:
        return self.start_time

    def capture_fullscreen(self, session_name: str = 'session', session_id: int = 1) -> str:
        """
        Captura la pantalla completa con soporte HiDPI.
        """
        try:
            # Obtener la pantalla actual
            screen = QGuiApplication.screenAt(QCursor.pos())

            if screen is None:
                screen = QGuiApplication.primaryScreen()

            if screen is None:
                raise RuntimeError("No se pudo acceder a la pantalla.")

            image = _grab_full_screen(screen)
            output_path = self._save_image(image, session_name)

            logger.info(f'Full screen screenshot saved to {output_path}')
            self._store_metadata(output_path, session_id)
            return str(output_path)

        except Exception as e:
            logger.error(f'Full screen capture failed: {str(e)}')
            raise

    def capture_region(self, left: int, top: int, width: int, height: int,
                       label: str = 'region', session_id: int = 1) -> str:
        """
        Captura una región específica de la pantalla con soporte HiDPI.
        Las coordenadas deben ser las coordenadas reales de la imagen (sin escalado).
        """
        try:
            # Obtener la pantalla actual
            screen = QGuiApplication.screenAt(QCursor.pos())

            if screen is None:
                screen = QGuiApplication.primaryScreen()

            if screen is None:
                raise RuntimeError("No se pudo acceder a la pantalla.")

            image = _grab_full_screen(screen)

            # Recortar la región especificada
            crop_rect = QRect(left, top, width, height)
            cropped = image.copy(crop_rect)

            # Guardar imagen
            output_path = self._save_image(cropped, label)

            logger.info(f'Region screenshot saved to {output_path}')
            self._store_metadata(output_path, session_id)
            return str(output_path)

        except Exception as e:
            logger.error(f'Region capture failed: {str(e)}')
            raise

    def capture_interactive_region(self, session_name: str = 'session', session_id: int = 1) -> Optional[str]:
        """
        Inicia una captura interactiva de región con selección visual.
        Ejecuta el dialog de forma modal y retorna la ruta de la imagen capturada.
        """
        result = {}

        from .system_capture import grab_region_blocking, is_wayland
        if is_wayland():
            # Qt cannot read the screen on Wayland: grim + slurp do the work.
            image = grab_region_blocking()
            if image is None:
                return None
            output_path = self._save_image(image, session_name)
            logger.info(f'Interactive region screenshot saved to {output_path}')
            self._store_metadata(output_path, session_id)
            result['path'] = str(output_path)
            result['filename'] = output_path.name

        def on_region_selected(image_rect: QRect, full_image: 'QImage', output_dir: Path):
            """Callback que se ejecuta cuando el usuario selecciona una región."""
            try:
                # Recortar la región seleccionada de la imagen original
                cropped = full_image.copy(image_rect)

                output_path = self._save_image(cropped, session_name)

                logger.info(f'Interactive region screenshot saved to {output_path}')
                self._store_metadata(output_path, session_id)

                # Guardar el resultado (el filename se usará para la descripción después)
                result['path'] = str(output_path)
                result['filename'] = output_path.name

            except Exception as e:
                logger.error(f'Failed to save interactive region capture: {str(e)}')
                result['error'] = str(e)

        if not result:
            # Crear y mostrar el widget de selección de forma modal
            dialog = SnippingOverlay(
                on_region_selected=on_region_selected,
                output_dir=self.screenshots_path
            )
            if dialog.full_image.isNull():
                raise RuntimeError("Could not read the screen.")
            dialog.exec()

        # Después de que el diálogo de selección se cierre, pedir la descripción
        if 'filename' in result:
            try:
                from PySide6.QtWidgets import QApplication
                QApplication.processEvents()  # Procesar eventos pendientes

                description = self._prompt_for_description(result['filename'])
                if description:
                    desc_filename = Path(result['filename']).stem
                    desc_path = self.screenshots_path / f'description_{desc_filename}.txt'
                    desc_path.write_text(description, encoding='utf-8')
                    logger.info(f'Screenshot description saved to {desc_path}')

                    # Actualizar la descripción en la base de datos
                    self.update_screenshot_description(result['path'], description)
            except Exception as e:
                logger.error(f'Failed to save screenshot description: {str(e)}')

        # Retornar el resultado
        if 'path' in result:
            return result['path']
        elif 'error' in result:
            raise RuntimeError(result['error'])
        return None

    def _prompt_for_description(self, filename: str) -> Optional[str]:
        """
        Muestra un diálogo para que el usuario ingrese una descripción del screenshot.
        """
        from PySide6.QtWidgets import QApplication

        # Necesitamos una ventana padre para el diálogo
        parent = None
        widget = QApplication.topLevelWidgets()
        if widget:
            for w in widget:
                if w.isWindow() and w.isVisible():
                    parent = w
                    break

        text, ok = QInputDialog.getText(
            parent,
            'Screenshot Description',
            'Enter a description for this screenshot:',
            QLineEdit.Normal,
            ''
        )

        if ok and text:
            return text.strip()
        return None

    def import_image(self, image, session_name: str = 'session', session_id: int = 1) -> str:
        """Guarda una imagen externa (p. ej. un recorte de Win+Shift+S tomado
        del portapapeles, BU110) como screenshot de la sesión."""
        output_path = self._save_image(image, session_name, suffix="_clip")
        logger.info(f'Clipboard screenshot saved to {output_path}')
        self._store_metadata(output_path, session_id)
        return str(output_path)

    def _save_image(self, image: QImage, label: str, suffix: str = "") -> Path:
        try:
            prefs = json.loads(paths.preferences_path().read_text(encoding="utf-8"))
            format_name = screenshot_format(prefs.get("screenshot_format", DEFAULT_FORMAT))
            quality = max(1, min(100, int(prefs.get("screenshot_quality", DEFAULT_QUALITY))))
        except (OSError, ValueError, AttributeError, TypeError, OverflowError):
            format_name = screenshot_format(DEFAULT_FORMAT)
            quality = DEFAULT_QUALITY

        safe_label = label.translate(str.maketrans(' /\\:-.,', '_______'))
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        stem = f"{safe_label}_{timestamp}{suffix}"
        path = self.screenshots_path / (stem + EXTENSIONS[format_name])
        counter = 1
        while any((self.screenshots_path / (path.stem + ext)).exists() for ext in EXTENSIONS.values()):
            path = self.screenshots_path / (f"{stem}_{counter}" + EXTENSIONS[format_name])
            counter += 1
        _write_image(image, path, format_name, quality)
        get_thumbnail(path, image)
        return path

    def _store_metadata(self, filepath: Path, session_id: int, description: str = None):
        if self.db is None:
            logger.warning(f'Database not available, skipping metadata store for {filepath}')
            return
        try:
            cursor = self.db.connection.cursor()
            cursor.execute(
                'INSERT INTO screenshots (session_id, timestamp, filepath, description) VALUES (?, ?, ?, ?)',
                (session_id, int(datetime.now().timestamp()), str(filepath), description)
            )
            self.db.connection.commit()
            logger.debug(f'Screenshot metadata stored for {filepath}')
        except Exception as e:
            logger.error(f'Failed to store screenshot metadata: {str(e)}')

    def update_screenshot_description(self, filepath: str, description: str):
        """Actualiza la descripción de un screenshot existente."""
        if self.db is None:
            logger.warning(f'Database not available, skipping description update for {filepath}')
            return
        try:
            cursor = self.db.connection.cursor()
            cursor.execute(
                'UPDATE screenshots SET description = ? WHERE filepath = ?',
                (description, filepath)
            )
            self.db.connection.commit()
            logger.debug(f'Screenshot description updated for {filepath}')
        except Exception as e:
            logger.error(f'Failed to update screenshot description: {str(e)}')
