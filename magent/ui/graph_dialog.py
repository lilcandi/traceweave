"""资源关联图谱（v3.0 阶段5 P2）：QGraphicsView 径向布局，无额外依赖。

节点 = 资源(infohash) / 来源 / 关键词；边 = "出现在"(资源-来源)、
"同名变体"(资源-资源)、"命中"(资源-关键词)。
"""
from __future__ import annotations

import math

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QDialog, QGraphicsEllipseItem, QGraphicsScene, QGraphicsTextItem,
    QGraphicsView, QLabel, QVBoxLayout,
)

_COLORS = {
    "resource": "#e88bb0",
    "source": "#4aa3df",
    "keyword": "#d9a520",
}


class GraphView(QGraphicsView):
    def __init__(self, scene):
        super().__init__(scene)
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setBackgroundBrush(QBrush(QColor("#0d0b10")))

    def wheelEvent(self, event):
        f = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale(f, f)
        event.accept()


class GraphDialog(QDialog):
    """从当前结果集构建关联图谱。"""

    def __init__(self, rows: list, keyword: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("🕸 资源关联图谱")
        self.resize(900, 680)
        v = QVBoxLayout(self)
        self.scene = QGraphicsScene()
        self.view = GraphView(self.scene)
        v.addWidget(self.view, 1)
        counts = self._build(rows, keyword)
        v.addWidget(QLabel(
            f"节点 {counts['nodes']} · 边 {counts['edges']}（滚轮缩放，拖拽平移）"))

    def _node(self, x, y, label, kind, radius=10):
        color = QColor(_COLORS.get(kind, "#8e8e99"))
        item = QGraphicsEllipseItem(x - radius, y - radius, radius * 2, radius * 2)
        item.setBrush(QBrush(color))
        item.setPen(QPen(QColor("#ffffff"), 1))
        self.scene.addItem(item)
        text = QGraphicsTextItem(label[:24])
        text.setDefaultTextColor(QColor("#fdf6f9"))
        text.setPos(x + radius + 2, y - 8)
        self.scene.addItem(text)
        return (x, y)

    def _edge(self, a, b, color="#555"):
        line = self.scene.addLine(a[0], a[1], b[0], b[1], QPen(QColor(color), 1))
        line.setZValue(-1)

    def _build(self, rows: list, keyword: str) -> dict:
        rows = rows[:60]  # 控制图规模，避免上千节点卡顿
        center = (0, 0)
        kw_pos = self._node(*center, keyword or "结果集", "keyword", radius=14)
        n_nodes, n_edges = 1, 0
        n = max(1, len(rows))
        for i, r in enumerate(rows):
            ang = 2 * math.pi * i / n
            rad = 180 + (i % 3) * 60
            pos = (math.cos(ang) * rad, math.sin(ang) * rad)
            ih = (r.get("infohash") or "")[:8] or "?"
            name = r.get("name") or ih
            res = self._node(*pos, f"{name[:18]}", "resource")
            self._edge(kw_pos, res, "#d9a520")
            n_nodes += 1; n_edges += 1
            src = r.get("source") or "web"
            s_ang = ang + math.pi / n
            s_pos = (math.cos(s_ang) * (rad + 90), math.sin(s_ang) * (rad + 90))
            s_node = self._node(*s_pos, src, "source", radius=7)
            self._edge(res, s_node, "#4aa3df")
            n_nodes += 1; n_edges += 1
        return {"nodes": n_nodes, "edges": n_edges}
