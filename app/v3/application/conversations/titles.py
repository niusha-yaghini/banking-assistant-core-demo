"""Short, single-line conversation labels derived from accepted user text."""
from app.v3.domain.security.synthetic_text import safe_text

DEFAULT_TITLE = "گفت‌وگوی جدید"


def opening_title(content):
    if not content or not safe_text(content):
        return DEFAULT_TITLE
    title = " ".join(content.split())[:60].rstrip()
    return title if safe_text(title) else DEFAULT_TITLE
