from ai_agent.cli.app import run_cli
from ai_agent.core.conversation import ConversationService


class FakeProvider:
    def generate(self, messages, *, system_instruction, temperature):
        return "پاسخ آزمایشی"


def test_cli_handles_question_and_exit():
    inputs = iter(["سلام", "exit"])
    outputs = []
    service = ConversationService(FakeProvider(), system_instruction="system")

    run_cli(service, input_fn=lambda _: next(inputs), output_fn=outputs.append)

    assert any("پاسخ آزمایشی" in item for item in outputs)
    assert outputs[-1] == "PyAgent: Goodbye!"
