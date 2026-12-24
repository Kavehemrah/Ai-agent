"""Provider-neutral conversational service with optional tool execution."""

from collections.abc import Callable, Sequence
from threading import Event
from time import perf_counter

from ai_agent.core.errors import AgentError, ConversationCancelled
from ai_agent.core.models import Message
from ai_agent.core.retry import RetryPolicy
from ai_agent.core.tool_models import REQUIRE_TOOL_CALL_MARKER, ToolTrace
from ai_agent.providers.base import ModelProvider
from ai_agent.tools.registry import ToolRegistry


def _requires_tool_call(question: str) -> bool:
    """Recognize explicit file-operation commands that must invoke a tool."""
    normalized = " ".join(question.casefold().split())
    instructional_prefixes = ("چطور ", "چگونه ", "به چه صورت ", "روش ")
    if normalized.startswith(instructional_prefixes) and any(
        ending in normalized for ending in (" کنم", " انجام بدم", " انجام دهم")
    ):
        return False
    if any(
        phrase in normalized
        for phrase in ("توضیح بده چطور", "توضیح بده چگونه", "شرح بده چطور", "شرح بده چگونه")
    ):
        return False

    commands = (
        "تغییرات را اعمال کن",
        "تغییرات رو اعمال کن",
        "تغییر را اعمال کن",
        "تغییر رو اعمال کن",
        "ویرایش کن",
        "ویرایشش کن",
        "فایل را تغییر بده",
        "فایل رو تغییر بده",
        "فایل را اصلاح کن",
        "فایل رو اصلاح کن",
        "فایل را ذخیره کن",
        "فایل رو ذخیره کن",
        "فایل جدید ایجاد کن",
        "فایل را ایجاد کن",
        "ذخیره کن",
        "apply the changes",
        "apply changes",
        "edit the file",
        "modify the file",
        "write the file",
        "create the file",
    )
    return any(command in normalized for command in commands)


class ConversationService:
    def __init__(
        self,
        provider: ModelProvider,
        *,
        system_instruction: str,
        temperature: float = 0.2,
        max_history_messages: int = 40,
        retry_policy: RetryPolicy | None = None,
        cancellation_event: Event | None = None,
        initial_history: Sequence[Message] = (),
        persist_turn: Callable[[Message, Message], None] | None = None,
        tool_registry: ToolRegistry | None = None,
        max_tool_rounds: int = 5,
        max_tool_calls: int = 12,
        tool_event_callback: Callable[[ToolTrace], None] | None = None,
    ) -> None:
        if max_history_messages < 2:
            raise ValueError("max_history_messages must be at least 2.")
        if max_tool_rounds <= 0 or max_tool_calls <= 0:
            raise ValueError("Tool budgets must be positive.")
        self.provider = provider
        self.system_instruction = system_instruction
        self.temperature = temperature
        self.max_history_messages = max_history_messages - (max_history_messages % 2)
        self.retry_policy = retry_policy or RetryPolicy()
        self.cancellation_event = cancellation_event or Event()
        self.persist_turn = persist_turn
        self.tool_registry = tool_registry
        self.max_tool_rounds = max_tool_rounds
        self.max_tool_calls = max_tool_calls
        self.tool_event_callback = tool_event_callback
        self._history = list(initial_history)[-self.max_history_messages :]
        if len(self._history) % 2:
            raise ValueError("Initial history must contain complete user/assistant turns.")
        for index, message in enumerate(self._history):
            expected_role = "user" if index % 2 == 0 else "assistant"
            if message.role != expected_role:
                raise ValueError("Initial history must alternate user and assistant messages.")

    @property
    def history(self) -> tuple[Message, ...]:
        return tuple(self._history)

    def set_tool_event_callback(
        self, callback: Callable[[ToolTrace], None] | None
    ) -> None:
        """Set an observer for completed tool executions."""
        self.tool_event_callback = callback

    def set_tool_registry(self, registry: ToolRegistry | None) -> None:
        """Set the tools available to the next request (for the selected project)."""
        self.tool_registry = registry

    def _check_cancelled(self) -> None:
        if self.cancellation_event.is_set():
            raise ConversationCancelled("Conversation was cancelled.")

    def _ask_with_tools(
        self, request_messages: list[Message], *, require_tool_call: bool = False
    ) -> str:
        registry = self.tool_registry
        if registry is None:
            raise AgentError("Tool registry is not configured.")
        generate_turn = getattr(self.provider, "generate_turn", None)
        if not callable(generate_turn):
            raise AgentError("The configured model provider does not support tools.")

        trace: list[ToolTrace] = []
        total_calls = 0
        available_tools = ", ".join(item.name for item in registry.definitions)
        system_instruction = (
            self.system_instruction
            + "\n\nدر این گفتگو به ابزارهای زیر برای پروژه انتخاب‌شده دسترسی داری: "
            + available_tools
            + ".\n"
            "برای بررسی فایل‌ها، در صورت نیاز از list_project_files، "
            "read_project_file و search_project_text استفاده کن. "
            "اگر کاربر صریحاً درخواست ایجاد یا ویرایش فایل در پروژه را دارد، "
            "در همان نوبت ابزار مربوط را فراخوانی کن؛ برای این کار از کاربر "
            "تأیید جداگانه در متن چت نخواه. ابتدا نسخه فعلی فایل را با "
            "read_project_file بخوان؛ سپس تغییر موردنیاز را آماده کن و برای "
            "ویرایش فایل موجود، edit_project_file را با path، original_content "
            "دقیقِ خوانده‌شده و content کاملِ پیشنهادی فراخوانی کن. برای فایل "
            "جدید از write_project_file استفاده کن.\n"
            "تأیید نهایی فقط از طریق دیالوگ واقعی ابزار انجام می‌شود. اگر کاربر "
            "پس از پیشنهاد ویرایش گفت «تأیید»، «بله» یا معادل آن، فوراً ابزار "
            "مربوط را فراخوانی کن؛ هرگز به‌جای فراخوانی ابزار، متنی مثل "
            "«در حال فراخوانی ابزار» یا «لطفاً تأیید نهایی کنید» تولید نکن. "
            "هرگز تغییر فایل را با متن پاسخ یا بدون ابزار اعمال‌شده تلقی نکن. "
            "تا زمانی که ابزار موفق نشده، ادعا نکن تغییری اعمال شده است. "
            "اگر کاربر فقط کد را در گفتگو مطرح کرده و درخواست تغییر فایل پروژه "
            "را نداده، کد پیشنهادی را در پاسخ توضیح بده و فایل را تغییر نده. "
            "مسیرها باید نسبی به ریشه پروژه باشند و فقط از ابزارهای در دسترس "
            "استفاده کن."
        )
        mutation_attempted = False
        mutating_tools = {"edit_project_file", "write_project_file"}
        read_only_tools = {
            "list_project_files",
            "read_project_file",
            "search_project_text",
        }

        for _round in range(self.max_tool_rounds):
            self._check_cancelled()
            must_call_tool = require_tool_call and not mutation_attempted
            turn_instruction = (
                f"{system_instruction}\n{REQUIRE_TOOL_CALL_MARKER}"
                if must_call_tool
                else system_instruction
            )
            declarations = registry.provider_declarations()
            if must_call_tool and total_calls == 0:
                declarations = [
                    item for item in declarations
                    if item["name"] in read_only_tools
                ]
            turn = self.retry_policy.run(
                lambda: generate_turn(
                    request_messages,
                    system_instruction=turn_instruction,
                    temperature=self.temperature,
                    tool_declarations=declarations,
                    tool_trace=tuple(trace),
                )
            )
            if not turn.tool_calls:
                if must_call_tool:
                    raise AgentError(
                        "درخواست شما نیازمند اجرای ابزار است، اما مدل ابزار را "
                        "فراخوانی نکرد؛ هیچ تغییری در فایل انجام نشد."
                    )
                if not turn.text.strip():
                    raise AgentError("مدل پاسخ متنی یا فراخوانی ابزار برنگرداند.")
                return turn.text

            for call in turn.tool_calls:
                self._check_cancelled()
                total_calls += 1
                if call.name in mutating_tools:
                    mutation_attempted = True
                if total_calls > self.max_tool_calls:
                    raise AgentError("حداکثر تعداد فراخوانی ابزار در این پیام تمام شد.")
                started_at = perf_counter()
                result = registry.execute(call)
                elapsed_ms = round((perf_counter() - started_at) * 1000)
                tool_trace = ToolTrace(
                    call, result, turn.provider_state, elapsed_ms
                )
                trace.append(tool_trace)
                if self.tool_event_callback is not None:
                    self.tool_event_callback(tool_trace)

        raise AgentError("حداکثر تعداد مراحل استفاده از ابزار تمام شد.")

    def ask(self, question: str) -> str:
        self._check_cancelled()
        user_message = Message(role="user", content=question)
        request_messages = [*self._history, user_message]
        if self.tool_registry is None:
            answer = self.retry_policy.run(
                lambda: self.provider.generate(
                    request_messages,
                    system_instruction=self.system_instruction,
                    temperature=self.temperature,
                )
            )
        else:
            answer = self._ask_with_tools(
                request_messages,
                require_tool_call=_requires_tool_call(question),
            )
        if not answer or not answer.strip():
            raise ValueError("Provider returned an empty response.")
        assistant_message = Message(role="assistant", content=answer)
        if self.persist_turn is not None:
            self.persist_turn(user_message, assistant_message)
        self._history.extend((user_message, assistant_message))
        if len(self._history) > self.max_history_messages:
            self._history = self._history[-self.max_history_messages :]
        return answer
