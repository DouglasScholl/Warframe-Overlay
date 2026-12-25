"""Ícone na bandeja do sistema: mostrar/ocultar o overlay e sair."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from ui.icons import menu_icon
from ui.overlay import OverlayWindow
from ui.theme import LIGHT, VOID, load_fonts, menu_style, window_scale

ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
SMALL = 24  # até aqui (bandeja e barra de tarefas) o traço engrossa e o vão abre
UNITS = 1000.0  # a marca é montada grande e depois reduzida: pequena, o Qt facetaria as curvas
TILT = -28


def _mark(small: bool) -> QPainterPath:
    """Planeta com um anel, num quadrado de UNITS centrado em 0. O vão mostra quem está na frente."""
    planet, across, down = 0.205, 0.405, 0.142
    width, gap = (0.08, 0.055) if small else (0.055, 0.04)
    if small:
        planet, down = 0.21, 0.155

    def oval(a: float, b: float) -> QPainterPath:
        path = QPainterPath()
        path.addEllipse(QPointF(0, 0), a * UNITS, b * UNITS)
        return path

    def band(half: float) -> QPainterPath:
        return tilt.map(oval(across + half, down + half).subtracted(oval(across - half, down - half)))

    tilt = QTransform().rotate(TILT)
    near = QPainterPath()
    near.addRect(QRectF(-UNITS, 0, 2 * UNITS, UNITS))
    near = tilt.map(near)
    ring = band(width / 2)
    body = oval(planet, planet).subtracted(band(width / 2 + gap).intersected(near))
    front = ring.intersected(near)
    back = ring.subtracted(near).subtracted(oval(planet + gap, planet + gap))
    return body.united(front).united(back)


def draw_mark(p: QPainter, box: QRectF, small: bool = False) -> None:
    """A marca do app: um planeta e a sua órbita."""
    p.save()
    p.translate(box.center())
    p.scale(box.width() / UNITS, box.width() / UNITS)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(LIGHT))
    p.drawPath(_mark(small))
    p.restore()


def icon_image(size: int) -> QImage:
    """O ícone do app: a marca em branco sobre um círculo escuro, com um aro fino em volta."""
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    box = QRectF(0, 0, size, size)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(VOID))
    painter.drawEllipse(box)
    draw_mark(painter, box, small=size <= SMALL)
    rim = max(1.0, size * 0.012)
    painter.setOpacity(0.3)  # como o trilho dos anéis: aparece no fundo escuro e some no claro
    painter.setPen(QPen(QColor(LIGHT), rim))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(box.adjusted(rim / 2, rim / 2, -rim / 2, -rim / 2))
    painter.end()
    return image


def make_icon() -> QIcon:
    """Ícone do app (bandeja e janelas), em vários tamanhos para ficar nítido."""
    icon = QIcon()
    for size in ICON_SIZES:
        icon.addPixmap(QPixmap.fromImage(icon_image(size)))
    return icon


class TrayIcon(QSystemTrayIcon):
    """Clique no ícone alterna o overlay; o menu escolhe a missão e sai."""

    pick_mission_requested = Signal()
    settings_requested = Signal()
    diagnostic_requested = Signal()
    recording_requested = Signal(bool)  # True = gravar; False = parar
    calibration_requested = Signal()
    buffs_requested = Signal()
    fissures_requested = Signal()
    update_requested = Signal()
    today_requested = Signal()
    health_requested = Signal()

    def __init__(self, overlay: OverlayWindow, parent: QObject | None = None) -> None:
        super().__init__(make_icon(), parent)
        self._overlay = overlay
        self.setToolTip("WF Overlay")

        load_fonts()
        k = window_scale()
        self._menu = QMenu()
        # Sem moldura nem sombra do Windows, para os cantos redondos aparecerem.
        self._menu.setWindowFlags(
            Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint
        )
        self._menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._menu.setStyleSheet(menu_style(k))

        def add(icon: str, text: str, on_click: Callable[[], None]) -> QAction:
            action = QAction(menu_icon(icon, round(18 * k)), text, self._menu)
            action.triggered.connect(lambda: on_click())
            self._menu.addAction(action)
            return action

        self.toggle_action = add("eye", "", overlay.toggle)
        self.today_action = add("today", "Hoje no Warframe", self.today_requested.emit)
        self.pick_mission_action = add("pin", "Escolher missão", self.pick_mission_requested.emit)
        self.fissures_action = add("fissure", "Fendas do Void", self.fissures_requested.emit)
        self.settings_action = add("gear", "Configurações", self.settings_requested.emit)
        self.buffs_action = add("buff", "Meus buffs", self.buffs_requested.emit)
        self.calibration_action = add("calibrate", "Calibrar leitura", self.calibration_requested.emit)
        self.health_action = add("heart", "Saúde do overlay", self.health_requested.emit)
        self.diagnostic_action = add("file", "Salvar diagnóstico", self.diagnostic_requested.emit)
        self.record_action = add("record", "", lambda: self.recording_requested.emit(not self._recording))
        self._set_recording(False)
        self.update_action = add("update", "", self.update_requested.emit)
        self.offer_update("")
        self._menu.addSeparator()
        self.quit_action = add("power", "Sair", QApplication.quit)
        self.setContextMenu(self._menu)

        self._on_message_click: Callable[[], None] | None = None
        self.messageClicked.connect(self._message_clicked)
        self.activated.connect(self._on_activated)
        overlay.user_visible_changed.connect(self._update_label)
        self._update_label(overlay.user_visible())

    def offer_update(self, version: str) -> None:
        """Com uma versão, o item do menu a anuncia; com "", volta a ser a busca."""
        self.update_action.setText(
            f"Atualizar para v{version}" if version else "Procurar atualizações"
        )

    def show_recording(self, on: bool, text: str, folder: str) -> None:
        """O leitor começou ou parou de gravar os buffs. folder: onde ficou; "" = não gravou."""
        self._set_recording(on)
        if on:
            self.notify("Gravando os buffs da missão. Para sozinho em 5 minutos, ou em Parar gravação, neste menu.")
        elif folder:
            self.notify(
                f"{text} Clique para abrir a pasta, e confira as imagens antes de mandar para alguém.",
                on_click=lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(folder)),
            )
        else:
            self.notify(text)

    def _set_recording(self, on: bool) -> None:
        self._recording = on
        self.record_action.setText("Parar gravação" if on else "Gravar buffs")

    def notify(
        self,
        text: str,
        title: str = "WF Overlay",
        on_click: Callable[[], None] | None = None,
    ) -> None:
        """Aviso na bandeja. on_click vale só para este aviso."""
        self._on_message_click = on_click
        self.showMessage(title, text, make_icon(), 10000)

    def _message_clicked(self) -> None:
        if self._on_message_click is not None:
            self._on_message_click()

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._overlay.toggle()

    def _update_label(self, visible: bool) -> None:
        self.toggle_action.setText("Ocultar overlay" if visible else "Mostrar overlay")
