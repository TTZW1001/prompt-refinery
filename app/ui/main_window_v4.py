from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Optional

import markdown
from PyQt5.QtCore import QMimeData, QObject, Qt, QThread, pyqtSignal
from PyQt5.QtGui import QCloseEvent, QFont, QIcon, QKeySequence
from PyQt5.QtWidgets import (
    QAction,
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QShortcut,
    QSplitter,
    QStatusBar,
    QTabWidget,
    QTextBrowser,
    QTextEdit,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.api_v2 import APIManager
from app.constants import APP_NAME, APP_VERSION, MAX_IMPORT_SIZE, THEMES
from app.frameworks_v3 import FRAMEWORKS, framework_help_markdown, framework_tooltip, get_framework_choices
from app.models import HistoryRecord
from app.storage import HistoryStore, SettingsStore
from app.ui.dialogs_v3 import ApiKeyDialog, HelpDialog, HistoryDialog, default_help_markdown, render_markdown_html
from app.utils import AppPaths, app_icon_path, detect_and_read_text, make_record_id, setup_logging, timestamp_filename, word_count


class DropTextEdit(QTextEdit):
    file_dropped = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)

    def canInsertFromMimeData(self, source: QMimeData) -> bool:
        return source.hasUrls() or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source: QMimeData) -> None:
        if source.hasUrls():
            for url in source.urls():
                if url.isLocalFile():
                    self.file_dropped.emit(url.toLocalFile())
                    return
        super().insertFromMimeData(source)


class Worker(QObject):
    finished = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, api_key: str, source_text: str, framework_key: str) -> None:
        super().__init__()
        self.api_key = api_key
        self.source_text = source_text
        self.framework_key = framework_key

    def run(self) -> None:
        try:
            result = APIManager(self.api_key).optimize_prompt(self.source_text, self.framework_key, {})
            self.finished.emit(result)
        except Exception as exc:
            logging.exception("优化失败")
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.paths = AppPaths()
        setup_logging(self.paths)
        self.settings_store = SettingsStore(self.paths)
        self.history_store = HistoryStore(self.paths)
        self.settings = self.settings_store.load()
        if self.settings.font_size < 24:
            self.settings.font_size = 24
            self.settings_store.save(self.settings)
        self.current_thread: Optional[QThread] = None
        self.current_worker: Optional[Worker] = None

        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.resize(1760, 1120)
        self.setMinimumSize(1360, 920)

        self._build_ui()
        self._build_menu()
        self._bind_shortcuts()
        self._load_settings()
        self._refresh_history_status()

    def _theme(self) -> dict:
        return THEMES[self.settings.theme]

    def _render_dialog_html(self, markdown_text: str) -> str:
        theme = self._theme()
        return render_markdown_html(
            markdown_text,
            font_size=max(18, self.settings.font_size - 2),
            text_color=theme["text"],
            background=theme["background"],
        )

    def _build_ui(self) -> None:
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(22)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self._build_left_panel())
        splitter.addWidget(self._build_right_panel())
        splitter.setSizes([720, 980])
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 5)

        layout.addWidget(self._build_guide_panel())
        layout.addWidget(splitter, 1)
        self.setCentralWidget(root)

        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.status.showMessage("就绪。请先配置并保存 API Key，再开始优化。")

    def _build_guide_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("guideCard")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(12)

        title = QLabel("使用说明")
        title.setObjectName("heroTitle")
        layout.addWidget(title)

        for text in [
            "1. 在左侧输入你的原始需求、背景、素材或目标。",
            "2. 选择一个优化框架；点问号看框架说明，点“框架预览”看案例。",
            "3. 先在“设置 -> API 密钥”里保存 DeepSeek API Key。",
            "4. 点击“开始优化”，右侧会生成最终优化后的提示词。",
            "开发人员：小贴 和 codex",
        ]:
            label = QLabel(text)
            label.setObjectName("heroSubtitle")
            label.setWordWrap(True)
            layout.addWidget(label)
        return panel

    def _build_left_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("editorCard")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        title = QLabel("输入区域")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)

        note = QLabel("把你的原始需求、使用场景、希望的输出形式直接写在这里。")
        note.setObjectName("mutedLabel")
        note.setWordWrap(True)
        layout.addWidget(note)

        self.source_editor = DropTextEdit()
        self.source_editor.setPlaceholderText("例如：帮我把这段产品介绍改写成更适合短视频口播的脚本，并且语气自然、节奏快。")
        self.source_editor.file_dropped.connect(self.import_file)
        self.source_editor.textChanged.connect(self._update_counts)
        layout.addWidget(self.source_editor, 1)

        self.word_count_label = QLabel("原始输入字数：0")
        self.word_count_label.setObjectName("mutedLabel")
        layout.addWidget(self.word_count_label)

        picker_row = QHBoxLayout()
        picker_row.setSpacing(12)
        picker_row.addWidget(QLabel("优化框架"))
        self.framework_combo = QComboBox()
        for value, label in get_framework_choices():
            self.framework_combo.addItem(label, value)
        self.framework_combo.currentIndexChanged.connect(self._on_framework_changed)
        picker_row.addWidget(self.framework_combo, 1)

        self.framework_help = QToolButton()
        self.framework_help.setText("?")
        self.framework_help.setAutoRaise(True)
        self.framework_help.setToolTip("选择框架后查看当前框架说明")
        self.framework_help.clicked.connect(self.show_framework_help)
        picker_row.addWidget(self.framework_help)
        layout.addLayout(picker_row)

        action_row = QHBoxLayout()
        action_row.setSpacing(12)
        self.import_button = QPushButton("导入文件")
        self.clear_button = QPushButton("清空输入")
        self.preview_prompt_button = QPushButton("框架预览")
        self.optimize_button = QPushButton("开始优化")
        self.import_button.clicked.connect(self.choose_file)
        self.clear_button.clicked.connect(self.clear_inputs)
        self.preview_prompt_button.clicked.connect(self.preview_structured_prompt)
        self.optimize_button.clicked.connect(self.start_optimization)
        self.optimize_button.setEnabled(False)
        action_row.addWidget(self.import_button)
        action_row.addWidget(self.clear_button)
        action_row.addWidget(self.preview_prompt_button)
        action_row.addStretch(1)
        action_row.addWidget(self.optimize_button)
        layout.addLayout(action_row)
        return panel

    def _build_right_panel(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("resultCard")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        header = QHBoxLayout()
        title = QLabel("优化结果")
        title.setObjectName("sectionTitle")
        hint = QLabel("这里只保留最终优化后的提示词")
        hint.setObjectName("mutedLabel")
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(hint)
        layout.addLayout(header)

        self.result_toolbar = QToolBar()
        self.result_toolbar.setMovable(False)
        self.result_tabs = QTabWidget()
        self.result_editor = QTextEdit()
        self.result_editor.setPlaceholderText("优化后的提示词会显示在这里，可继续编辑后导出。")
        self.result_editor.textChanged.connect(self._sync_preview)
        self.result_preview = QTextBrowser()
        self.result_tabs.addTab(self.result_editor, "Markdown 编辑")
        self.result_tabs.addTab(self.result_preview, "实时预览")
        self._build_result_toolbar()
        layout.addWidget(self.result_toolbar)
        layout.addWidget(self.result_tabs, 1)

        self.result_count_label = QLabel("结果字数：0")
        self.result_count_label.setObjectName("mutedLabel")
        layout.addWidget(self.result_count_label)
        return panel

    def _build_result_toolbar(self) -> None:
        for label, callback in [
            ("加粗", lambda: self.wrap_selection("**", "**")),
            ("斜体", lambda: self.wrap_selection("*", "*")),
            ("列表", lambda: self.insert_prefix("- ")),
            ("撤销", self.result_editor.undo),
            ("重做", self.result_editor.redo),
            ("导出", self.export_result),
        ]:
            action = QAction(label, self)
            action.triggered.connect(callback)
            self.result_toolbar.addAction(action)

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("文件")
        import_action = QAction("导入文件", self)
        import_action.setShortcut(QKeySequence.Open)
        import_action.triggered.connect(self.choose_file)
        export_action = QAction("导出结果", self)
        export_action.setShortcut(QKeySequence.Save)
        export_action.triggered.connect(self.export_result)
        history_action = QAction("历史记录", self)
        history_action.triggered.connect(self.open_history_dialog)
        exit_action = QAction("退出", self)
        exit_action.triggered.connect(self.close)
        file_menu.addActions([import_action, export_action, history_action, exit_action])

        edit_menu = self.menuBar().addMenu("编辑")
        edit_menu.addAction("撤销", self.result_editor.undo, QKeySequence.Undo)
        edit_menu.addAction("重做", self.result_editor.redo, QKeySequence.Redo)
        edit_menu.addAction("清空输入", self.clear_inputs, "Ctrl+L")

        view_menu = self.menuBar().addMenu("视图")
        self.theme_actions = []
        for key, theme in THEMES.items():
            action = QAction(theme["label"], self, checkable=True)
            action.triggered.connect(lambda checked, selected=key: self.apply_theme(selected))
            self.theme_actions.append(action)
            view_menu.addAction(action)
        view_menu.addAction("字体增大", lambda: self.adjust_font_size(2), QKeySequence.ZoomIn)
        view_menu.addAction("字体减小", lambda: self.adjust_font_size(-2), QKeySequence.ZoomOut)

        settings_menu = self.menuBar().addMenu("设置")
        settings_menu.addAction("API 密钥", self.open_api_key_dialog)

        help_menu = self.menuBar().addMenu("帮助")
        help_menu.addAction("框架说明", self.show_framework_help)
        help_menu.addAction("使用说明", self.open_help_dialog)
        help_menu.addAction("关于", self.show_about)

    def _bind_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.start_optimization)

    def _load_settings(self) -> None:
        self.apply_theme(self.settings.theme)
        self.apply_font_size(self.settings.font_size)

    def _update_counts(self) -> None:
        self.word_count_label.setText(f"原始输入字数：{word_count(self.source_editor.toPlainText())}")
        self.result_count_label.setText(f"结果字数：{word_count(self.result_editor.toPlainText())}")
        self.optimize_button.setEnabled(bool(self.framework_combo.currentData() and self.source_editor.toPlainText().strip()))
        self._sync_preview()

    def _sync_preview(self) -> None:
        text = self.result_editor.toPlainText()
        html = markdown.markdown(text, extensions=["extra", "fenced_code", "tables", "codehilite", "sane_lists"])
        theme = self._theme()
        self.result_preview.setHtml(
            "<html><body style="
            f"\"font-family:'Microsoft YaHei UI';padding:24px;line-height:1.8;font-size:{max(20, self.settings.font_size - 2)}px;"
            f"color:{theme['text']};background:{theme['background']};\">{html}</body></html>"
        )
        self.result_count_label.setText(f"结果字数：{word_count(text)}")

    def _on_framework_changed(self) -> None:
        key = self.framework_combo.currentData()
        self.framework_help.setToolTip(framework_tooltip(key) if key else "选择框架后查看当前框架说明")
        self._update_counts()

    def choose_file(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(self, "导入文本", "", "Text Files (*.txt *.md)")
        if file_path:
            self.import_file(file_path)

    def import_file(self, file_path: str) -> None:
        path = Path(file_path)
        if not path.exists():
            QMessageBox.warning(self, "文件不存在", "选择的文件不存在。")
            return
        if path.stat().st_size > MAX_IMPORT_SIZE:
            QMessageBox.warning(self, "文件过大", "文件大小不能超过 10MB。")
            return
        try:
            self.source_editor.setPlainText(detect_and_read_text(path))
            self.status.showMessage(f"已导入文件：{path.name}", 4000)
        except Exception as exc:
            logging.exception("导入文件失败")
            QMessageBox.critical(self, "导入失败", f"无法读取文件：{exc}")

    def clear_inputs(self) -> None:
        self.source_editor.clear()
        self.status.showMessage("输入已清空。", 2500)
        self._update_counts()

    def wrap_selection(self, prefix: str, suffix: str) -> None:
        cursor = self.result_editor.textCursor()
        cursor.insertText(f"{prefix}{cursor.selectedText()}{suffix}")

    def insert_prefix(self, prefix: str) -> None:
        cursor = self.result_editor.textCursor()
        if not cursor.hasSelection():
            cursor.insertText(prefix)
            return
        text = cursor.selectedText().replace("\u2029", "\n")
        cursor.insertText("\n".join(prefix + line if line else prefix.strip() for line in text.splitlines()))

    def _show_text_dialog(self, title: str, markdown_text: str, width: int = 980, height: int = 760) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        dialog.resize(width, height)
        layout = QVBoxLayout(dialog)
        browser = QTextBrowser()
        browser.setHtml(self._render_dialog_html(markdown_text))
        layout.addWidget(browser)
        close_button = QPushButton("关闭")
        close_button.clicked.connect(dialog.accept)
        layout.addWidget(close_button, alignment=Qt.AlignRight)
        dialog.exec_()

    def show_framework_help(self) -> None:
        framework_key = self.framework_combo.currentData()
        if not framework_key:
            QMessageBox.information(self, "未选择框架", "请先选择一个优化框架。")
            return
        self._show_text_dialog(f"{framework_key} 框架说明", framework_help_markdown(framework_key), 1100, 840)

    def preview_structured_prompt(self) -> None:
        framework_key = self.framework_combo.currentData()
        if not framework_key:
            QMessageBox.information(self, "未选择框架", "请先选择一个优化框架。")
            return
        self._show_text_dialog(f"{framework_key} 框架案例", FRAMEWORKS[framework_key].example, 1000, 760)

    def start_optimization(self) -> None:
        framework_key = self.framework_combo.currentData()
        source_text = self.source_editor.toPlainText().strip()
        if not framework_key:
            QMessageBox.warning(self, "未选择框架", "请选择一个优化框架。")
            return
        if not source_text:
            QMessageBox.warning(self, "缺少输入", "请先输入需要优化的内容。")
            return
        if not self.settings_store.get_api_key():
            QMessageBox.warning(self, "缺少 API 密钥", "请先在“设置 -> API 密钥”中保存 API Key。")
            return

        self.optimize_button.setEnabled(False)
        self.optimize_button.setText("优化中...")
        self.status.showMessage("正在生成优化结果，请稍候...")

        self.current_thread = QThread(self)
        self.current_worker = Worker(self.settings_store.get_api_key(), source_text, framework_key)
        self.current_worker.moveToThread(self.current_thread)
        self.current_thread.started.connect(self.current_worker.run)
        self.current_worker.finished.connect(self._on_optimization_success)
        self.current_worker.failed.connect(self._on_optimization_failed)
        self.current_worker.finished.connect(self.current_thread.quit)
        self.current_worker.failed.connect(self.current_thread.quit)
        self.current_thread.finished.connect(self.current_thread.deleteLater)
        self.current_thread.start()

    def _on_optimization_success(self, payload: dict) -> None:
        self.result_editor.setPlainText(payload.get("content", ""))
        self.result_tabs.setCurrentIndex(0)
        self.optimize_button.setText("开始优化")
        self.optimize_button.setEnabled(True)
        self._update_counts()

        framework_key = self.framework_combo.currentData()
        record = HistoryRecord(
            record_id=make_record_id(),
            framework=framework_key,
            framework_name=FRAMEWORKS[framework_key].name,
            source_text=self.source_editor.toPlainText(),
            structured_input={},
            result_markdown=self.result_editor.toPlainText(),
            used_api=bool(payload.get("used_api", False)),
        )
        self.history_store.save_record(record)
        self._refresh_history_status()
        self.status.showMessage("优化完成，结果已保存到历史记录。", 6000)

    def _on_optimization_failed(self, message: str) -> None:
        self.optimize_button.setText("开始优化")
        self.optimize_button.setEnabled(True)
        self.status.showMessage("优化失败。", 4000)
        QMessageBox.critical(self, "优化失败", message)

    def export_result(self) -> None:
        content = self.result_editor.toPlainText().strip()
        if not content:
            QMessageBox.information(self, "无可导出内容", "请先生成或编辑结果。")
            return
        if QMessageBox.question(self, "确认导出", "确认将当前结果导出为 Markdown 文件吗？") != QMessageBox.Yes:
            return
        file_path, _ = QFileDialog.getSaveFileName(self, "导出结果", str(Path.cwd() / timestamp_filename()), "Markdown Files (*.md)")
        if file_path:
            Path(file_path).write_text(content, encoding="utf-8")
            self.status.showMessage(f"导出完成：{Path(file_path).name}", 4000)

    def export_history_record(self, record: HistoryRecord) -> None:
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "导出历史记录",
            str(Path.cwd() / timestamp_filename(f"{record.framework_name}-历史")),
            "Markdown Files (*.md)",
        )
        if file_path:
            Path(file_path).write_text(record.result_markdown, encoding="utf-8")

    def open_history_dialog(self) -> None:
        records = self.history_store.load_records()
        dialog = HistoryDialog(
            records,
            self.load_history_record,
            self.export_history_record,
            self.delete_history_records,
            render_html=self._render_dialog_html,
            parent=self,
        )
        dialog.exec_()
        self._refresh_history_status()

    def load_history_record(self, record: HistoryRecord) -> None:
        self.source_editor.setPlainText(record.source_text)
        index = self.framework_combo.findData(record.framework)
        if index >= 0:
            self.framework_combo.setCurrentIndex(index)
        self.result_editor.setPlainText(record.result_markdown)
        self.status.showMessage("已从历史记录重新加载内容。", 4000)

    def delete_history_records(self, record_ids) -> int:
        removed = self.history_store.delete_records(record_ids)
        self._refresh_history_status()
        return removed

    def _refresh_history_status(self) -> None:
        total = len(self.history_store.load_records())
        self.status.showMessage(f"历史记录：{total} 条。请先配置并保存 API Key，再开始优化。", 2500)

    def open_api_key_dialog(self) -> None:
        dialog = ApiKeyDialog(self.settings_store.get_api_key(), self)
        if dialog.exec_():
            api_key = dialog.api_key()
            self.settings_store.set_api_key(api_key)
            self.settings.encrypted_api_key = self.settings_store.load().encrypted_api_key
            self.status.showMessage("API 密钥已保存。", 4000)

    def open_help_dialog(self) -> None:
        dialog = HelpDialog(html=self._render_dialog_html(default_help_markdown()), parent=self)
        dialog.exec_()

    def show_about(self) -> None:
        QMessageBox.about(self, "关于", f"{APP_NAME}\n版本：{APP_VERSION}\n\n开发人员：小贴 和 codex")

    def apply_theme(self, theme_key: str) -> None:
        theme = THEMES[theme_key]
        self.settings.theme = theme_key
        self.settings_store.save(self.settings)
        for action in self.theme_actions:
            action.setChecked(action.text() == theme["label"])

        stylesheet = f"""
        QMainWindow, QWidget {{
            background: {theme['background']};
            color: {theme['text']};
            font-family: "Microsoft YaHei UI";
            font-size: {self.settings.font_size}px;
        }}
        QMenuBar, QMenu, QStatusBar {{
            background: {theme['background']};
            color: {theme['text']};
            border: none;
        }}
        QMenuBar::item {{
            background: transparent;
            color: {theme['text']};
            padding: 8px 14px;
            margin: 2px 4px;
            border-radius: 10px;
        }}
        QMenuBar::item:selected {{
            background: {theme['surface']};
            color: {theme['text']};
        }}
        QMenuBar::item:pressed {{
            background: {theme['primary']};
            color: {theme['background']};
        }}
        QMenu {{
            border: 1px solid {theme['border']};
            padding: 8px;
        }}
        QMenu::item {{
            background: transparent;
            color: {theme['text']};
            padding: 10px 18px;
            border-radius: 10px;
            margin: 2px 0;
        }}
        QMenu::item:selected {{
            background: {theme['primary']};
            color: {theme['background']};
        }}
        QMenu::separator {{
            height: 1px;
            background: {theme['border']};
            margin: 6px 8px;
        }}
        QFrame#guideCard {{
            background: {theme['surface']};
            border: 1px solid {theme['border']};
            border-radius: 26px;
        }}
        QFrame#editorCard, QFrame#resultCard {{
            background: {theme['surface']};
            border: 1px solid {theme['border']};
            border-radius: 24px;
        }}
        QTextEdit, QTextBrowser, QComboBox, QListWidget, QTabWidget::pane {{
            background: {theme['background']};
            color: {theme['text']};
            border: 1px solid {theme['border']};
            border-radius: 18px;
            padding: 12px;
        }}
        QPushButton {{
            background: transparent;
            color: {theme['text']};
            border: 1px solid {theme['border']};
            border-radius: 16px;
            padding: 12px 20px;
        }}
        QPushButton:hover {{
            background: {theme['surface']};
        }}
        QPushButton:disabled {{
            color: {theme['muted']};
            border-color: {theme['border']};
        }}
        QToolButton {{
            background: transparent;
            color: {theme['muted']};
            border: 1px solid {theme['border']};
            border-radius: 14px;
            padding: 6px 12px;
        }}
        QToolButton:hover {{
            color: {theme['text']};
            background: {theme['surface']};
        }}
        QLabel#heroTitle {{
            font-size: {self.settings.font_size + 10}px;
            font-weight: 700;
        }}
        QLabel#heroSubtitle, QLabel#mutedLabel {{
            color: {theme['muted']};
        }}
        QLabel#sectionTitle {{
            font-size: {self.settings.font_size + 8}px;
            font-weight: 700;
        }}
        QToolBar {{
            background: transparent;
            border: none;
            spacing: 10px;
        }}
        QToolBar QToolButton {{
            padding: 10px 16px;
            border-radius: 14px;
        }}
        QTabBar::tab {{
            padding: 12px 20px;
            background: transparent;
            border: 1px solid {theme['border']};
            margin-right: 8px;
            border-top-left-radius: 14px;
            border-top-right-radius: 14px;
        }}
        QTabBar::tab:selected {{
            background: {theme['surface']};
            color: {theme['text']};
        }}
        """
        self.setStyleSheet(stylesheet)
        self._sync_preview()

    def apply_font_size(self, size: int) -> None:
        self.settings.font_size = max(20, min(size, 42))
        self.settings_store.save(self.settings)
        font = QFont("Microsoft YaHei UI")
        font.setPointSize(self.settings.font_size)
        QApplication.instance().setFont(font)
        self.apply_theme(self.settings.theme)

    def adjust_font_size(self, delta: int) -> None:
        self.apply_font_size(self.settings.font_size + delta)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.settings_store.save(self.settings)
        super().closeEvent(event)


def run() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    icon_path = app_icon_path()
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    window = MainWindow()
    if icon_path.exists():
        window.setWindowIcon(QIcon(str(icon_path)))
    window.show()
    sys.exit(app.exec_())
