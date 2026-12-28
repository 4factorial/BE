import pytest

from app.core.logging import mask_personal_info


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("010-1234-5678로 연락", "[전화번호]로 연락"),
        ("번호는 01012345678이야", "번호는 [전화번호]이야"),
        ("학번 2021123456인데", "학번 [학번]인데"),
        ("abc.d@kau.kr로 보내줘", "[이메일]로 보내줘"),
        ("2026년 12월 18일 공모전", "2026년 12월 18일 공모전"),
    ],
)
def test_mask_personal_info(text, expected):
    assert mask_personal_info(text) == expected
