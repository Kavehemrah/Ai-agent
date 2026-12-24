from ai_agent.core.models import Message
from ai_agent.storage.sessions import SQLiteSessionRepository


def test_session_and_messages_survive_repository_restart(tmp_path):
    database = tmp_path / "sessions.sqlite3"
    repository = SQLiteSessionRepository(database)
    session = repository.create_session()

    repository.append_turn(
        session.id,
        Message("user", "سلام"),
        Message("assistant", "سلام، چطور کمک کنم؟"),
    )

    reopened = SQLiteSessionRepository(database)
    sessions = reopened.list_sessions()
    assert len(sessions) == 1
    assert sessions[0].id == session.id
    assert sessions[0].title == "سلام"
    assert reopened.get_messages(session.id) == (
        Message("user", "سلام"),
        Message("assistant", "سلام، چطور کمک کنم؟"),
    )


def test_turn_is_saved_as_a_complete_pair(tmp_path):
    repository = SQLiteSessionRepository(tmp_path / "sessions.sqlite3")
    session = repository.create_session()

    repository.append_turn(
        session.id,
        Message("user", "question"),
        Message("assistant", "answer"),
    )

    messages = repository.get_messages(session.id)
    assert [message.role for message in messages] == ["user", "assistant"]


def test_sessions_are_isolated_and_ordered(tmp_path):
    repository = SQLiteSessionRepository(tmp_path / "sessions.sqlite3")
    first = repository.create_session("اول")
    second = repository.create_session("دوم")

    repository.append_turn(
        first.id, Message("user", "پرسش اول"), Message("assistant", "پاسخ اول")
    )
    repository.append_turn(
        second.id, Message("user", "پرسش دوم"), Message("assistant", "پاسخ دوم")
    )

    assert [item.id for item in repository.list_sessions()] == [second.id, first.id]
    assert repository.get_messages(first.id) == (
        Message("user", "پرسش اول"),
        Message("assistant", "پاسخ اول"),
    )


def test_deleting_session_cascades_to_messages(tmp_path):
    repository = SQLiteSessionRepository(tmp_path / "sessions.sqlite3")
    session = repository.create_session()
    repository.append_turn(
        session.id, Message("user", "question"), Message("assistant", "answer")
    )

    assert repository.delete_session(session.id) is True
    assert repository.get_messages(session.id) == ()
    assert repository.delete_session(session.id) is False


def test_tool_events_survive_restart_and_are_deleted_with_session(tmp_path):
    from ai_agent.core.tool_models import ToolCall, ToolResult, ToolTrace

    database = tmp_path / "sessions.sqlite3"
    repository = SQLiteSessionRepository(database)
    session = repository.create_session()
    trace = ToolTrace(
        ToolCall("call-1", "search_project_text", {"query": "needle"}),
        ToolResult("call-1", "search_project_text", "found in app.py", False),
        elapsed_ms=17,
    )

    repository.append_tool_event(session.id, trace)

    reopened = SQLiteSessionRepository(database)
    events = reopened.get_tool_events(session.id)
    assert len(events) == 1
    assert events[0].call_id == "call-1"
    assert events[0].tool_name == "search_project_text"
    assert events[0].arguments_json == '{"query": "needle"}'
    assert events[0].result_content == "found in app.py"
    assert events[0].is_error is False
    assert events[0].elapsed_ms == 17

    assert reopened.delete_session(session.id) is True
    assert reopened.get_tool_events(session.id) == ()


def test_tool_event_output_is_bounded(tmp_path):
    from ai_agent.core.tool_models import ToolCall, ToolResult, ToolTrace

    repository = SQLiteSessionRepository(tmp_path / "sessions.sqlite3")
    session = repository.create_session()
    trace = ToolTrace(
        ToolCall("call-large", "read_project_file", {"path": "large.py"}),
        ToolResult("call-large", "read_project_file", "x" * 5000),
    )

    repository.append_tool_event(session.id, trace)

    event = repository.get_tool_events(session.id)[0]
    assert len(event.result_content) < 4100
    assert event.result_content.endswith("… [truncated]")


def test_schema_v1_database_migrates_without_losing_messages(tmp_path):
    import sqlite3

    database = tmp_path / "legacy.sqlite3"
    session_id = "legacy-session"
    with sqlite3.connect(database) as connection:
        connection.executescript(
            """
            CREATE TABLE sessions (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                sequence INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(session_id, sequence)
            );
            PRAGMA user_version = 1;
            """
        )
        connection.execute(
            "INSERT INTO sessions VALUES (?, ?, ?, ?)",
            (session_id, "قدیمی", "2026-01-01", "2026-01-01"),
        )
        connection.execute(
            "INSERT INTO messages (session_id, sequence, role, content, created_at) "
            "VALUES (?, 1, 'user', 'پیام قبلی', '2026-01-01')",
            (session_id,),
        )

    repository = SQLiteSessionRepository(database)

    assert repository.get_messages(session_id) == (Message("user", "پیام قبلی"),)
    assert repository.get_tool_events(session_id) == ()
    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 2



def test_tool_event_redacts_sensitive_argument_keys_and_values(tmp_path):
    import json

    from ai_agent.core.tool_models import ToolCall, ToolResult, ToolTrace

    repository = SQLiteSessionRepository(tmp_path / "sessions.sqlite3")
    session = repository.create_session()
    trace = ToolTrace(
        ToolCall(
            "call-secret",
            "search_project_text",
            {
                "query": "safe query",
                "api_key": "AIza-example-secret",
                "nested": {"password": "do-not-store"},
            },
        ),
        ToolResult(
            "call-secret",
            "search_project_text",
            "authorization=Bearer abc123 and token=plain-secret",
        ),
    )

    repository.append_tool_event(session.id, trace)
    event = repository.get_tool_events(session.id)[0]
    arguments = json.loads(event.arguments_json)

    assert arguments["query"] == "safe query"
    assert arguments["api_key"] == "[REDACTED]"
    assert arguments["nested"]["password"] == "[REDACTED]"
    assert "abc123" not in event.result_content
    assert "plain-secret" not in event.result_content


def test_tool_event_redacts_secret_assignments_and_url_query_tokens(tmp_path):
    from ai_agent.core.tool_models import ToolCall, ToolResult, ToolTrace

    repository = SQLiteSessionRepository(tmp_path / "sessions.sqlite3")
    session = repository.create_session()
    trace = ToolTrace(
        ToolCall("call-output-secret", "read_project_file", {"path": "app.py"}),
        ToolResult(
            "call-output-secret",
            "read_project_file",
            "password='hidden' https://example.test/?access_token=hidden-token "
            "GEMINI_API_KEY=AIza-hidden-value AWS_SECRET_ACCESS_KEY=aws-hidden-value",
        ),
    )

    repository.append_tool_event(session.id, trace)
    event = repository.get_tool_events(session.id)[0]

    assert "hidden" not in event.result_content
    assert "hidden-token" not in event.result_content
    assert "AIza-hidden-value" not in event.result_content
    assert "aws-hidden-value" not in event.result_content
    assert "[REDACTED]" in event.result_content
