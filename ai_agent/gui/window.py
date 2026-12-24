"""Clean Persian, right-to-left PySide6 chat window."""

from __future__ import annotations

import difflib
import html
import json
import re
from pathlib import Path

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTextBrowser,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ai_agent.core.conversation import ConversationService
from ai_agent.core.models import Message
from ai_agent.gui.worker import ApprovalPrompt, ChatWorker
from ai_agent.project import ProjectWorkspace, ProjectWorkspaceError
from ai_agent.providers.base import ModelProvider
from ai_agent.security import ApprovalGate
from ai_agent.storage.sessions import SQLiteSessionRepository
from ai_agent.tools import create_workspace_registry


class MainWindow(QMainWindow):
    def __init__(
        self,
        provider: ModelProvider,
        repository: SQLiteSessionRepository,
        *,
        system_instruction: str,
        model_name: str,
    ) -> None:
        super().__init__()
        self.provider = provider
        self.repository = repository
        self.system_instruction = system_instruction
        self.model_name = model_name
        self.current_session_id: str | None = None
        self.service: ConversationService | None = None
        self.worker: ChatWorker | None = None
        self.pending_prompt = ""
        self.workspace: ProjectWorkspace | None = None

        self.setWindowTitle("PyAgent")
        self.setMinimumSize(900, 620)
        self.resize(1180, 760)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setFont(QFont("Segoe UI", 10))
        self._build_ui()
        self._refresh_sessions()

        sessions = self.repository.list_sessions()
        if sessions:
            self._select_session(sessions[0].id)
        else:
            self._new_session()

    def _build_ui(self) -> None:
        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(14, 14, 14, 14)
        root_layout.setSpacing(12)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(260)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(14, 16, 14, 14)
        side_layout.setSpacing(12)

        brand = QLabel("PyAgent")
        brand.setObjectName("brand")
        subtitle = QLabel("دستیار برنامه‌نویسی پایتون")
        subtitle.setObjectName("muted")
        side_layout.addWidget(brand)
        side_layout.addWidget(subtitle)

        self.project_button = QPushButton("انتخاب پوشه پروژه")
        self.project_button.setObjectName("secondaryButton")
        self.project_button.clicked.connect(self._choose_project)
        side_layout.addWidget(self.project_button)

        self.project_label = QLabel("پروژه‌ای انتخاب نشده")
        self.project_label.setObjectName("muted")
        self.project_label.setWordWrap(True)
        side_layout.addWidget(self.project_label)

        self.project_tree = QTreeWidget()
        self.project_tree.setObjectName("projectTree")
        self.project_tree.setHeaderHidden(True)
        self.project_tree.setMinimumHeight(140)
        self.project_tree.setMaximumHeight(220)
        self.project_tree.itemDoubleClicked.connect(
            self._on_project_item_double_clicked
        )
        side_layout.addWidget(self.project_tree)

        self.new_chat_button = QPushButton("＋  گفتگوی جدید")
        self.new_chat_button.setObjectName("primaryButton")
        self.new_chat_button.clicked.connect(self._new_session)
        side_layout.addWidget(self.new_chat_button)

        history_label = QLabel("گفتگوهای قبلی")
        history_label.setObjectName("sectionLabel")
        side_layout.addWidget(history_label)

        self.session_list = QListWidget()
        self.session_list.setObjectName("sessionList")
        self.session_list.currentItemChanged.connect(self._on_session_changed)
        side_layout.addWidget(self.session_list, 1)

        side_footer = QLabel("مدل فعال\n" + self.model_name)
        side_footer.setObjectName("muted")
        side_footer.setWordWrap(True)
        side_layout.addWidget(side_footer)

        content = QFrame()
        content.setObjectName("content")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(18, 14, 18, 14)
        content_layout.setSpacing(12)

        header = QHBoxLayout()
        heading_box = QVBoxLayout()
        self.chat_title = QLabel("گفتگوی جدید")
        self.chat_title.setObjectName("chatTitle")
        self.status_label = QLabel("آماده پاسخ‌گویی")
        self.status_label.setObjectName("muted")
        heading_box.addWidget(self.chat_title)
        heading_box.addWidget(self.status_label)
        header.addLayout(heading_box)
        header.addStretch(1)
        self.model_badge = QLabel(self.model_name)
        self.model_badge.setObjectName("modelBadge")
        header.addWidget(self.model_badge)
        content_layout.addLayout(header)

        self.transcript = QTextBrowser()
        self.transcript.setObjectName("transcript")
        self.transcript.setOpenExternalLinks(False)
        self.transcript.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        content_layout.addWidget(self.transcript, 1)

        self.activity_panel = QFrame()
        self.activity_panel.setObjectName("activityPanel")
        activity_layout = QVBoxLayout(self.activity_panel)
        activity_layout.setContentsMargins(10, 7, 10, 7)
        activity_layout.setSpacing(5)
        activity_heading = QLabel("فعالیت ابزارها")
        activity_heading.setObjectName("sectionLabel")
        activity_layout.addWidget(activity_heading)
        self.activity_list = QListWidget()
        self.activity_list.setObjectName("activityList")
        self.activity_list.setMaximumHeight(105)
        activity_layout.addWidget(self.activity_list)
        self.activity_panel.setVisible(False)
        content_layout.addWidget(self.activity_panel)

        composer = QFrame()
        composer.setObjectName("composer")
        composer_layout = QVBoxLayout(composer)
        composer_layout.setContentsMargins(12, 10, 12, 10)
        composer_layout.setSpacing(8)

        self.input = QTextEdit()
        self.input.setObjectName("messageInput")
        self.input.setPlaceholderText(
            "پیامت را بنویس...  (برای ارسال از Ctrl + Enter استفاده کن)"
        )
        self.input.setFixedHeight(104)
        self.input.installEventFilter(self)
        composer_layout.addWidget(self.input)

        actions = QHBoxLayout()
        hint = QLabel("Enter برای خط جدید  •  Ctrl + Enter برای ارسال")
        hint.setObjectName("muted")
        actions.addWidget(hint)
        actions.addStretch(1)
        self.send_button = QPushButton("ارسال  ↑")
        self.send_button.setObjectName("primaryButton")
        self.send_button.setFixedWidth(112)
        self.send_button.clicked.connect(self._send_message)
        actions.addWidget(self.send_button)
        composer_layout.addLayout(actions)
        content_layout.addWidget(composer)

        root_layout.addWidget(sidebar)
        root_layout.addWidget(content, 1)
        self.setCentralWidget(root)
        self.setStyleSheet(self._stylesheet())

    @staticmethod
    def _stylesheet() -> str:
        return """
        QMainWindow, QWidget { background: #101820; color: #e7edf3; }
        #sidebar, #content { background: #17232e; border: 1px solid #263746;
                            border-radius: 14px; }
        #brand { font-size: 23px; font-weight: 700; color: #f2f7fb; }
        #chatTitle { font-size: 17px; font-weight: 600; }
        #muted { color: #91a2b2; font-size: 10px; }
        #sectionLabel { color: #b7c5d1; font-weight: 600; padding-top: 8px; }
        #secondaryButton { background: #263d4c; color: #dce8ef; border: 1px solid #385263;
                           border-radius: 8px; padding: 8px 10px; }
        #secondaryButton:hover { background: #304b5c; }
        #sessionList, #projectTree { background: transparent; border: 0; outline: 0; }
        #projectTree::item { padding: 6px; border-radius: 6px; color: #c5d1dc; }
        #projectTree::item:selected { background: #263d4c; color: white; }
        #primaryButton { background: #1d9b86; color: white; border: 0;
                         border-radius: 8px; padding: 10px 14px; font-weight: 600; }
        #primaryButton:hover { background: #24ad96; }
        #primaryButton:disabled { background: #49645f; color: #a9bbb7; }
        #sessionList { background: transparent; border: 0; outline: 0; }
        #sessionList::item { padding: 12px 10px; margin: 2px 0;
                             border-radius: 7px; color: #c5d1dc; }
        #sessionList::item:selected { background: #263d4c; color: white; }
        #sessionList::item:hover { background: #203441; }
        #modelBadge { background: #203b42; color: #70d4c1; padding: 7px 10px;
                      border-radius: 8px; }
        #transcript { background: #111c25; border: 1px solid #263746;
                      border-radius: 10px; padding: 12px; }
        #activityPanel { background: #14232c; border: 1px solid #2b4652;
                         border-radius: 9px; }
        #activityList { background: transparent; border: 0; color: #b9d5d0;
                        font-size: 10px; }
        #activityList::item { padding: 4px 6px; }
        #composer { background: #1b2a36; border: 1px solid #2b3d4c;
                    border-radius: 10px; }
        #messageInput { background: #111c25; border: 1px solid #304554;
                        border-radius: 8px; padding: 9px; color: #edf3f7; }
        #messageInput:focus { border: 1px solid #1d9b86; }
        """

    def eventFilter(self, watched, event):  # noqa: N802 - Qt API naming
        if watched is self.input and event.type() == QEvent.Type.KeyPress:
            if (
                event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and event.modifiers() & Qt.KeyboardModifier.ControlModifier
            ):
                self._send_message()
                return True
        return super().eventFilter(watched, event)

    def _choose_project(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        selected = QFileDialog.getExistingDirectory(
            self, "انتخاب پوشه پروژه", str(Path.home())
        )
        if not selected:
            return
        try:
            workspace = ProjectWorkspace(selected)
            entries = workspace.tree()
        except (ProjectWorkspaceError, OSError) as error:
            QMessageBox.warning(self, "خطا در انتخاب پروژه", str(error))
            return

        self.workspace = workspace
        self.project_label.setText(str(workspace.root))
        self.project_label.setToolTip(str(workspace.root))
        self._populate_project_tree(entries)
        file_count = sum(entry.kind == "file" for entry in entries)
        self.status_label.setText(f"پروژه بارگذاری شد؛ {file_count} فایل")

    def _populate_project_tree(self, entries) -> None:
        self.project_tree.clear()
        nodes: dict[str, QTreeWidgetItem] = {}
        ordered = sorted(
            entries,
            key=lambda entry: (entry.path.count("/"), entry.path.casefold()),
        )
        for entry in ordered:
            parts = entry.path.split("/")
            parent = nodes.get("/".join(parts[:-1]))
            item = QTreeWidgetItem([parts[-1]])
            item.setData(0, Qt.ItemDataRole.UserRole, entry.path)
            item.setData(0, Qt.ItemDataRole.UserRole + 1, entry.kind)
            if entry.kind == "file":
                item.setToolTip(0, f"{entry.path} — {entry.size_bytes} bytes")
            if parent is None:
                self.project_tree.addTopLevelItem(item)
            else:
                parent.addChild(item)
            nodes[entry.path] = item
        self.project_tree.expandToDepth(1)

    def _on_project_item_double_clicked(
        self, item: QTreeWidgetItem, column: int
    ) -> None:
        if self.workspace is None:
            return
        if item.data(0, Qt.ItemDataRole.UserRole + 1) != "file":
            item.setExpanded(not item.isExpanded())
            return
        path = item.data(0, Qt.ItemDataRole.UserRole)
        try:
            content = self.workspace.read_file(path)
        except ProjectWorkspaceError as error:
            QMessageBox.warning(self, "امکان خواندن فایل نیست", str(error))
            return
        suffix = Path(path).suffix.lstrip(".") or "text"
        context = (
            f"\n\nلطفاً فایل زیر از پروژه را بررسی کن: {path}\n"
            f"```{suffix}\n{content}\n```\n"
        )
        self.input.insertPlainText(context)
        self.input.setFocus()
        self.status_label.setText(
            f"محتوای {path} به پیام اضافه شد؛ برای ارسال تأیید کن"
        )

    def _new_session(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        session = self.repository.create_session()
        self._refresh_sessions(select_id=session.id)

    def _refresh_sessions(self, *, select_id: str | None = None) -> None:
        self.session_list.blockSignals(True)
        self.session_list.clear()
        selected_item = None
        for session in self.repository.list_sessions():
            item = QListWidgetItem(session.title)
            item.setData(Qt.ItemDataRole.UserRole, session.id)
            item.setToolTip(session.title)
            self.session_list.addItem(item)
            if session.id == (select_id or self.current_session_id):
                selected_item = item
        if selected_item is not None:
            self.session_list.setCurrentItem(selected_item)
        self.session_list.blockSignals(False)
        if selected_item is not None:
            self._select_session(
                selected_item.data(Qt.ItemDataRole.UserRole), refresh=False
            )

    def _on_session_changed(
        self, current: QListWidgetItem | None, previous: QListWidgetItem | None
    ) -> None:
        if current is None:
            return
        session_id = current.data(Qt.ItemDataRole.UserRole)
        if session_id and session_id != self.current_session_id:
            self._select_session(session_id)

    def _select_session(self, session_id: str, *, refresh: bool = True) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        self.current_session_id = session_id
        self.service = ConversationService(
            self.provider,
            system_instruction=self.system_instruction,
            temperature=0.2,
            initial_history=self.repository.get_messages(session_id),
            persist_turn=lambda user, assistant: self.repository.append_turn(
                session_id, user, assistant
            ),
        )
        session = next(
            (item for item in self.repository.list_sessions() if item.id == session_id),
            None,
        )
        self.chat_title.setText(session.title if session else "گفتگوی جدید")
        self._render_messages(self.service.history)
        self.activity_list.clear()
        for event in self.repository.get_tool_events(session_id):
            self._add_activity_item(
                tool_name=event.tool_name,
                arguments=event.arguments_json,
                result_content=event.result_content,
                is_error=event.is_error,
                elapsed_ms=event.elapsed_ms,
            )
        self.activity_panel.setVisible(self.activity_list.count() > 0)
        if refresh:
            self._refresh_sessions(select_id=session_id)
        self.status_label.setText("آماده پاسخ‌گویی")

    def _render_messages(self, messages: tuple[Message, ...]) -> None:
        blocks = []
        for message in messages:
            is_user = message.role == "user"
            label = "شما" if is_user else "PyAgent"
            background = "#214b52" if is_user else "#243341"
            alignment = "right" if is_user else "left"
            body = self._format_message(message.content)
            blocks.append(
                f'<div dir="rtl" style="text-align:{alignment}; margin:14px 4px;">'
                f'<div style="color:#9db1c1; font-size:10pt; margin-bottom:5px;">'
                f'{label}</div><div style="display:inline-block; max-width:88%; '
                f'background:{background}; border-radius:10px; padding:12px 15px; '
                f'color:#edf3f7; line-height:1.7;">{body}</div></div>'
            )
        self.transcript.setHtml(
            '<html><body style="background:#111c25; color:#edf3f7; '
            'font-family:Segoe UI,Tahoma; font-size:10pt;">'
            + "".join(blocks)
            + "</body></html>"
        )
        cursor = self.transcript.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.transcript.setTextCursor(cursor)

    @staticmethod
    def _format_message(content: str) -> str:
        parts = re.split(r"```(.*?)\n(.*?)```", content, flags=re.DOTALL)
        if len(parts) == 1:
            return html.escape(content).replace("\n", "<br>")
        rendered = []
        for index, part in enumerate(parts):
            if index % 3 == 0:
                rendered.append(html.escape(part).replace("\n", "<br>"))
            elif index % 3 == 2:
                rendered.append(
                    '<pre dir="ltr" style="text-align:left; white-space:pre-wrap; '
                    'background:#101820; color:#b9e3d8; padding:10px; '
                    'border-radius:7px;">'
                    + html.escape(part)
                    + "</pre>"
                )
        return "".join(rendered)

    def _send_message(self) -> None:
        prompt = self.input.toPlainText().strip()
        if not prompt or self.service is None:
            return
        self.pending_prompt = prompt
        self.input.clear()
        self._render_messages((*self.service.history, Message("user", prompt)))
        self.input.setEnabled(False)
        self.send_button.setEnabled(False)
        self.new_chat_button.setEnabled(False)
        self.session_list.setEnabled(False)
        self.project_button.setEnabled(False)
        self.project_tree.setEnabled(False)
        self.status_label.setText("در حال دریافت پاسخ...")
        session_id = self.current_session_id
        self.worker = ChatWorker(
            self.service,
            prompt,
            tool_event_callback=(
                lambda trace: self.repository.append_tool_event(session_id, trace)
            ),
        )
        self.service.set_tool_registry(
            create_workspace_registry(
                self.workspace,
                approval_gate=ApprovalGate(self.worker.request_approval),
            )
            if self.workspace is not None
            else None
        )
        self.activity_list.clear()
        self.activity_panel.setVisible(False)
        self.worker.tool_activity.connect(self._on_tool_activity)
        self.worker.approval_requested.connect(self._on_approval_requested)
        self.worker.succeeded.connect(self._on_response)
        self.worker.failed.connect(self._on_error)
        self.worker.finished.connect(self._on_worker_finished)
        self.worker.start()

    def _add_activity_item(
        self,
        *,
        tool_name: str,
        arguments: str,
        result_content: str,
        is_error: bool,
        elapsed_ms: int,
    ) -> None:
        state = "خطا" if is_error else "موفق"
        item = QListWidgetItem(
            f"{state}  {tool_name}({arguments}) — {elapsed_ms} ms"
        )
        item.setToolTip(
            f"ابزار: {tool_name}\n"
            f"ورودی‌ها: {arguments}\n"
            f"مدت اجرا: {elapsed_ms} ms\n"
            f"نتیجه:\n{result_content[:4000]}"
        )
        self.activity_list.addItem(item)
        self.activity_list.scrollToBottom()

    def _on_approval_requested(self, prompt: ApprovalPrompt) -> None:
        """Show complete operation details in a scrollable dialog; default to deny."""
        request = prompt.request
        try:
            arguments = json.loads(request.arguments_json)
        except (TypeError, ValueError):
            arguments = {}
        if not isinstance(arguments, dict):
            arguments = {}

        dialog = QDialog(self)
        dialog.setWindowTitle("تأیید عملیات")
        dialog.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        dialog.resize(760, 620)
        layout = QVBoxLayout(dialog)
        approval_blocked = False

        if request.tool_name == "edit_project_file":
            path = str(arguments.get("path", "نامشخص"))
            snapshot_id = str(arguments.get("snapshot_id", ""))
            proposed = str(arguments.get("content", ""))
            try:
                if self.workspace is None:
                    raise ProjectWorkspaceError("No project workspace is selected.")
                original = self.workspace.snapshot_content(snapshot_id, path)
                snapshot_error = ""
            except ProjectWorkspaceError as error:
                original = ""
                snapshot_error = str(error)
                approval_blocked = True
            diff_lines = difflib.unified_diff(
                original.splitlines(),
                proposed.splitlines(),
                fromfile=f"a/{path}",
                tofile=f"b/{path}",
                lineterm="",
            )
            diff_text = "\n".join(diff_lines) or "تغییری برای نمایش وجود ندارد."
            heading = QLabel("ایجنت پیشنهاد ویرایش فایل زیر را دارد؛ تغییرات را بررسی کن:")
            detail = f"مسیر فایل: {path}\n\nDiff پیشنهادی:\n{diff_text}"
            if snapshot_error:
                detail = f"خطا در بازیابی نسخه مبنا: {snapshot_error}\n\n{detail}"
        elif request.tool_name == "write_project_file":
            path = arguments.get("path", "نامشخص")
            heading = QLabel("ایجنت درخواست ایجاد یا جایگزینی فایل زیر را دارد:")
            detail = (
                f"مسیر فایل: {path}\n\n"
                "محتوای کامل پیشنهادی (قابل پیمایش):\n"
                + str(arguments.get("content", ""))
            )
        else:
            heading = QLabel(
                f"ایجنت درخواست اجرای عملیات محافظت‌شده «{request.tool_name}» را دارد."
            )
            detail = (
                "آرگومان‌های دقیق و اعتبارسنجی‌شده:\n"
                + request.arguments_json
            )

        heading.setWordWrap(True)
        layout.addWidget(heading)
        metadata = QLabel(f"شناسه درخواست: {request.request_id}")
        metadata.setObjectName("approvalRequestId")
        layout.addWidget(metadata)

        details = QTextEdit()
        details.setObjectName("approvalDetails")
        details.setReadOnly(True)
        details.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        details.setPlainText(detail)
        layout.addWidget(details, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Yes
            | QDialogButtonBox.StandardButton.No
        )
        approve_button = buttons.button(QDialogButtonBox.StandardButton.Yes)
        deny_button = buttons.button(QDialogButtonBox.StandardButton.No)
        approve_button.setText("تأیید و اجرا")
        approve_button.setEnabled(not approval_blocked)
        deny_button.setText("رد درخواست")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        deny_button.setDefault(True)
        layout.addWidget(buttons)

        decision = dialog.exec() == QDialog.DialogCode.Accepted
        prompt.resolve(decision)

    def _on_tool_activity(self, trace) -> None:
        arguments = json.dumps(
            trace.call.arguments, ensure_ascii=False, sort_keys=True, default=str
        )
        self._add_activity_item(
            tool_name=trace.call.name,
            arguments=arguments,
            result_content=trace.result.content,
            is_error=trace.result.is_error,
            elapsed_ms=trace.elapsed_ms,
        )
        self.activity_panel.setVisible(True)
        state = "خطا" if trace.result.is_error else "موفق"
        self.status_label.setText(f"اجرای ابزار: {trace.call.name} — {state}")

    def _on_response(self, answer: str) -> None:
        if self.service is not None:
            self._render_messages(self.service.history)
        self.pending_prompt = ""
        self.status_label.setText("پاسخ دریافت شد")

    def _on_error(self, error: str) -> None:
        if self.service is not None:
            self._render_messages(self.service.history)
        self.input.setPlainText(self.pending_prompt)
        self.pending_prompt = ""
        self.status_label.setText("دریافت پاسخ ناموفق بود")
        QMessageBox.warning(self, "خطا در پاسخ‌گویی", error)

    def _on_worker_finished(self) -> None:
        self.input.setEnabled(True)
        self.send_button.setEnabled(True)
        self.new_chat_button.setEnabled(True)
        self.session_list.setEnabled(True)
        self.project_button.setEnabled(True)
        self.project_tree.setEnabled(True)
        self.input.setFocus()
        self._refresh_sessions(select_id=self.current_session_id)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API naming
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(
                self,
                "درخواست در حال اجراست",
                "تا پایان دریافت پاسخ، پنجره را نبندید.",
            )
            event.ignore()
            return
        event.accept()
