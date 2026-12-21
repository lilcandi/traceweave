"""「夜网 / 昼网」双主题：夜网（深夜丝绒×缎带粉）与昼网（奶油白×樱粉）。

v3.0 品牌重塑：保留 v2 的黑粉/白粉视觉语言，仅将主题显示名从
「黑丝 / 白丝」改为更贴合「蛛丝马迹」定位的「夜网 / 昼网」；
配置键 dark_theme 保持不变，老用户配置零迁移。

装饰语言：缎带渐变按钮、蕾丝虚线边、粉色缎带进度条、圆角卡片化面板。
apply(app, dark=True) 应用深色，False 应用浅色。
"""

# —— 调色板（供 QSS 内插与 UI 内联色引用） ——
DARK = {
    "bg": "#0d0b10",        # 黑丝绒底
    "surface": "#151119",   # 卡片
    "surface2": "#1b1521",  # 输入/悬停
    "border": "#332840",    # 暗紫粉描边
    "text": "#f2ecf4",
    "dim": "#a894a8",
    "pink": "#f4a8c9",      # 缎带粉
    "pink2": "#ff8fbf",     # 亮粉
    "sel": "#3d2536",       # 选中底
    "grid": "#241c2c",
}
LIGHT = {
    "bg": "#fdf6f9",        # 奶油白
    "surface": "#ffffff",
    "surface2": "#fbeef4",
    "border": "#f0d3e0",
    "text": "#33222c",
    "dim": "#9a7f8c",
    "pink": "#e88bb0",
    "pink2": "#ff9ec4",
    "sel": "#fbdfe9",
    "grid": "#f5e3ec",
}

_BASE_FONT = ('font-family: "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", sans-serif;')


def _qss(c: dict, dark: bool) -> str:
    grad_btn = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, "
                f"stop:0 {c['pink']}, stop:1 {c['pink2']})")
    return f"""
* {{ outline: none; }}
QWidget {{
    background-color: {c['bg']};
    color: {c['text']};
    {_BASE_FONT}
    font-size: 13px;
}}
QMainWindow, QDialog {{ background-color: {c['bg']}; }}
QLabel {{ background: transparent; }}

/* ── 输入类：圆角 + 聚焦粉描边 ── */
QLineEdit, QComboBox, QSpinBox {{
    background-color: {c['surface']};
    border: 1px solid {c['border']};
    border-radius: 9px;
    padding: 5px 10px;
    color: {c['text']};
    selection-background-color: {c['sel']};
    selection-color: {c['text']};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border: 1px solid {c['pink']};
    background-color: {c['surface2']};
}}
QLineEdit::placeholder {{ color: {c['dim']}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{
    image: none; width: 0; height: 0;
    border-left: 5px solid transparent; border-right: 5px solid transparent;
    border-top: 6px solid {c['pink']}; margin-right: 8px;
}}
QComboBox QAbstractItemView {{
    background-color: {c['surface']}; color: {c['text']};
    border: 1px solid {c['pink']}; border-radius: 8px;
    selection-background-color: {c['sel']}; selection-color: {c['text']};
    outline: none;
}}
QSpinBox::up-button, QSpinBox::down-button {{
    background: {c['surface2']}; border: none; width: 16px;
}}

/* ── 按钮：悬停泛粉、按下回陷 ── */
QPushButton {{
    background-color: {c['surface']};
    border: 1px solid {c['border']};
    border-radius: 9px;
    padding: 6px 14px;
    color: {c['text']};
}}
QPushButton:hover {{
    border: 1px solid {c['pink']};
    background-color: {c['surface2']};
    color: {c['pink2']};
}}
QPushButton:pressed {{ background-color: {c['sel']}; }}
QPushButton:disabled {{ color: {c['dim']}; border-color: {c['border']}; background: {c['bg']}; }}

/* 主按钮：缎带渐变 */
QPushButton#primaryBtn {{
    background-color: {grad_btn};
    color: #3d1f30;
    font-weight: 600; border: none; border-radius: 9px; padding: 6px 18px;
}}
QPushButton#primaryBtn:hover {{
    background-color: {grad_btn};
    border: 1px solid {c['pink2']};
    color: #2b1420;
}}
QPushButton#primaryBtn:pressed {{ background-color: {c['pink']}; }}

/* ── 表格：卡片化 + 缎带表头线 + 粉色选中 ── */
QTableView, QTableWidget {{
    background-color: {c['surface']};
    alternate-background-color: {c['surface2']};
    color: {c['text']};
    gridline-color: {c['grid']};
    border: 1px solid {c['border']};
    border-radius: 10px;
    selection-background-color: {c['sel']};
    selection-color: {c['text']};
}}
QTableView::item, QTableWidget::item {{ padding: 4px 6px; border: none; }}
QTableView::item:hover, QTableWidget::item:hover {{ background-color: {c['sel']}; }}
QHeaderView::section {{
    background-color: {c['surface2']}; color: {c['dim']};
    border: none; border-bottom: 2px solid {c['pink']};
    padding: 7px 8px; font-weight: 600;
}}
QTableCornerButton::section {{ background: {c['surface2']}; border: none; }}

/* ── 预览面板：蕾丝虚线相框 ── */
QLabel#prev_img {{
    background-color: {c['surface']};
    border: 2px dashed {c['pink']};
    border-radius: 12px;
    color: {c['dim']};
}}
QLabel#prev_name {{ color: {c['text']}; font-weight: 600; background: transparent; }}
QLabel#prev_meta {{ color: {c['dim']}; background: transparent; }}

/* ── 进度条：粉色缎带 ── */
QProgressBar {{
    background: {c['surface']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    text-align: center;
    color: {c['text']};
    font-weight: 600;
}}
QProgressBar::chunk {{
    border-radius: 7px;
    background-color: {grad_btn};
}}

/* ── 滚动条：细圆粉柄 ── */
QScrollBar:vertical {{ background: {c['bg']}; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {c['pink']}; border-radius: 5px; min-height: 32px; }}
QScrollBar::handle:vertical:hover {{ background: {c['pink2']}; }}
QScrollBar:horizontal {{ background: {c['bg']}; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {c['pink']}; border-radius: 5px; min-width: 32px; }}
QScrollBar::handle:horizontal:hover {{ background: {c['pink2']}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    background: none; border: none; width: 0; height: 0;
}}

/* ── 勾选框：粉缎勾 ── */
QCheckBox {{ spacing: 7px; color: {c['text']}; background: transparent; }}
QCheckBox::indicator {{
    width: 15px; height: 15px;
    border: 1px solid {c['pink']}; border-radius: 5px; background: {c['surface']};
}}
QCheckBox::indicator:checked {{ background: {c['pink']}; border-color: {c['pink2']}; }}

/* ── 状态栏：斜体注记 ── */
QStatusBar {{ background: {c['surface2']}; color: {c['dim']}; border-top: 1px solid {c['border']}; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ background: transparent; color: {c['dim']}; font-style: italic; }}

QToolTip {{
    background-color: {c['surface']}; color: {c['text']};
    border: 1px solid {c['pink']}; border-radius: 6px; padding: 5px 8px;
}}
QSplitter::handle {{ background: {c['border']}; width: 2px; }}
QSplitter::handle:hover {{ background: {c['pink']}; }}
QMenu {{
    background: {c['surface']}; color: {c['text']};
    border: 1px solid {c['pink']}; border-radius: 8px; padding: 4px;
}}
QMenu::item {{ padding: 6px 18px; border-radius: 5px; }}
QMenu::item:selected {{ background: {c['sel']}; color: {c['pink2']}; }}
QMenu::separator {{ height: 1px; background: {c['border']}; margin: 3px 6px; }}
QMessageBox {{ background: {c['surface']}; }}
QMessageBox QLabel {{ color: {c['text']}; }}
"""


def apply(app, dark: bool = True) -> None:
    """dark=True 应用「夜网」深色主题；False 应用「昼网」浅色主题。"""
    app.setStyleSheet(_qss(DARK if dark else LIGHT, dark))
