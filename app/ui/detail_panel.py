"""Panel de detalles: previsualización, metadatos y controles del fondo."""

from __future__ import annotations

import os
import subprocess

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QMovie, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.config import manager as config_manager
from app.library.models import TYPE_GIF, TYPE_IMAGE, TYPE_SCENE, TYPE_VIDEO, Wallpaper


def _ffprobe_ok(path: str) -> bool:
    """True si ffprobe puede leer el vídeo (descarta archivos corruptos/incompletos)."""
    if not path or not os.path.isfile(path):
        return False
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=codec_name", "-of", "csv=p=0", path],
            capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and result.stdout.strip()


class DetailPanel(QFrame):
    """Panel lateral con la información y controles del fondo seleccionado."""

    apply_requested = Signal(object, object, str)   # (item, screen, fit)
    favorite_toggled = Signal(object)
    slideshow_start_requested = Signal(int, int)    # (duración, fundido ms)
    slideshow_config_requested = Signal()           # abrir config. por fondo

    def __init__(self, desktop: str = "kde", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("detailPanel")
        self.setFixedWidth(320)
        self.item: Wallpaper | None = None
        self._movie: QMovie | None = None
        self._player: QMediaPlayer | None = None
        self._slideshow_items: list[Wallpaper] = []
        self._desktop = desktop
        self._build_ui()
        self._show_empty()

    # ---------------------------------------------------------- UI
    def _build_ui(self) -> None:
        # el panel es desplazable: al desplegar el multifondo el contenido
        # supera la altura de la ventana y así todo sigue siendo accesible
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea(self)
        self.scroll.setObjectName("detailScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }")
        content = QWidget()
        content.setObjectName("detailContent")
        content.setStyleSheet("background-color: transparent;")
        self.scroll.setWidget(content)
        outer.addWidget(self.scroll)

        layout = QVBoxLayout(content)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # previsualización (etiqueta y vídeo superpuestos en un contenedor)
        self.preview_container = QFrame()
        self.preview_container.setObjectName("previewBox")
        self.preview_container.setFixedHeight(170)
        preview_layout = QVBoxLayout(self.preview_container)
        preview_layout.setContentsMargins(0, 0, 0, 0)
        self.preview_label = QLabel()
        self.preview_label.setAlignment(Qt.AlignCenter)
        # el pixmap escalado no debe imponer su ancho como mínimo (bucle:
        # el panel mide 320 px pero el pixmap se escala al propio panel)
        self.preview_label.setMinimumSize(0, 0)
        self.preview_label.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.video_widget = QVideoWidget()
        self.video_widget.setVisible(False)
        # el vídeo no debe imponer un ancho mínimo al panel (QVideoWidget
        # sugiere 640 px y rompería el diseño del panel de 320 px)
        self.video_widget.setMinimumSize(0, 0)
        self.video_widget.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Ignored)
        preview_layout.addWidget(self.preview_label)
        preview_layout.addWidget(self.video_widget)
        layout.addWidget(self.preview_container)

        # título
        self.title_label = QLabel("Selecciona un fondo")
        self.title_label.setObjectName("detailTitle")
        self.title_label.setWordWrap(True)
        layout.addWidget(self.title_label)

        # descripción
        self.desc = QTextEdit()
        self.desc.setReadOnly(True)
        self.desc.setFixedHeight(90)
        self.desc.setObjectName("detailDesc")
        layout.addWidget(self.desc)

        # metadatos
        self.meta_label = QLabel("")
        self.meta_label.setObjectName("meta")
        self.meta_label.setWordWrap(True)
        layout.addWidget(self.meta_label)

        layout.addStretch(1)

        # pantalla destino
        self.screen_combo = QComboBox()
        self.screen_combo.addItem("Todas las pantallas", None)
        layout.addWidget(QLabel("Pantalla:"))
        layout.addWidget(self.screen_combo)

        # modo de ajuste
        self.fit_combo = QComboBox()
        self.fit_combo.addItem("Rellenar (crop)", "crop")
        self.fit_combo.addItem("Ajustar (fit)", "fit")
        self.fit_combo.addItem("Estirar (stretch)", "stretch")
        layout.addWidget(QLabel("Ajuste:"))
        layout.addWidget(self.fit_combo)

        # ---------------------------------------------- multifondo (imágenes)
        self.slideshow_toggle = QPushButton("Activar multifondo")
        self.slideshow_toggle.setCheckable(True)
        self.slideshow_toggle.setProperty("chip", True)
        self.slideshow_toggle.setToolTip(
            "Pase de diapositivas: rota varias imágenes con fundido suave (KDE)")
        self.slideshow_toggle.toggled.connect(self._on_slideshow_toggled)
        layout.addWidget(self.slideshow_toggle)

        self.slideshow_active_label = QLabel("")
        self.slideshow_active_label.setObjectName("activeSlideshow")
        self.slideshow_active_label.setWordWrap(True)
        self.slideshow_active_label.setVisible(False)
        layout.addWidget(self.slideshow_active_label)

        self.slideshow_box = QWidget()
        box = QVBoxLayout(self.slideshow_box)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)

        self.slideshow_info = QLabel("")
        self.slideshow_info.setObjectName("meta")
        self.slideshow_info.setWordWrap(True)
        box.addWidget(self.slideshow_info)

        duration_row = QHBoxLayout()
        duration_row.addWidget(QLabel("Duración de cada fondo:"))
        self.slideshow_duration = QSpinBox()
        self.slideshow_duration.setRange(1, 86_400)
        self.slideshow_duration.setSuffix(" s")
        self.slideshow_duration.setToolTip(
            "Tiempo que se muestra cada imagen antes de pasar a la siguiente")
        duration_row.addWidget(self.slideshow_duration)
        box.addLayout(duration_row)

        fade_row = QHBoxLayout()
        fade_row.addWidget(QLabel("Fundido:"))
        self.slideshow_fade = QSpinBox()
        self.slideshow_fade.setRange(0, 10_000)
        self.slideshow_fade.setSingleStep(100)
        self.slideshow_fade.setSuffix(" ms")
        self.slideshow_fade.setToolTip(
            "Duración del fundido entre fondos (0 = cambio directo)")
        fade_row.addWidget(self.slideshow_fade)
        box.addLayout(fade_row)

        start_row = QHBoxLayout()
        self.slideshow_start_btn = QPushButton("Iniciar pase")
        self.slideshow_start_btn.setObjectName("primary")
        self.slideshow_start_btn.clicked.connect(self._on_slideshow_start)
        self.slideshow_config_btn = QPushButton("Por fondo…")
        self.slideshow_config_btn.setToolTip(
            "Elegir una duración distinta para cada imagen")
        self.slideshow_config_btn.clicked.connect(
            self.slideshow_config_requested.emit)
        start_row.addWidget(self.slideshow_start_btn, 1)
        start_row.addWidget(self.slideshow_config_btn)
        box.addLayout(start_row)

        if self._desktop != "kde":
            note = QLabel("En GNOME el cambio es directo (sin fundido).")
            note.setObjectName("meta")
            note.setWordWrap(True)
            box.addWidget(note)

        self.slideshow_box.setVisible(False)
        layout.addWidget(self.slideshow_box)

        # valores recordados de la última vez
        saved = config_manager.load().get("slideshow") or {}
        try:
            self.slideshow_duration.setValue(
                max(1, int(saved.get("default_duration", 30) or 30)))
            self.slideshow_fade.setValue(
                max(0, int(saved.get("fade_ms", 800) or 0)))
        except (TypeError, ValueError):
            self.slideshow_duration.setValue(30)
            self.slideshow_fade.setValue(800)

        # botones
        buttons = QHBoxLayout()
        self.fav_btn = QPushButton("☆ Favorito")
        self.fav_btn.setCheckable(True)
        self.fav_btn.clicked.connect(self._on_fav_clicked)
        self.apply_btn = QPushButton("Establecer como fondo")
        self.apply_btn.setObjectName("primary")
        self.apply_btn.clicked.connect(self._on_apply_clicked)
        buttons.addWidget(self.fav_btn)
        buttons.addWidget(self.apply_btn, 1)
        layout.addLayout(buttons)

        self.hint_label = QLabel("")
        self.hint_label.setObjectName("meta")
        self.hint_label.setWordWrap(True)
        layout.addWidget(self.hint_label)

    # ---------------------------------------------------------- estado
    def set_screens(self, outputs: list[dict]) -> None:
        """Actualiza el selector de pantallas."""
        current = self.screen_combo.currentData()
        self.screen_combo.clear()
        self.screen_combo.addItem("Todas las pantallas", None)
        for out in outputs:
            label = out["name"] + (f" · {out['size']}" if out.get("size") else "")
            self.screen_combo.addItem(label, out["index"])
        # restaurar selección si era válida
        for i in range(self.screen_combo.count()):
            if self.screen_combo.itemData(i) == current:
                self.screen_combo.setCurrentIndex(i)
                break

    def set_favorite(self, is_fav: bool) -> None:
        self.fav_btn.setChecked(is_fav)
        self.fav_btn.setText("★ Favorito" if is_fav else "☆ Favorito")

    def set_item(self, item: Wallpaper | None, is_favorite: bool = False) -> None:
        self._stop_preview()
        self.item = item
        if item is None:
            self._show_empty()
            return

        self.title_label.setText(item.title)
        self.set_favorite(is_favorite)
        meta_parts = [
            f"Tipo: {item.type_label}",
            f"Formato: {item.format.upper()}" if item.format else "",
            f"Resolución: {item.resolution}" if item.resolution else "",
            f"Origen: {item.source_label}",
            f"Ruta: {item.path}" if item.path else "",
        ]
        self.meta_label.setText(" · ".join(p for p in meta_parts if p))
        self.desc.setPlainText(item.description or "(sin descripción)")

        if not item.compatible:
            self.hint_label.setText(
                "⚠ Este fondo usa el formato propietario de Wallpaper Engine "
                "(escena) y no puede reproducirse. Puedes usar su vista previa.")
            self.apply_btn.setEnabled(bool(item.preview))
            self.apply_btn.setText("Usar vista previa" if item.preview
                                   else "No disponible")
        else:
            self.hint_label.setText("")
            self.apply_btn.setEnabled(True)
            self.apply_btn.setText("Establecer como fondo")

        self._start_preview(item)
        self._update_slideshow_visibility(item)

    def _show_empty(self) -> None:
        self.preview_label.setText("")
        self.preview_label.setPixmap(QPixmap())
        self.title_label.setText("Selecciona un fondo")
        self.desc.setPlainText("Haz clic en un fondo de la biblioteca para ver "
                               "su previsualización y detalles.")
        self.meta_label.setText("")
        self.hint_label.setText("")
        self.apply_btn.setEnabled(False)
        self.fav_btn.setChecked(False)
        self._update_slideshow_visibility(None)
        self.scroll.verticalScrollBar().setValue(0)

    # ---------------------------------------------------------- multifondo
    @staticmethod
    def _is_static_image(item: Wallpaper | None) -> bool:
        return bool(item and item.kind == TYPE_IMAGE and item.compatible)

    def _update_slideshow_visibility(self, item: Wallpaper | None) -> None:
        visible = self._is_static_image(item)
        self.slideshow_toggle.setVisible(visible)
        if not visible:
            self.slideshow_box.setVisible(False)
        else:
            self.slideshow_box.setVisible(self.slideshow_toggle.isChecked())

    def _on_slideshow_toggled(self, checked: bool) -> None:
        self.slideshow_toggle.setText(
            "Multifondo activado" if checked else "Activar multifondo")
        self.slideshow_box.setVisible(
            checked and self._is_static_image(self.item))
        if checked:
            # llevar las opciones de duración a la vista sin que el usuario
            # tenga que desplazarse por el panel
            QTimer.singleShot(
                0, lambda: self.scroll.ensureWidgetVisible(
                    self.slideshow_box, 0, 12))

    def set_slideshow_selection(self, items: list[Wallpaper]) -> None:
        """Actualiza la lista de fondos marcados para el pase."""
        self._slideshow_items = list(items)
        if items:
            count = len(items)
            names = ", ".join(i.title for i in items[:3])
            if count > 3:
                names += f" y {count - 3} más"
            self.slideshow_info.setText(
                f"{count} fondo{'s' if count != 1 else ''} en el pase: {names}\n"
                "Ctrl+clic en la biblioteca para añadir o quitar.")
        else:
            self.slideshow_info.setText(
                "Se usará el fondo seleccionado. Marca más imágenes con "
                "Ctrl+clic en la biblioteca.")

    def set_slideshow_defaults(self, duration: int, fade_ms: int) -> None:
        """Refleja en el panel los valores usados por el último pase."""
        self.slideshow_duration.setValue(max(1, int(duration)))
        self.slideshow_fade.setValue(max(0, int(fade_ms)))

    def set_slideshow_active(self, active: bool, count: int = 0) -> None:
        # refleja en el interruptor si el pase está en marcha (aunque se
        # haya iniciado desde el botón de la barra superior o el diálogo)
        if self.slideshow_toggle.isChecked() != active:
            self.slideshow_toggle.setChecked(active)
        if active:
            self.slideshow_active_label.setText(
                f"● Pase de diapositivas activo: {count} "
                f"fondo{'s' if count != 1 else ''}")
            self.slideshow_active_label.setVisible(True)
        else:
            self.slideshow_active_label.setVisible(False)

    def _on_slideshow_start(self) -> None:
        self.slideshow_start_requested.emit(
            self.slideshow_duration.value(), self.slideshow_fade.value())

    # ---------------------------------------------------------- previsualización
    def _start_preview(self, item: Wallpaper) -> None:
        path = item.path or item.preview or ""
        if not path or not os.path.isfile(path):
            return
        if item.kind in (TYPE_VIDEO,) and item.compatible:
            self._start_video(path)
        elif item.kind == TYPE_GIF or (item.kind == TYPE_SCENE and
                                       path.lower().endswith(".gif")):
            self._start_movie(path)
        else:
            pixmap = QPixmap(path)
            if not pixmap.isNull():
                self.preview_label.setPixmap(pixmap.scaled(
                    self.preview_label.width(), self.preview_label.height(),
                    Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _start_video(self, path: str) -> None:
        # comprobar que el archivo es un vídeo íntegro antes de dárselo a
        # QtMultimedia (un archivo a medio descargar puede tumbar el proceso)
        if not _ffprobe_ok(path):
            self._video_fallback()
            return
        self._player = QMediaPlayer(self)
        self._player.setVideoOutput(self.video_widget)
        self._player.setAudioOutput(QAudioOutput(self))
        self._player.audioOutput().setMuted(True)
        self._player.setSource(QUrl.fromLocalFile(path))
        self._player.setLoops(QMediaPlayer.Infinite)
        self._player.errorOccurred.connect(
            lambda *_: self._video_fallback())
        self.video_widget.setVisible(True)
        self.preview_label.clear()
        self.preview_label.setPixmap(QPixmap())
        self._player.play()

    def _video_fallback(self) -> None:
        """Si el vídeo no puede reproducirse, muestra la miniatura."""
        if not self.item:
            return
        for path in (self.item.thumbnail, self.item.preview, self.item.path):
            if path and os.path.isfile(path):
                pixmap = QPixmap(path)
                if not pixmap.isNull():
                    self.video_widget.setVisible(False)
                    self.preview_label.setPixmap(pixmap.scaled(
                        self.preview_label.width(), self.preview_label.height(),
                        Qt.KeepAspectRatio, Qt.SmoothTransformation))
                    return

    def _start_movie(self, path: str) -> None:
        self._movie = QMovie(path)
        self.preview_label.setMovie(self._movie)
        self._movie.start()

    def _stop_preview(self) -> None:
        if self._player:
            self._player.stop()
            self._player.deleteLater()
            self._player = None
        if self._movie:
            self._movie.stop()
            self._movie = None
        self.video_widget.setVisible(False)
        self.preview_label.setMovie(None)
        self.preview_label.setPixmap(QPixmap())

    # ---------------------------------------------------------- eventos
    def _on_apply_clicked(self) -> None:
        if not self.item:
            return
        screen = self.screen_combo.currentData()
        fit = self.fit_combo.currentData()
        self.apply_requested.emit(self.item, screen, fit)

    def _on_fav_clicked(self) -> None:
        if not self.item:
            return
        self.favorite_toggled.emit(self.item)
