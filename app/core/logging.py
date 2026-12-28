import logging
import re

EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_PATTERN = re.compile(r"(?<!\d)0\d{1,2}[-\s.]?\d{3,4}[-\s.]?\d{4}(?!\d)")
STUDENT_ID_PATTERN = re.compile(r"(?<!\d)\d{8,10}(?!\d)")


def configure_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # httpx는 INFO에서 요청 URL 전체를 남긴다.
    logging.getLogger("httpx").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def mask_personal_info(text: str) -> str:
    text = EMAIL_PATTERN.sub("[이메일]", text)
    text = PHONE_PATTERN.sub("[전화번호]", text)
    return STUDENT_ID_PATTERN.sub("[학번]", text)
