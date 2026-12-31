import logging

import pytest

from app.core.logging import configure_logging, mask_personal_info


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


def test_access_log_hides_query_string(caplog):
    configure_logging()
    logger = logging.getLogger("uvicorn.access")

    with caplog.at_level(logging.INFO, logger="uvicorn.access"):
        logger.info(
            '%s - "%s %s HTTP/%s" %d',
            "127.0.0.1:1",
            "GET",
            "/api/v1/conversations/search?q=01012345678",
            "1.1",
            200,
        )

    assert "/api/v1/conversations/search" in caplog.text
    assert "01012345678" not in caplog.text
