"""自定义源规则包管理（v3.0 阶段4 P1）。

纯 JSON 配置：查看已加载规则、导入新规则文件、打开规则目录。
**不执行任何规则里的代码**，只按声明式字段解析。
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

_RULE_TEMPLATE = {
    "id": "example", "name": "示例站点", "type": "html",
    "url": "https://site.example/search?q={q}", "need_proxy": False,
    "item": r'<a[^>]*href="(magnet:[^"]+)"[^>]*>(.*?)</a>',
    "infohash_group": 1, "title_group": 2,
}


class RulesDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("📚 资源库规则包")
        self.resize(620, 420)
        from .. import config
        self.rules_dir = Path(config.DATA_DIR) / "rules"
        self.rules_dir.mkdir(parents=True, exist_ok=True)

        v = QVBoxLayout(self)
        v.addWidget(QLabel(
            "规则包是纯 JSON 声明式配置（不执行任何代码）。把 *.json 放进规则目录即可扩展搜索源。"))
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["源 id", "名称", "类型/需代理"])
        self.table.horizontalHeader().setStretchLastSection(True)
        v.addWidget(self.table, 1)

        row = QHBoxLayout()
        imp = QPushButton("＋ 导入规则…")
        imp.clicked.connect(self._import)
        tpl = QPushButton("生成示例模板")
        tpl.clicked.connect(self._template)
        opendir = QPushButton("打开规则目录")
        opendir.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.rules_dir))))
        row.addWidget(imp)
        row.addWidget(tpl)
        row.addWidget(opendir)
        row.addStretch(1)
        v.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self._refresh()

    def _refresh(self):
        files = sorted(self.rules_dir.glob("*.json"))
        self.table.setRowCount(len(files))
        for i, p in enumerate(files):
            try:
                rule = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                rule = {}
            self.table.setItem(i, 0, QTableWidgetItem(str(rule.get("id") or p.stem)))
            self.table.setItem(i, 1, QTableWidgetItem(str(rule.get("name") or "")))
            self.table.setItem(i, 2, QTableWidgetItem(
                f"{rule.get('type', 'html')} / {'需代理' if rule.get('need_proxy') else '直连'}"))

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择规则文件", "", "JSON (*.json)")
        if not path:
            return
        try:
            rule = json.loads(open(path, encoding="utf-8").read())
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "导入失败", f"不是合法的 JSON 规则：{e}")
            return
        if not isinstance(rule, dict) or not rule.get("id") or not rule.get("url"):
            QMessageBox.warning(self, "导入失败", "规则必须至少含 id 与 url 字段")
            return
        shutil.copyfile(path, self.rules_dir / f"{rule['id']}.json")
        self._refresh()
        QMessageBox.information(self, "已导入",
                                f"规则 {rule['id']} 已导入，重启程序后生效。")

    def _template(self):
        dest = self.rules_dir / "_template.json"
        dest.write_text(json.dumps(_RULE_TEMPLATE, ensure_ascii=False, indent=2),
                        encoding="utf-8")
        self._refresh()
