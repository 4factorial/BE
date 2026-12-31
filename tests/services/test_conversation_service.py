from base64 import urlsafe_b64encode
from datetime import datetime
from uuid import uuid4

import pytest

from app.core.clock import KST
from app.models import Conversation
from app.repositories.conversation_repository import ConversationCursor, Owner
from app.services.conversation_service import decode_cursor, encode_cursor, make_title


def test_title_is_question_in_one_line():
    assert make_title("공모전\n 언제까지야?") == "공모전 언제까지야?"
    assert make_title("가" * 50) == "가" * 50


def test_long_title_is_shortened():
    assert make_title("가" * 51) == "가" * 49 + "…"


def test_owner_must_be_exactly_one():
    with pytest.raises(ValueError):
        Owner()
    with pytest.raises(ValueError):
        Owner(visitor_ids=(uuid4(),), user_id=1)


def test_cursor_keeps_exact_position():
    updated_at = datetime(2026, 12, 18, 15, 0, 0, 123456, tzinfo=KST)
    conversation = Conversation(id=uuid4(), updated_at=updated_at)

    cursor = encode_cursor(conversation)

    assert decode_cursor(cursor) == ConversationCursor(updated_at, conversation.id)
    assert cursor.replace("-", "").replace("_", "").isalnum()


@pytest.mark.parametrize(
    "position",
    [
        "",
        "2026-12-18T15:00:00+09:00",
        f"어제|{uuid4()}",
        "2026-12-18T15:00:00+09:00|1",
        f"0001-01-01T00:00:00+09:00|{uuid4()}",
    ],
)
def test_broken_cursor_is_rejected(position):
    with pytest.raises(ValueError, match="커서"):
        decode_cursor(urlsafe_b64encode(position.encode()).decode())
