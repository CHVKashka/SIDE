import math

from PyQt6.QtCore import QLineF, QPointF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsLineItem,
    QGraphicsPolygonItem,
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
)

from src.i18n import t
from src.ui.widgets.base_dock_widget import BaseDockWidget

NODE_RADIUS = 30
NODE_FILL = QColor("#2A2E38")
NODE_BORDER = QColor("#3A3D52")
NODE_TEXT = QColor("#C9CDD6")
EDGE_COLOR = QColor("#5FA8D3")
LABEL_COLOR = QColor("#9BB4C7")
PLACEHOLDER_COLOR = QColor("#6C7086")
ARROW_SIZE = 10
BIDIRECTIONAL_OFFSET = 10
# Запас сцены вокруг графа, чтобы его можно было перетаскивать ЛКМ
# (ScrollHandDrag прокручивает view, только когда сцена больше вьюпорта).
PAN_MARGIN = 1000


class GraphView(QGraphicsView):
    """`QGraphicsView` с колесом мыши как зумом (а не прокруткой) и
    перетаскиванием холста левой кнопкой — граф связей обычно просматривают
    именно так, в отличие от текстовых виджетов приложения."""

    def __init__(self, scene: QGraphicsScene, parent=None):
        super().__init__(scene, parent)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)

    def wheelEvent(self, event) -> None:
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale(factor, factor)


class ConnectionsDock(BaseDockWidget):
    """Док-окно графа связей файлов проекта: узлы — lua-файлы, стрелки —
    реально работающие связи (когда обе стороны согласны, см.
    `engine.simulator_network.compute_active_connections`) с числом
    транслируемых числовых/логических каналов и суммарной тиковой задержкой
    (трансляция + приём, см. `ChannelConnection.numbers_delay`/`bools_delay`)
    на подписи."""

    DEFAULT_AREA = Qt.DockWidgetArea.BottomDockWidgetArea

    def __init__(self, parent=None):
        super().__init__(t("dock.connections.title"), parent)

    def _setup_ui(self) -> None:
        self.scene = QGraphicsScene(self.content)
        self.view = GraphView(self.scene, self.content)
        self.content_layout.addWidget(self.view)

    def set_graph(self, filenames: list[str], connections: list) -> None:
        """`connections` — список `engine.simulator_network.ChannelConnection`."""
        self.scene.clear()

        if not filenames:
            placeholder = self.scene.addText(t("connections.no_project"))
            placeholder.setDefaultTextColor(PLACEHOLDER_COLOR)
            return

        positions = self._layout_positions(filenames)

        # Рёбра рисуются раньше узлов, чтобы линии оказались под кружками, а не поверх подписей.
        pair_seen: dict[frozenset, int] = {}
        for connection in connections:
            key = frozenset((connection.source, connection.target))
            index = pair_seen.get(key, 0)
            pair_seen[key] = index + 1
            bidirectional = self._pair_has_both_directions(connections, connection.source, connection.target)
            offset = 0.0
            if bidirectional:
                offset = BIDIRECTIONAL_OFFSET if connection.source < connection.target else -BIDIRECTIONAL_OFFSET
            self._draw_edge(positions[connection.source], positions[connection.target], offset, connection)

        for name, pos in positions.items():
            self._draw_node(name, pos)

        bounds = self.scene.itemsBoundingRect()
        self.scene.setSceneRect(
            bounds.adjusted(-PAN_MARGIN, -PAN_MARGIN, PAN_MARGIN, PAN_MARGIN)
        )
        self.view.centerOn(bounds.center())

    @staticmethod
    def _pair_has_both_directions(connections: list, a: str, b: str) -> bool:
        forward = any(c.source == a and c.target == b for c in connections)
        backward = any(c.source == b and c.target == a for c in connections)
        return forward and backward

    @staticmethod
    def _layout_positions(filenames: list[str]) -> dict[str, QPointF]:
        """Узлы равномерно по кругу — простая раскладка без внешних библиотек,
        достаточная для типичного числа файлов в проекте."""
        if len(filenames) == 1:
            return {filenames[0]: QPointF(0, 0)}

        radius = max(140, 45 * len(filenames))
        positions: dict[str, QPointF] = {}
        for index, name in enumerate(filenames):
            angle = 2 * math.pi * index / len(filenames)
            positions[name] = QPointF(radius * math.cos(angle), radius * math.sin(angle))
        return positions

    def _draw_node(self, name: str, pos: QPointF) -> None:
        ellipse = QGraphicsEllipseItem(pos.x() - NODE_RADIUS, pos.y() - NODE_RADIUS, NODE_RADIUS * 2, NODE_RADIUS * 2)
        ellipse.setBrush(NODE_FILL)
        ellipse.setPen(QPen(NODE_BORDER, 2))
        self.scene.addItem(ellipse)

        text = QGraphicsTextItem(name)
        text.setDefaultTextColor(NODE_TEXT)
        rect = text.boundingRect()
        text.setPos(pos.x() - rect.width() / 2, pos.y() - rect.height() / 2)
        self.scene.addItem(text)

    def _draw_edge(self, start: QPointF, end: QPointF, offset: float, connection) -> None:
        dx, dy = end.x() - start.x(), end.y() - start.y()
        length = math.hypot(dx, dy)
        if length == 0:
            return
        ux, uy = dx / length, dy / length
        px, py = -uy, ux  # перпендикуляр — для разведения пары встречных стрелок и подписи

        start_edge = QPointF(start.x() + ux * NODE_RADIUS + px * offset, start.y() + uy * NODE_RADIUS + py * offset)
        end_edge = QPointF(end.x() - ux * NODE_RADIUS + px * offset, end.y() - uy * NODE_RADIUS + py * offset)

        line = QGraphicsLineItem(QLineF(start_edge, end_edge))
        line.setPen(QPen(EDGE_COLOR, 2))
        self.scene.addItem(line)

        angle = math.atan2(end_edge.y() - start_edge.y(), end_edge.x() - start_edge.x())
        tip = end_edge
        left = QPointF(
            tip.x() - ARROW_SIZE * math.cos(angle - math.pi / 6), tip.y() - ARROW_SIZE * math.sin(angle - math.pi / 6)
        )
        right = QPointF(
            tip.x() - ARROW_SIZE * math.cos(angle + math.pi / 6), tip.y() - ARROW_SIZE * math.sin(angle + math.pi / 6)
        )
        arrow_head = QGraphicsPolygonItem(QPolygonF([tip, left, right]))
        arrow_head.setBrush(EDGE_COLOR)
        arrow_head.setPen(QPen(Qt.PenStyle.NoPen))
        self.scene.addItem(arrow_head)

        label_text = self._format_label(connection)
        if label_text:
            label = QGraphicsTextItem(label_text)
            label.setDefaultTextColor(LABEL_COLOR)
            mid = QPointF(
                (start_edge.x() + end_edge.x()) / 2 + px * 14,
                (start_edge.y() + end_edge.y()) / 2 + py * 14,
            )
            rect = label.boundingRect()
            label.setPos(mid.x() - rect.width() / 2, mid.y() - rect.height() / 2)
            self.scene.addItem(label)

    @staticmethod
    def _format_label(connection) -> str:
        parts = []
        if connection.numbers:
            label = t("connections.numbers_label", count=len(connection.numbers))
            delay = getattr(connection, "numbers_delay", 0)
            if delay:
                label += " " + t("connections.delay_suffix", delay=delay)
            parts.append(label)
        if connection.bools:
            label = t("connections.bools_label", count=len(connection.bools))
            delay = getattr(connection, "bools_delay", 0)
            if delay:
                label += " " + t("connections.delay_suffix", delay=delay)
            parts.append(label)
        return ", ".join(parts)
