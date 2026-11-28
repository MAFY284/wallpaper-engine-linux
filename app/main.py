"""Wallpaper Engine Linux — interfaz gráfica.

Fase 3: biblioteca visual (Wallpaper Engine de Steam + Wallhaven + carpetas),
con búsqueda, miniaturas, tipos y aplicación/restauración de fondos.
"""

from __future__ import annotations

import logging
import os
import sys

# asegurar que el directorio raíz del proyecto está en el path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressDialog,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.config import manager as config_manager
from app.desktop import environment, gnome, kde
from app.desktop.slideshow import SlideshowController
from app.importers import steam
from app.library.models import TYPE_IMAGE, TYPE_SCENE, Wallpaper
from app.library.userdata import UserData
from app.monitors import outputs
from app.ui.detail_panel import DetailPanel
from app.ui.folder_finder import WEFolderFinder
from app.ui.library_view import LibraryView
from app.ui.settings_dialog import SettingsDialog
from app.ui.slideshow_dialog import SlideshowDialog

log = logging.getLogger("wel")

APP_NAME = "Wallpaper Engine Linux"
VERSION = "1.2.1"


class LogHandler(QObject, logging.Handler):
    """Envía los mensajes de log al widget de texto de forma segura.

    Emite una señal de Qt: los mensajes generados desde cualquier hilo
    (por ejemplo, el escáner) se entregan en el hilo de la interfaz.
    """

    message = Signal(str)

    def __init__(self) -> None:
        QObject.__init__(self)
        logging.Handler.__init__(self)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
        except Exception:  # noqa: BLE001
            msg = str(record.getMessage())
        self.message.emit(msg)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.env = environment.detect()
        self.userdata = UserData()
        self.original_state: dict = {}
        self.current: Wallpaper | None = None
        self._build_ui()
        self.slideshow = SlideshowController(self.env, self)
        self.slideshow.tick.connect(self._on_slideshow_tick)
        self.slideshow.failed.connect(
            lambda message: self.statusBar().showMessage(message, 7000))
        self._capture_original_state()
        self._update_status()

    # ---------------------------------------------------------- UI
    def _build_ui(self) -> None:
        self.setWindowTitle(f"{APP_NAME}")
        self.resize(1240, 760)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # cabecera
        header = QHBoxLayout()
        title = QLabel(APP_NAME)
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch(1)
        self.restore_btn = QPushButton("Restaurar fondo original")
        self.restore_btn.clicked.connect(self._restore)
        self.add_file_btn = QPushButton("Abrir archivo…")
        self.add_file_btn.clicked.connect(self._open_file)
        self.add_folder_btn = QPushButton("Añadir carpeta…")
        self.add_folder_btn.clicked.connect(self._add_folder)
        self.slideshow_btn = QPushButton("Pase de diapositivas…")
        self.slideshow_btn.clicked.connect(self._open_slideshow)
        self.refresh_btn = QPushButton("Actualizar biblioteca")
        self.refresh_btn.clicked.connect(self.library_refresh)
        self.settings_btn = QPushButton("Configuración")
        self.settings_btn.clicked.connect(self._open_settings)
        header.addWidget(self.restore_btn)
        header.addWidget(self.add_file_btn)
        header.addWidget(self.add_folder_btn)
        header.addWidget(self.slideshow_btn)
        header.addWidget(self.refresh_btn)
        header.addWidget(self.settings_btn)
        layout.addLayout(header)

        # contenido: biblioteca + panel de detalles
        content = QHBoxLayout()
        content.setSpacing(10)
        self.library = LibraryView(self.userdata)
        self.library.apply_requested.connect(self._on_apply_requested)
        self.library.preview_requested.connect(self._on_preview_requested)
        self.library.selected.connect(self._on_selected)
        self.library.favorite_toggled.connect(self._on_favorite_toggled)
        self.library.marked_changed.connect(self._on_marked_changed)
        self.library.notice.connect(
            lambda message: self.statusBar().showMessage(message, 6000))
        self.library.scan_output.connect(
            lambda text: self.log_view.appendPlainText(text))
        content.addWidget(self.library, 1)

        self.details = DetailPanel(self.env["desktop"])
        self.details.set_screens(outputs.list_outputs())
        self.details.apply_requested.connect(self._on_detail_apply)
        self.details.favorite_toggled.connect(self._on_favorite_toggled)
        self.details.slideshow_start_requested.connect(
            self._start_slideshow_from_panel)
        self.details.slideshow_config_requested.connect(self._open_slideshow)
        content.addWidget(self.details)
        layout.addLayout(content, 1)

        # registro
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(300)
        self.log_view.setFixedHeight(110)
        layout.addWidget(self.log_view)

    # ---------------------------------------------------------- estado
    def _capture_original_state(self) -> None:
        if self.env["desktop"] == "kde":
            self.original_state = kde.snapshot()
        elif self.env["desktop"] == "gnome":
            self.original_state = gnome.snapshot()
        else:
            log.warning("escritorio no reconocido; la restauración puede no funcionar")

    def _update_status(self) -> None:
        anim, via = environment.supports_animated(self.env)
        if self.slideshow.active:
            current = (f" · pase de diapositivas: {self.slideshow.count} fondos")
        elif self.current:
            current = f" · fondo activo: {self.current.title}"
        else:
            current = ""
        self.details.set_slideshow_active(
            self.slideshow.active, self.slideshow.count)
        self.statusBar().showMessage(
            f"{self.env['desktop_name']} ({self.env['session_type']}) · "
            f"animados: {'sí' if anim else 'no'}{current}", 0)

    # ---------------------------------------------------------- acciones
    def _on_selected(self, item: Wallpaper) -> None:
        self.details.set_item(item, self.userdata.is_favorite(item.id))
        self.details.set_slideshow_selection(self.library.marked_items())

    def _on_favorite_toggled(self, item: Wallpaper) -> None:
        is_fav = self.userdata.toggle_favorite(item.id)
        self.details.set_favorite(is_fav)
        self.library.update_favorites()
        self.statusBar().showMessage(
            f"{item.title}: añadido a favoritos" if is_fav
            else f"{item.title}: quitado de favoritos", 3000)

    def _on_detail_apply(self, item: Wallpaper, screen, fit: str) -> None:
        self._on_apply_requested(item, screen=screen, fit=fit)

    def _on_apply_requested(self, item: Wallpaper, screen=None, fit: str = None) -> None:
        if not item.compatible:
            self._on_preview_requested(item)
            return
        fit = fit or "crop"
        if self.slideshow.active:
            self.slideshow.clear()
            self._update_status()
        try:
            if self.env["desktop"] == "kde":
                kde.save_pending_state(self.original_state)
                ok = kde.apply(item.path, fit, screen=screen)
            elif self.env["desktop"] == "gnome":
                if item.animated:
                    self._notify_no_animated_gnome()
                    return
                ok = gnome.apply(item.path)
            else:
                self._notify_unsupported_desktop()
                return
        except FileNotFoundError:
            self.statusBar().showMessage("El archivo no existe", 4000)
            return
        if ok:
            self.current = item
            self.userdata.mark_used(item.id)
            self.library.update_favorites()
            self._update_status()
            self.statusBar().showMessage(
                f"Fondo aplicado: {item.title} — cierra la aplicación para restaurar "
                "el original", 6000)
        else:
            self.statusBar().showMessage("Error al aplicar (ver registro)", 5000)

    def _on_preview_requested(self, item: Wallpaper) -> None:
        if item.kind == TYPE_SCENE and item.preview:
            box = QMessageBox(self)
            box.setWindowTitle("Formato no compatible")
            box.setText(
                f"«{item.title}» es una escena de Wallpaper Engine (formato "
                "propietario) y no puede reproducirse.\n\n"
                "Puedes usar su vista previa animada/imagen como fondo degradado.")
            box.setIcon(QMessageBox.Warning)
            preview_btn = box.addButton("Usar vista previa", QMessageBox.AcceptRole)
            box.addButton("Cancelar", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is preview_btn:
                item2 = Wallpaper.from_dict(item.to_dict())
                item2.path = item.preview
                self._on_apply_requested(item2)
        else:
            self.statusBar().showMessage(
                f"«{item.title}» no es compatible con este entorno", 6000)

    def _restore(self) -> None:
        self.slideshow.clear()
        if self.env["desktop"] == "kde":
            kde.restore(self.original_state)
        elif self.env["desktop"] == "gnome":
            gnome.restore(self.original_state)
        self.current = None
        self._update_status()
        self.statusBar().showMessage("Fondo original restaurado", 5000)

    def _open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Abrir fondo",
            os.path.expanduser("~"),
            "Fondos compatibles (*.mp4 *.webm *.mkv *.mov *.gif *.jpg *.jpeg *.png *.webp *.avif);;Todos los archivos (*)")
        if path:
            ext = os.path.splitext(path)[1].lower()
            kind = "gif" if ext == ".gif" else ("video" if ext in kde.VIDEO_EXTS else "image")
            item = Wallpaper(id=f"adhoc:{os.path.basename(path)}", title=os.path.basename(path),
                             path=path, source="custom", kind=kind, compatible=True)
            self.details.set_item(item)
            self._on_apply_requested(item)

    def _add_folder(self) -> None:
        """Añade una carpeta de fondos a la biblioteca."""
        path = QFileDialog.getExistingDirectory(
            self, "Añadir carpeta de fondos", os.path.expanduser("~"))
        if not path:
            return
        config_manager.add_custom_folder(path)
        self.statusBar().showMessage(
            f"Carpeta añadida: {path} — actualizando biblioteca…", 4000)
        self.library.refresh()

    # ---------------------------------------------------------- pase de diapositivas
    def _on_marked_changed(self, items: list) -> None:
        self.details.set_slideshow_selection(items)
        count = len(items)
        if count:
            self.statusBar().showMessage(
                f"{count} fondo{'s' if count != 1 else ''} marcado"
                f"{'s' if count != 1 else ''} para el pase de diapositivas "
                "(Ctrl+clic para quitar)", 6000)
        else:
            self.statusBar().showMessage("Selección del pase vacía", 3000)

    def _open_slideshow(self) -> None:
        """Abre el diálogo del pase de diapositivas."""
        images = [w for w in self.library.items
                  if w.kind == TYPE_IMAGE and w.compatible]
        if not images:
            QMessageBox.information(
                self, "Pase de diapositivas",
                "No hay imágenes estáticas en la biblioteca.\n\n"
                "Añade una carpeta con imágenes o usa «Abrir archivo…».")
            return

        marked = self.library.marked_items()
        if marked:
            preselected = marked
        elif self.current and self.current.kind == TYPE_IMAGE:
            preselected = [self.current]
        elif self.details.item and self.details.item.kind == TYPE_IMAGE:
            preselected = [self.details.item]
        else:
            # recuperar el último pase guardado, si sus archivos siguen ahí
            saved = (config_manager.load().get("slideshow") or {}).get("items") or []
            by_path = {w.path: w for w in images}
            preselected = [by_path[e["path"]] for e in saved
                           if e.get("path") in by_path]

        dialog = SlideshowDialog(
            images, preselected, config_manager.load(),
            desktop=self.env["desktop"], parent=self)
        if dialog.exec():
            self._start_slideshow(dialog.values())

    def _start_slideshow(self, config: dict) -> None:
        entries = config.get("items") or []
        if not entries:
            return
        if self.env["desktop"] == "kde":
            kde.save_pending_state(self.original_state)

        fit = self.details.fit_combo.currentData() or "crop"
        screen = self.details.screen_combo.currentData()
        ok = self.slideshow.start(
            entries, fade_ms=config.get("fade_ms", 800),
            fit=fit, screen=screen)
        if not ok:
            self.statusBar().showMessage(
                "No se pudo iniciar el pase de diapositivas (ver registro)", 7000)
            return

        config_manager.set_value("slideshow", config)
        self.details.set_slideshow_defaults(
            config.get("default_duration", 30), config.get("fade_ms", 800))
        self.current = None
        self._update_status()
        message = f"Pase de diapositivas: {len(entries)} fondos"
        if self.env["desktop"] != "kde" and config.get("fade_ms", 0) > 0:
            message += " (en GNOME el cambio es directo)"
        self.statusBar().showMessage(
            message + " — cierra la aplicación para restaurar el original", 8000)

    def _start_slideshow_from_panel(self, duration: int, fade_ms: int) -> None:
        """Inicia el multifondo con la duración/fundido del panel derecho."""
        marked = self.library.marked_items()
        if marked:
            items = marked
        elif (self.details.item and self.details.item.kind == TYPE_IMAGE
              and self.details.item.compatible):
            items = [self.details.item]
        else:
            items = []
        if not items:
            QMessageBox.information(
                self, "Multifondo",
                "Selecciona una imagen o marca varias con Ctrl+clic en la "
                "biblioteca para iniciar el pase.")
            return
        entries = [{"path": item.path, "title": item.title,
                    "duration": duration} for item in items]
        self._start_slideshow({
            "items": entries,
            "fade_ms": fade_ms,
            "default_duration": duration,
        })

    def _on_slideshow_tick(self, index: int, path: str) -> None:
        self._update_status()
        title = self.slideshow.current_title or os.path.basename(path)
        self.statusBar().showMessage(f"Pase de diapositivas: {title}", 2500)

    # ---------------------------------------------------------- buscador WE
    def _we_folder_known(self) -> bool:
        """True si ya se conoce la carpeta de Wallpaper Engine."""
        saved = config_manager.we_workshop_path()
        if saved and os.path.isdir(saved):
            return True
        return steam.find_we_workshop() is not None

    def _search_we_folder(self, auto: bool = False) -> None:
        """Autobuscador de la carpeta de Wallpaper Engine con confirmación."""
        if getattr(self, "_finder", None) and self._finder.running:
            return

        progress = QProgressDialog(
            "Buscando la carpeta de Wallpaper Engine…\n"
            "Primero se revisan las ubicaciones habituales y, si no aparece,\n"
            "se explora el disco (puede tardar un poco).",
            "Cancelar", 0, 0, self)
        progress.setWindowTitle("Buscando Wallpaper Engine")
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(500)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.show()

        finder = WEFolderFinder(self)
        self._finder = finder

        def on_progress(path: str) -> None:
            short = path
            if len(short) > 72:
                short = "…" + short[-69:]
            progress.setLabelText(f"Buscando la carpeta de Wallpaper Engine…\n{short}")

        def on_found(path: str) -> None:
            progress.close()
            answer = QMessageBox.question(
                self, "Carpeta de Wallpaper Engine encontrada",
                f"Se encontró la carpeta de Wallpaper Engine en:\n\n{path}\n\n"
                "¿Usar esta carpeta para la biblioteca?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
            if answer == QMessageBox.Yes:
                config_manager.set_value("we_workshop_path", path)
                self.statusBar().showMessage(
                    f"Carpeta de Wallpaper Engine: {path}", 8000)
                self.library.refresh()
            else:
                self.statusBar().showMessage(
                    "No se usará la carpeta encontrada", 5000)

        def on_not_found() -> None:
            progress.close()
            self.statusBar().showMessage(
                "No se encontró la carpeta de Wallpaper Engine; puedes indicarla "
                "en Configuración", 8000)

        finder.progress.connect(on_progress)
        finder.found.connect(on_found)
        finder.not_found.connect(on_not_found)
        progress.canceled.connect(finder.cancel)
        finder.start()

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self)
        dialog.find_we_requested.connect(self._search_we_folder)
        if dialog.exec():
            self.statusBar().showMessage(
                "Configuración guardada; actualizando biblioteca…", 3000)
            self.library.refresh()
            self.details.set_screens(outputs.list_outputs())

    def library_refresh(self) -> None:
        self.library.refresh()

    # ---------------------------------------------------------- avisos
    def _notify_no_animated_gnome(self) -> None:
        QMessageBox.information(
            self, "Limitación de GNOME Wayland",
            "GNOME Wayland no permite fondos animados de aplicaciones externas.\n"
            "Se soportan fondos estáticos (imágenes) mediante gsettings.\n\n"
            "Esta limitación está documentada en docs/01-informe-tecnico.md.")

    def _notify_unsupported_desktop(self) -> None:
        QMessageBox.information(
            self, "Escritorio no soportado",
            "Este escritorio aún no está soportado para aplicar fondos.")

    # ---------------------------------------------------------- cierre
    def closeEvent(self, event) -> None:  # noqa: N802
        log.info("cerrando: restaurando el fondo original…")
        self._restore()
        event.accept()


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyleSheet(STYLE)

    # recuperación de un cierre abrupto anterior
    env = environment.detect()
    if env["desktop"] == "kde":
        kde.restore_pending_if_any()

    window = MainWindow()
    handler = LogHandler()
    logging.getLogger().addHandler(handler)
    handler.message.connect(window.log_view.appendPlainText)
    window.show()
    window.library.start_scan()

    # autobuscador: si no se conoce la carpeta de Wallpaper Engine,
    # iniciar la búsqueda automáticamente (avisa y pide confirmación)
    if not window._we_folder_known():
        QTimer.singleShot(2500, lambda: window._search_we_folder(auto=True))

    return app.exec()


STYLE = """
QWidget {
    background-color: #0d1117;
    color: #e8eaed;
    font-size: 13px;
}
QMainWindow, QPlainTextEdit, QLineEdit {
    background-color: #10161d;
}
QLabel#title {
    font-size: 20px;
    font-weight: bold;
    color: #4da3ff;
}
QLabel#meta {
    color: #8b949e;
    font-size: 11px;
}
QLabel#cardTitle {
    font-weight: bold;
    color: #e8eaed;
}
QLabel#thumb {
    background-color: #161c24;
    border-radius: 8px;
    color: #55606c;
}
QFrame#card {
    background-color: #161c24;
    border: 1px solid #232d38;
    border-radius: 10px;
}
QFrame#card:hover {
    border-color: #4da3ff;
}
QFrame#card[marked="true"] {
    border: 2px solid #4da3ff;
    background-color: #16243a;
}
QLabel#markBadge {
    background-color: #1f6feb;
    color: #ffffff;
    border-radius: 11px;
    font-size: 13px;
    font-weight: bold;
}
QLabel#applyIcon {
    color: #4da3ff;
    font-size: 14px;
    font-weight: bold;
    padding: 2px 6px;
    border-radius: 4px;
}
QLabel#applyIcon:hover {
    background-color: #1f6feb;
    color: white;
}
QLineEdit {
    border: 1px solid #2a323c;
    border-radius: 6px;
    padding: 6px;
}
QLineEdit:focus {
    border-color: #4da3ff;
}
QSpinBox, QComboBox {
    background-color: #161c24;
    border: 1px solid #2a323c;
    border-radius: 6px;
    padding: 4px 6px;
}
QSpinBox:focus, QComboBox:focus {
    border-color: #4da3ff;
}
QTableWidget {
    background-color: #10161d;
    alternate-background-color: #141b23;
    gridline-color: #232d38;
    border: 1px solid #232d38;
    border-radius: 6px;
}
QHeaderView::section {
    background-color: #161c24;
    color: #9aa4ae;
    border: none;
    border-bottom: 1px solid #232d38;
    padding: 6px;
}
QTableWidget::item:selected {
    background-color: #1f6feb;
    color: #ffffff;
}
QListWidget {
    background-color: #10161d;
    border: 1px solid #232d38;
    border-radius: 6px;
}
QListWidget::item:selected {
    background-color: #1f6feb;
    color: #ffffff;
}
QPushButton {
    background-color: #232b34;
    border: 1px solid #2f3a46;
    border-radius: 6px;
    padding: 7px 14px;
}
QPushButton:hover {
    background-color: #2c3641;
}
QPushButton#primary {
    background-color: #1f6feb;
    border-color: #1f6feb;
    color: white;
    font-weight: bold;
}
QScrollArea {
    border: none;
}
QPushButton[chip="true"] {
    background-color: #1a212b;
    border: 1px solid #2a323c;
    border-radius: 14px;
    padding: 5px 12px;
    font-size: 12px;
}
QPushButton[chip="true"]:checked {
    background-color: #1f6feb;
    border-color: #1f6feb;
    color: white;
    font-weight: bold;
}
QFrame#detailPanel {
    background-color: #12171e;
    border: 1px solid #232d38;
    border-radius: 10px;
}
QFrame#previewBox {
    background-color: #0a0e13;
    border-radius: 8px;
    color: #55606c;
}
QLabel#detailTitle {
    font-size: 16px;
    font-weight: bold;
}
QTextEdit#detailDesc {
    background-color: #161c24;
    border: 1px solid #232d38;
    border-radius: 6px;
    color: #9aa4ae;
}
QLabel#star {
    font-size: 16px;
    color: #e3b341;
}
QLabel#star:hover {
    font-size: 18px;
}
QLabel#activeSlideshow {
    color: #3fb950;
    font-size: 11px;
    font-weight: bold;
}
QStatusBar {
    background-color: #0d1117;
    color: #9aa4ae;
}
"""


if __name__ == "__main__":
    sys.exit(main())
