from app.services.chat_service import extract_keywords


def test_extract_keywords_strips_particles_and_duplicates():
    assert extract_keywords("수강신청은 언제? 수강신청 기간을 알려줘") == [
        "수강신청",
        "언제",
    ]


def test_extract_keywords_keeps_two_letter_words():
    assert extract_keywords("학과 휴가 TOEIC") == ["학과", "휴가", "TOEIC"]


def test_extract_keywords_excludes_common_words():
    question = "일반공지에서 현재 신청 가능한 교내 공모전 알려줘"

    assert extract_keywords(question) == ["교내", "공모전"]


def test_extract_keywords_without_words():
    assert extract_keywords("? % _") == []
