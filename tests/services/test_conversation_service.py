from uuid import uuid4

import pytest

from app.repositories.conversation_repository import Owner
from app.services.conversation_service import make_title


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
