"""Motor del pase de diapositivas de fondos estáticos.

En KDE Plasma la rotación y el fundido cruzado los hace el propio plugin
`wel.video` (no hay temporizador externo y el cambio es suave). En GNOME,
gsettings no permite transiciones, así que la rotación se hace desde aquí con
un QTimer (cambio directo, documentado como limitación).

Si el plugin no estuviera instalado, en KDE se usa también el temporizador
como respaldo (con cambio directo).
"""

from __future__ import annotations

import logging
import os

from PySide6.QtCore import QObject, QTimer, Signal

from app.desktop import gnome, kde

log = logging.getLogger("wel.desktop.slideshow")


class SlideshowController(QObject):
    """Controla el pase de diapositivas mientras la aplicación está abierta."""

    tick = Signal(int, str)     # (índice, ruta) cada vez que cambia el fondo
    failed = Signal(str)        # error legible para la interfaz

    def __init__(self, env: dict, parent=None) -> None:
        super().__init__(parent)
        self.env = env
        self.items: list[dict] = []
        self._index = 0
        self._active = False
        self._plugin_mode = False
        self._fit = "crop"
        self._screen = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._advance)

    # ---------------------------------------------------------- estado
    @property
    def active(self) -> bool:
        return self._active

    @property
    def plugin_mode(self) -> bool:
        """True si la rotación la hace el plugin de Plasma (con fundido)."""
        return self._plugin_mode

    @property
    def count(self) -> int:
        return len(self.items)

    @property
    def current_title(self) -> str:
        if not self.items:
            return ""
        try:
            return str(self.items[self._index].get("title", ""))
        except IndexError:
            return ""

    # ---------------------------------------------------------- control
    def start(self, entries: list[dict], fade_ms: int = 800,
              fit: str = "crop", screen: int | None = None) -> bool:
        """Inicia el pase. `entries`: [{"path", "title", "duration"}]."""
        self.stop()
        clean: list[dict] = []
        for entry in entries:
            path = os.path.abspath(str(entry.get("path", "")))
            if not path or not os.path.isfile(path):
                log.warning("pase de diapositivas: se omite %r (no existe)", path)
                continue
            try:
                duration = max(1, int(entry.get("duration", 30)))
            except (TypeError, ValueError):
                duration = 30
            clean.append({
                "path": path,
                "title": str(entry.get("title") or os.path.basename(path)),
                "duration": duration,
            })
        if not clean:
            self.failed.emit("No hay imágenes válidas para el pase de diapositivas")
            return False

        self.items = clean
        self._fit = fit
        self._screen = screen
        desktop = self.env.get("desktop")

        if desktop == "kde":
            try:
                ok = kde.apply_slideshow(
                    [e["path"] for e in clean],
                    [e["duration"] for e in clean],
                    fade_ms=fade_ms, fit=fit, screen=screen)
            except FileNotFoundError:
                ok = False
            except Exception as e:  # noqa: BLE001
                log.error("error al aplicar el pase en KDE: %s", e)
                ok = False
            if ok:
                self._plugin_mode = True
                self._active = True
                self._index = 0
                log.info("pase de diapositivas activo (plugin): %d fondos", len(clean))
                self.tick.emit(0, clean[0]["path"])
                return True
            log.warning("el plugin de Plasma no está disponible; se usa el temporizador")

        elif desktop != "gnome":
            self.failed.emit("Este escritorio no permite pases de diapositivas")
            return False

        # GNOME o respaldo de KDE: rotación desde la aplicación
        if not self._apply(0):
            self.failed.emit("No se pudo aplicar el primer fondo del pase")
            self.items = []
            return False
        self._active = True
        self._index = 0
        log.info("pase de diapositivas activo (temporizador): %d fondos", len(clean))
        self.tick.emit(0, clean[0]["path"])
        self._schedule()
        return True

    def stop(self) -> None:
        """Detiene la rotación (no restaura el fondo; eso lo hace la ventana)."""
        self._timer.stop()
        self._active = False
        self._plugin_mode = False
        self._index = 0

    def clear(self) -> None:
        self.stop()
        self.items = []

    # ---------------------------------------------------------- interno
    def _apply(self, index: int) -> bool:
        path = self.items[index]["path"]
        try:
            if self.env.get("desktop") == "kde":
                return kde.apply(path, self._fit, screen=self._screen)
            return gnome.apply(path)
        except FileNotFoundError:
            log.warning("el archivo del pase ya no existe: %s", path)
            return False

    def _schedule(self) -> None:
        if not self._active or not self.items:
            return
        seconds = max(1, int(self.items[self._index].get("duration", 30)))
        self._timer.start(seconds * 1000)

    def _advance(self) -> None:
        if not self._active or not self.items:
            return
        self._index = (self._index + 1) % len(self.items)
        ok = self._apply(self._index)
        if ok:
            self.tick.emit(self._index, self.items[self._index]["path"])
        else:
            log.warning("no se pudo aplicar el fondo %d del pase",
                        self._index + 1)
        self._schedule()
