"""Diálogo del pase de diapositivas de fondos estáticos.

Permite elegir una o varias imágenes (de la biblioteca o del disco), fijar
cuánto tiempo se muestra cada una y el suavizado del cambio.
"""

from __future__ import annotations

import os

from PySide6.QtCore import QItemSelectionModel, QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.library.models import TYPE_IMAGE, Wallpaper

IMAGE_FILTER = ("Imágenes (*.jpg *.jpeg *.png *.webp *.avif *.bmp *.tif *.tiff);;"
                "Todos los archivos (*)")


def _icon_from(path: str, thumb: str | None = None) -> QIcon:
    for candidate in (thumb, path):
        if candidate and os.path.isfile(candidate):
            pixmap = QPixmap(candidate)
            if not pixmap.isNull():
                return QIcon(pixmap.scaled(
                    96, 54, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
    return QIcon()


def _fmt_duration(seconds: int) -> str:
    minutes, rest = divmod(int(seconds), 60)
    if minutes and rest:
        return f"{minutes} min {rest} s"
    if minutes:
        return f"{minutes} min"
    return f"{rest} s"


class ImagePickerDialog(QDialog):
    """Selector múltiple de imágenes de la biblioteca."""

    def __init__(self, images: list[Wallpaper], exclude_paths: set[str],
                 parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Añadir fondos al pase")
        self.resize(600, 480)
        self._images = images
        self._exclude = exclude_paths

        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar por nombre…")
        self.search.textChanged.connect(self._populate)
        layout.addWidget(self.search)

        self.list = QListWidget()
        self.list.setIconSize(QSize(72, 40))
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.itemDoubleClicked.connect(lambda *_: self.accept())
        layout.addWidget(self.list, 1)

        hint = QLabel("Mantén Ctrl (o Mayús) para seleccionar varias imágenes.")
        hint.setObjectName("meta")
        layout.addWidget(hint)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Añadir")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._populate()

    def _populate(self) -> None:
        query = self.search.text().strip().lower()
        self.list.clear()
        for item in self._images:
            if item.path in self._exclude:
                continue
            if query and query not in item.title.lower():
                continue
            entry = QListWidgetItem(
                _icon_from(item.path, item.thumbnail or item.preview),
                f"{item.title}\n{item.resolution or '?'} · {item.source_label}")
            entry.setData(Qt.UserRole, item.id)
            entry.setToolTip(item.path)
            self.list.addItem(entry)

    def selected_items(self) -> list[Wallpaper]:
        ids = {entry.data(Qt.UserRole) for entry in self.list.selectedItems()}
        return [item for item in self._images if item.id in ids]


class SlideshowDialog(QDialog):
    """Configuración del pase: fondos, duración de cada uno y fundido."""

    def __init__(self, images: list[Wallpaper], preselected: list[Wallpaper],
                 settings: dict, desktop: str = "kde", parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Pase de diapositivas")
        self.resize(780, 600)
        self._images = [i for i in images
                        if i.kind == TYPE_IMAGE and i.compatible]
        saved = settings.get("slideshow") or {}
        self._default_duration = max(1, int(saved.get("default_duration", 30) or 30))
        self._fade_ms = max(0, int(saved.get("fade_ms", 800) or 0))
        self._saved_durations: dict[str, int] = {}
        for entry in saved.get("items") or []:
            if not isinstance(entry, dict) or not entry.get("path"):
                continue
            try:
                self._saved_durations[os.path.abspath(entry["path"])] = max(
                    1, int(entry.get("duration", 0)))
            except (TypeError, ValueError):
                pass
        self._desktop = desktop

        self._build_ui()

        for item in preselected:
            if item.kind == TYPE_IMAGE and item.compatible:
                path = os.path.abspath(item.path)
                self._add_entry(item.path, item.title,
                                duration=self._saved_durations.get(path),
                                thumb=item.thumbnail or item.preview)
        self._update_summary()

    # ---------------------------------------------------------- UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        intro = QLabel(
            "Elige una o varias imágenes y cuánto tiempo se muestra cada una. "
            "El pase se mantiene mientras la aplicación esté abierta y, al "
            "cerrarla, se restaura el fondo original.")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Fondo", "Duración"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setIconSize(QSize(64, 36))
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeToContents)
        layout.addWidget(self.table, 1)

        actions = QHBoxLayout()
        add_lib = QPushButton("Añadir de la biblioteca…")
        add_lib.clicked.connect(self._add_from_library)
        add_files = QPushButton("Añadir archivos…")
        add_files.clicked.connect(self._add_files)
        remove = QPushButton("Quitar")
        remove.clicked.connect(self._remove_selected)
        up = QPushButton("Subir")
        up.clicked.connect(lambda: self._move(-1))
        down = QPushButton("Bajar")
        down.clicked.connect(lambda: self._move(1))
        actions.addWidget(add_lib)
        actions.addWidget(add_files)
        actions.addWidget(remove)
        actions.addStretch(1)
        actions.addWidget(up)
        actions.addWidget(down)
        layout.addLayout(actions)

        options = QHBoxLayout()
        options.addWidget(QLabel("Duración por defecto:"))
        self.default_spin = QSpinBox()
        self.default_spin.setRange(1, 86_400)
        self.default_spin.setSuffix(" s")
        self.default_spin.setValue(self._default_duration)
        options.addWidget(self.default_spin)
        apply_all = QPushButton("Aplicar a todos")
        apply_all.clicked.connect(self._apply_duration_to_all)
        options.addWidget(apply_all)
        options.addSpacing(18)
        options.addWidget(QLabel("Fundido:"))
        self.fade_spin = QSpinBox()
        self.fade_spin.setRange(0, 10_000)
        self.fade_spin.setSingleStep(100)
        self.fade_spin.setSuffix(" ms")
        self.fade_spin.setValue(self._fade_ms)
        self.fade_spin.setToolTip(
            "Duración del fundido cruzado entre fondos (0 = cambio directo).")
        options.addWidget(self.fade_spin)
        options.addStretch(1)
        layout.addLayout(options)

        self.summary = QLabel("")
        self.summary.setObjectName("meta")
        layout.addWidget(self.summary)

        note = QLabel(
            "El fundido suave se aplica en KDE Plasma (plugin propio). "
            "En GNOME, gsettings no permite transiciones: el cambio es directo."
            if self._desktop != "kde" else
            "El cambio entre fondos se hace con un fundido suave detrás de los "
            "iconos del escritorio.")
        note.setObjectName("meta")
        note.setWordWrap(True)
        layout.addWidget(note)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.start_btn = buttons.button(QDialogButtonBox.Ok)
        self.start_btn.setText("Iniciar pase de diapositivas")
        self.start_btn.setObjectName("primary")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    # ---------------------------------------------------------- filas
    def _paths(self) -> set[str]:
        result: set[str] = set()
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item:
                result.add((item.data(Qt.UserRole) or {}).get("path", ""))
        return result

    def _add_entry(self, path: str, title: str, duration: int | None = None,
                   thumb: str | None = None) -> None:
        path = os.path.abspath(path)
        if path in self._paths():
            return
        row = self.table.rowCount()
        self.table.insertRow(row)

        entry = QTableWidgetItem(_icon_from(path, thumb), title)
        entry.setData(Qt.UserRole, {"path": path, "title": title})
        entry.setToolTip(path)
        self.table.setItem(row, 0, entry)

        spin = QSpinBox()
        spin.setRange(1, 86_400)
        spin.setSuffix(" s")
        spin.setValue(duration or self.default_spin.value())
        spin.valueChanged.connect(self._update_summary)
        self.table.setCellWidget(row, 1, spin)

        self._update_summary()

    def _entries(self) -> list[dict]:
        entries: list[dict] = []
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if not item:
                continue
            data = item.data(Qt.UserRole) or {}
            spin = self.table.cellWidget(row, 1)
            entries.append({
                "path": data.get("path", ""),
                "title": data.get("title", item.text()),
                "duration": spin.value() if spin else self.default_spin.value(),
            })
        return entries

    def _load_entries(self, entries: list[dict]) -> None:
        self.table.setRowCount(0)
        for entry in entries:
            self._add_entry(entry["path"], entry["title"], entry["duration"])
        self._update_summary()

    def _add_from_library(self) -> None:
        picker = ImagePickerDialog(self._images, self._paths(), self)
        if picker.exec():
            for item in picker.selected_items():
                self._add_entry(item.path, item.title,
                                thumb=item.thumbnail or item.preview)

    def _add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Añadir imágenes al pase", os.path.expanduser("~"), IMAGE_FILTER)
        for path in paths:
            self._add_entry(path, os.path.basename(path))

    def _remove_selected(self) -> None:
        rows = sorted({index.row() for index in self.table.selectedIndexes()},
                      reverse=True)
        for row in rows:
            self.table.removeRow(row)
        self._update_summary()

    def _move(self, delta: int) -> None:
        entries = self._entries()
        rows = sorted({index.row() for index in self.table.selectedIndexes()})
        if not rows or not entries:
            return
        if delta < 0:
            if rows[0] == 0:
                return
            for row in rows:
                entries[row - 1], entries[row] = entries[row], entries[row - 1]
            new_rows = [row - 1 for row in rows]
        else:
            if rows[-1] >= len(entries) - 1:
                return
            for row in reversed(rows):
                entries[row + 1], entries[row] = entries[row], entries[row + 1]
            new_rows = [row + 1 for row in rows]

        self._load_entries(entries)
        selection = self.table.selectionModel()
        selection.clearSelection()
        for row in new_rows:
            selection.select(self.table.model().index(row, 0),
                             QItemSelectionModel.Select | QItemSelectionModel.Rows)

    def _apply_duration_to_all(self) -> None:
        value = self.default_spin.value()
        for row in range(self.table.rowCount()):
            spin = self.table.cellWidget(row, 1)
            if spin:
                spin.setValue(value)
        self._update_summary()

    def _update_summary(self) -> None:
        entries = self._entries()
        if not entries:
            self.summary.setText("Todavía no hay fondos en el pase.")
            return
        total = sum(e["duration"] for e in entries)
        self.summary.setText(
            f"{len(entries)} fondo{'s' if len(entries) != 1 else ''} · "
            f"duración total del ciclo: {_fmt_duration(total)}")

    # ---------------------------------------------------------- resultado
    def accept(self) -> None:  # noqa: N802
        if not self._entries():
            QMessageBox.information(
                self, "Pase de diapositivas",
                "Añade al menos una imagen al pase.")
            return
        super().accept()

    def values(self) -> dict:
        """Configuración elegida: fondos, fundido y duración por defecto."""
        return {
            "items": self._entries(),
            "fade_ms": self.fade_spin.value(),
            "default_duration": self.default_spin.value(),
        }
