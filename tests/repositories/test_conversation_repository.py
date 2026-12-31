from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from app.core.clock import KST
from app.models import ChatTurn, Conversation, User
from app.repositories.conversation_repository import (
    ConversationCursor,
    ConversationRepository,
    Owner,
)
from app.services.cleanup_service import CleanupService

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 18, 15, 0, tzinfo=KST)


async def make_conversation(session, owner, title="제목", age=0, turns=()):
    repository = ConversationRepository(session)
    conversation = await repository.create(owner, title)
    for question, answer in turns:
        await repository.add_turn(conversation.id, question, answer, [], 1)
    await session.execute(
        update(Conversation)
        .where(Conversation.id == conversation.id)
        .values(updated_at=NOW - timedelta(hours=age))
        .execution_options(synchronize_session=False)
    )
    return conversation.id


async def test_conversations_are_visible_only_to_their_owner(session):
    user = User(email="student@kau.kr", password_hash="hash")
    session.add(user)
    await session.flush()
    visitor, other, member = (
        Owner(visitor_ids=(uuid4(),)),
        Owner(visitor_ids=(uuid4(),)),
        Owner(user_id=user.id),
    )
    ids = {
        owner: await make_conversation(session, owner, turns=[("장학금", "답")])
        for owner in (visitor, member)
    }
    repository = ConversationRepository(session)

    for owner, conversation_id in ids.items():
        assert [c.id for c in await repository.list_recent(owner, 0, 10)] == [conversation_id]
        assert [c.id for c in await repository.list_recent(owner, 0, 10, "장학금")] == [
            conversation_id
        ]
        assert await repository.exists(owner, conversation_id)
        assert not await repository.exists(other, conversation_id)
    assert not await repository.exists(visitor, ids[member])
    assert await repository.count(other) == 0


async def test_owner_with_several_visitor_ids_sees_all_their_conversations(session):
    first, second = uuid4(), uuid4()
    ids = [
        await make_conversation(session, Owner(visitor_ids=(visitor_id,)), age=age)
        for age, visitor_id in enumerate((first, second))
    ]
    await make_conversation(session, Owner(visitor_ids=(uuid4(),)))
    owner = Owner(visitor_ids=(second, first))
    repository = ConversationRepository(session)

    assert await repository.count(owner) == 2
    assert [c.id for c in await repository.list_recent(owner, 0, 10)] == ids
    for conversation_id in ids:
        assert await repository.exists(owner, conversation_id)
        assert await repository.delete(owner, conversation_id)


async def test_recent_conversation_comes_first_and_new_turn_updates_order(session):
    owner = Owner(visitor_ids=(uuid4(),))
    old = await make_conversation(session, owner, age=2)
    new = await make_conversation(session, owner, age=1)
    repository = ConversationRepository(session)
    assert [c.id for c in await repository.list_recent(owner, 0, 10)] == [new, old]
    assert [c.id for c in await repository.list_recent(owner, 1, 1)] == [old]

    await session.execute(update(Conversation).values(updated_at=datetime(2020, 1, 1, tzinfo=KST)))
    await repository.add_turn(old, "질문", "답변", ["https://example.com/1"], 10)

    assert [c.id for c in await repository.list_recent(owner, 0, 10)] == [old, new]


async def test_cursor_neither_repeats_nor_skips_conversations(session):
    owner = Owner(visitor_ids=(uuid4(), uuid4()))
    ages = (1, 2, 2, 2, 3)
    ids = {await make_conversation(session, owner, age=age) for age in ages}
    await make_conversation(session, Owner(visitor_ids=(uuid4(),)), age=2)
    session.expire_all()
    repository = ConversationRepository(session)

    seen, cursor = [], None
    while found := await repository.list_after(owner, cursor, 2):
        seen += found
        cursor = ConversationCursor(found[-1].updated_at, found[-1].id)

    assert {c.id for c in seen} == ids
    assert [c.updated_at for c in seen] == [NOW - timedelta(hours=age) for age in ages]
    assert [c.id for c in seen] == [c.id for c in await repository.list_recent(owner, 0, 10)]


async def test_cursor_is_stable_when_list_changes(session):
    owner = Owner(visitor_ids=(uuid4(),))
    first, second, third = [await make_conversation(session, owner, age=age) for age in (1, 2, 3)]
    session.expire_all()
    repository = ConversationRepository(session)
    [_, last] = await repository.list_after(owner, None, 2)
    cursor = ConversationCursor(last.updated_at, last.id)

    await make_conversation(session, owner, "새 방")
    assert [c.id for c in await repository.list_after(owner, cursor, 2)] == [third]

    await repository.delete(owner, second)
    assert [c.id for c in await repository.list_after(owner, cursor, 2)] == [third]


async def test_turns_are_listed_in_order(session):
    owner = Owner(visitor_ids=(uuid4(),))
    conversation_id = await make_conversation(
        session, owner, turns=[("첫째", "1"), ("둘째", "2"), ("셋째", "3")]
    )
    await make_conversation(session, owner, turns=[("다른 방", "4")])
    repository = ConversationRepository(session)

    assert await repository.count_turns(conversation_id) == 3
    turns = await repository.list_turns(conversation_id, 1, 10)
    assert [turn.question for turn in turns] == ["둘째", "셋째"]


async def test_search_covers_title_question_answer_and_escapes_wildcards(session):
    owner = Owner(visitor_ids=(uuid4(),))
    title = await make_conversation(session, owner, "TOEIC 안내", age=0)
    question = await make_conversation(session, owner, age=1, turns=[("toeic 언제?", "내일")])
    answer = await make_conversation(
        session, owner, age=2, turns=[("시험", "Toeic입니다"), ("또", "TOEIC")]
    )
    await make_conversation(session, owner, age=3, turns=[("식당", "없음")])
    repository = ConversationRepository(session)

    found = await repository.list_recent(owner, 0, 10, "toeic")

    assert [conversation.id for conversation in found] == [title, question, answer]
    assert await repository.count(owner, "toeic") == 3
    assert await repository.count(owner, "%") == 0


async def test_deleting_user_deletes_conversations(session):
    user = User(email="student@kau.kr", password_hash="hash")
    session.add(user)
    await session.flush()
    await make_conversation(session, Owner(user_id=user.id), turns=[("질문", "답변")])

    await session.execute(delete(User).where(User.id == user.id))

    assert await session.scalar(select(func.count()).select_from(Conversation)) == 0
    assert await session.scalar(select(func.count()).select_from(ChatTurn)) == 0


async def test_database_rejects_conversation_without_single_owner(session):
    session.add(Conversation(title="주인 없음"))

    with pytest.raises(IntegrityError, match="single_owner"):
        await session.flush()


async def test_database_rejects_uppercase_email(session):
    session.add(User(email="Student@kau.kr", password_hash="hash"))

    with pytest.raises(IntegrityError, match="email_lowercase"):
        await session.flush()


async def test_bookmark_is_changed_only_by_owner_and_keeps_updated_at(session):
    owner, other = Owner(visitor_ids=(uuid4(),)), Owner(visitor_ids=(uuid4(),))
    old = await make_conversation(session, owner, "오래된 방", age=3)
    middle = await make_conversation(session, owner, "중간 방", age=2)
    new = await make_conversation(session, owner, "새 방", age=1)
    session.expire_all()
    repository = ConversationRepository(session)

    assert await repository.update(other, old, is_bookmarked=True) is None
    assert await repository.count(owner, bookmarked_only=True) == 0

    for conversation_id in (new, old):
        bookmarked = await repository.update(owner, conversation_id, is_bookmarked=True)
        assert bookmarked.is_bookmarked is True
    assert bookmarked.updated_at == NOW - timedelta(hours=3)

    found = await repository.list_recent(owner, 0, 10, bookmarked_only=True)
    assert [c.id for c in found] == [new, old]
    assert await repository.count(owner, bookmarked_only=True) == 2
    assert await repository.count(other, bookmarked_only=True) == 0
    assert [c.id for c in await repository.list_recent(owner, 0, 10)] == [new, middle, old]

    assert (await repository.update(owner, new, is_bookmarked=False)).is_bookmarked is False
    found = await repository.list_recent(owner, 0, 10, bookmarked_only=True)
    assert [c.id for c in found] == [old]


async def test_title_is_changed_only_by_owner_and_keeps_other_values(session):
    owner, other = Owner(visitor_ids=(uuid4(),)), Owner(visitor_ids=(uuid4(),))
    renamed = await make_conversation(session, owner, "이전 제목", age=3)
    kept = await make_conversation(session, owner, "그대로", age=1)
    session.expire_all()
    repository = ConversationRepository(session)
    await repository.update(owner, renamed, is_bookmarked=True)

    assert await repository.update(other, renamed, title="남의 제목") is None
    changed = await repository.update(owner, renamed, title="새 제목")

    assert (changed.title, changed.is_bookmarked) == ("새 제목", True)
    assert changed.updated_at == NOW - timedelta(hours=3)
    session.expire_all()
    found = await repository.list_recent(owner, 0, 10)
    assert [(c.id, c.title) for c in found] == [(kept, "그대로"), (renamed, "새 제목")]


async def test_delete_removes_only_own_conversation_and_its_turns(session):
    owner = Owner(visitor_ids=(uuid4(),))
    deleted = await make_conversation(session, owner, turns=[("질문", "답변")])
    kept = await make_conversation(session, owner, turns=[("질문", "답변")])
    repository = ConversationRepository(session)

    assert not await repository.delete(Owner(visitor_ids=(uuid4(),)), deleted)
    assert await repository.delete(owner, deleted)

    assert [c.id for c in await repository.list_recent(owner, 0, 10)] == [kept]
    assert list(await session.scalars(select(ChatTurn.conversation_id))) == [kept]
    assert await repository.add_turn(deleted, "질문", "답변", [], 1) is None


async def test_cleanup_deletes_only_anonymous_conversations_older_than_three_days(session):
    user = User(email="student@kau.kr", password_hash="hash")
    session.add(user)
    await session.flush()
    visitor, member = Owner(visitor_ids=(uuid4(),)), Owner(user_id=user.id)
    await make_conversation(session, visitor, age=72.01, turns=[("질문", "답변")])
    boundary = await make_conversation(session, visitor, age=72)
    recent = await make_conversation(session, visitor, age=1)
    old_member = await make_conversation(session, member, age=24 * 365)
    await session.commit()
    repository = ConversationRepository(session)
    service = CleanupService(session, repository)

    assert await service.delete_expired_conversations(NOW) == 1
    assert await service.delete_expired_conversations(NOW) == 0

    remaining = set(await session.scalars(select(Conversation.id)))
    assert remaining == {boundary, recent, old_member}
    assert await session.scalar(select(func.count()).select_from(ChatTurn)) == 0
