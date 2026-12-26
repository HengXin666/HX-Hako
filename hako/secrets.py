"""Pattern scan for credentials in text files"""

import re

PATTERNS: dict[str, re.Pattern[bytes]] = {
    "sk-key": re.compile(rb"sk-[A-Za-z0-9]{20,}"),
    "github-token": re.compile(rb"(?:ghp_|gho_|github_pat_)[A-Za-z0-9_]{16,}"),
    "aws-key": re.compile(rb"AKIA[0-9A-Z]{16}"),
    "private-key": re.compile(rb"-----BEGIN .*PRIVATE KEY-----"),
    "slack-token": re.compile(rb"xox[baprs]-"),
    "secret-field": re.compile(
        rb"\"?(api[_-]?key|token|secret|password)\"?\s*[:=]\s*\"?[^\"\s]{12,}", re.IGNORECASE
    ),
}


def is_text(data: bytes) -> bool:
    if b"\0" in data[:8192]:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def scan(data: bytes) -> list[str]:
    """Names of matched patterns; binary data is never scanned"""
    if not is_text(data):
        return []
    return [name for name, rx in PATTERNS.items() if rx.search(data)]
