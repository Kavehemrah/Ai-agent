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
