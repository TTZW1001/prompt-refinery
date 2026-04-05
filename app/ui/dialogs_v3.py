from __future__ import annotations

from typing import Callable, List, Optional

import markdown
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
)

from app.constants import APP_NAME, APP_VERSION
from app.models import HistoryRecord


def render_markdown_html(markdown_text: str, *, font_size: int, text_color: str, background: str) -> str:
    body = markdown.markdown(markdown_text, extensions=["extra", "fenced_code", "tables", "sane_lists"])
    return (
        "<html><body style="
        f"\"font-family:'Microsoft YaHei UI';font-size:{font_size}px;line-height:1.8;"
        f"padding:20px;color:{text_color};background:{background};\">"
        f"{body}</body></html>"
    )


class ApiKeyDialog(QDialog):
    def __init__(self, current_key: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("API 密钥设置")
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setModal(True)
        self.resize(700, 320)

        intro = QLabel("当前仅支持 DeepSeek API。保存后会加密写入本地配置文件，仅保存在当前电脑。")
        intro.setWordWrap(True)

        tip = QLabel("请输入 DeepSeek 平台的 API Key，其他平台的 Key 目前暂不支持。")
        tip.setObjectName("mutedLabel")
        tip.setWordWrap(True)

        self.key_edit = QLineEdit(current_key)
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.setPlaceholderText("请输入 DeepSeek API Key")

        self.status_label = QLabel(self._validation_message())
        self.status_label.setObjectName("mutedLabel")
        self.status_label.setWordWrap(True)

        form = QFormLayout()
        form.addRow("DeepSeek API Key", self.key_edit)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(12)
        layout.addWidget(intro)
        layout.addWidget(tip)
        layout.addLayout(form)
        layout.addWidget(self.status_label)
        layout.addWidget(buttons)

        self.key_edit.textChanged.connect(self._refresh_status)

    def _validation_message(self) -> str:
        value = self.key_edit.text().strip()
        if not value:
            return "状态：未设置。当前版本必须先配置 DeepSeek API Key 才能开始优化。"
        if len(value) < 16:
            return "状态：格式可能无效，请检查 DeepSeek API Key 是否完整。"
        return "状态：格式看起来有效。点击保存后会写入本地配置文件，下次启动会自动读取。"

    def _refresh_status(self) -> None:
        self.status_label.setText(self._validation_message())

    def api_key(self) -> str:
        return self.key_edit.text().strip()


class HelpDialog(QDialog):
    def __init__(self, *, html: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("使用说明")
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.resize(980, 760)

        browser = QTextBrowser()
        browser.setHtml(html)

        close_button = QPushButton("关闭")
        close_button.clicked.connect(self.accept)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.addWidget(browser)
        layout.addWidget(close_button, alignment=Qt.AlignRight)


class HistoryDialog(QDialog):
    def __init__(
        self,
        records: List[HistoryRecord],
        on_reload: Callable[[HistoryRecord], None],
        on_export: Callable[[HistoryRecord], None],
        on_delete: Callable[[List[str]], int],
        *,
        render_html: Callable[[str], str],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("历史记录")
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.resize(1280, 860)
        self.records = records
        self.on_reload = on_reload
        self.on_export = on_export
        self.on_delete = on_delete
        self.render_html = render_html

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索原始输入、结果或时间")

        self.framework_filter = QComboBox()
        self.framework_filter.addItem("全部框架", "")
        for name in sorted({record.framework_name for record in records}):
            self.framework_filter.addItem(name, name)

        self.list_widget = QListWidget()
        self.list_widget.setSelectionMode(QListWidget.ExtendedSelection)
        self.detail_browser = QTextBrowser()

        filter_layout = QHBoxLayout()
        filter_layout.addWidget(self.search_edit)
        filter_layout.addWidget(self.framework_filter)

        buttons = QHBoxLayout()
        self.reload_button = QPushButton("重新加载")
        self.export_button = QPushButton("导出选中")
        self.delete_button = QPushButton("删除选中")
        self.close_button = QPushButton("关闭")
        buttons.addWidget(self.reload_button)
        buttons.addWidget(self.export_button)
        buttons.addWidget(self.delete_button)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)

        body = QHBoxLayout()
        body.addWidget(self.list_widget, 2)
        body.addWidget(self.detail_browser, 3)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.addLayout(filter_layout)
        layout.addLayout(body)
        layout.addLayout(buttons)

        self.search_edit.textChanged.connect(self.refresh_list)
        self.framework_filter.currentIndexChanged.connect(self.refresh_list)
        self.list_widget.currentItemChanged.connect(self.render_detail)
        self.reload_button.clicked.connect(self.reload_selected)
        self.export_button.clicked.connect(self.export_selected)
        self.delete_button.clicked.connect(self.delete_selected)
        self.close_button.clicked.connect(self.accept)

        self.refresh_list()

    def refresh_list(self) -> None:
        keyword = self.search_edit.text().strip().lower()
        framework_name = self.framework_filter.currentData()
        self.list_widget.clear()
        for record in self.records:
            text_blob = " ".join([record.created_at, record.source_text, record.result_markdown]).lower()
            if keyword and keyword not in text_blob:
                continue
            if framework_name and record.framework_name != framework_name:
                continue
            item = QListWidgetItem(f"[{record.created_at}] {record.framework_name}")
            item.setData(Qt.UserRole, record)
            item.setToolTip(record.source_text[:200] or "无原始输入")
            self.list_widget.addItem(item)

        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)
        else:
            self.detail_browser.setHtml(self.render_html("暂无匹配记录。"))

    def render_detail(self, current: Optional[QListWidgetItem], previous: Optional[QListWidgetItem]) -> None:
        del previous
        if not current:
            self.detail_browser.setHtml(self.render_html("请选择一条记录。"))
            return
        record = current.data(Qt.UserRole)
        markdown_text = (
            f"# {record.framework_name}\n\n"
            f"- 时间：`{record.created_at}`\n"
            f"- 在线模型：`{'是' if record.used_api else '否'}`\n\n"
            f"## 原始输入\n\n{record.source_text or '无'}\n\n"
            f"## 结果\n\n{record.result_markdown}"
        )
        self.detail_browser.setHtml(self.render_html(markdown_text))

    def selected_records(self) -> List[HistoryRecord]:
        return [item.data(Qt.UserRole) for item in self.list_widget.selectedItems()]

    def reload_selected(self) -> None:
        records = self.selected_records()
        if not records:
            QMessageBox.information(self, "未选择记录", "请至少选择一条记录。")
            return
        self.on_reload(records[0])
        self.accept()

    def export_selected(self) -> None:
        records = self.selected_records()
        if not records:
            QMessageBox.information(self, "未选择记录", "请至少选择一条记录。")
            return
        for record in records:
            self.on_export(record)

    def delete_selected(self) -> None:
        records = self.selected_records()
        if not records:
            QMessageBox.information(self, "未选择记录", "请至少选择一条记录。")
            return
        if QMessageBox.question(self, "确认删除", f"确定删除 {len(records)} 条历史记录吗？") != QMessageBox.Yes:
            return
        removed = self.on_delete([record.record_id for record in records])
        QMessageBox.information(self, "删除完成", f"已删除 {removed} 条记录。")
        targets = {record.record_id for record in records}
        self.records = [record for record in self.records if record.record_id not in targets]
        self.refresh_list()


def default_help_markdown() -> str:
    return (
        f"# {APP_NAME}\n\n"
        "## 快速开始\n"
        "1. 在左侧输入原始需求，或导入 `.txt` / `.md` 文件。\n"
        "2. 选择优化框架；点问号可查看当前框架说明，点“框架预览”可看案例。\n"
        "3. 先在“设置 -> API 密钥”中保存 DeepSeek API Key。\n"
        "4. 点击“开始优化”，右侧会生成最终可直接复制的提示词。\n\n"
        "## 快捷键\n"
        "- `Ctrl+O` 导入文件\n"
        "- `Ctrl+S` 导出结果\n"
        "- `Ctrl+Enter` 开始优化\n"
        "- `Ctrl+Z / Ctrl+Y` 撤销 / 重做\n"
        "- `Ctrl+L` 清空输入\n\n"
        f"## 版本\n- `{APP_VERSION}`"
    )
