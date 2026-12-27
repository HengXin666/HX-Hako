"""Pattern scan for credentials in text files"""

import re

PATTERNS: dict[str, re.Pattern[bytes]] = {
    "sk-key": re.compile(rb"sk-[A-Za-z0-9]{20,}"),
    "github-token": re.compile(rb"(?:ghp_|gho_|github_pat_)[A-Za-z0-9_]{16,}"),
    "aws-key": re.compile(rb"AKIA[0-9A-Z]{16}"),
    "private-key": re.compile(rb"-----BEGIN .*PRIVATE KEY-----"),
    "slack-token": re.compile(rb"xox[baprs]-"),
    "secret-field": re.compile(
        rb"(\"?(?:api[_-]?key|token|secret|password)\"?\s*[:=]\s*\"?)([^\"\s]{12,})", re.IGNORECASE
    ),
}
# Marker written in place of a secret value; restore keeps the machine's own value for such lines
REDACTED = b"HAKO-REDACTED"
UNREDACTABLE = {"private-key"}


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


def redact(data: bytes) -> tuple[bytes | None, list[str]]:
    """(data with secret values as REDACTED, hit names); data None means drop the file"""
    hits = scan(data)
    if not hits:
        return data, []
    if UNREDACTABLE & set(hits):
        return None, hits
    out = PATTERNS["secret-field"].sub(lambda m: m.group(1) + REDACTED, data)
    for name, rx in PATTERNS.items():
        if name not in ("secret-field", *UNREDACTABLE):
            out = rx.sub(REDACTED, out)
    return out, hits


def merge_redacted(new: bytes, old: bytes) -> bytes:
    """Lines of new that carry REDACTED take the same-prefix line from old, when old has one"""
    olds = old.splitlines(keepends=True)
    out = []
    for line in new.splitlines(keepends=True):
        i = line.find(REDACTED)
        if i >= 0:
            prefix = line[:i]
            line = next((o for o in olds if o.startswith(prefix) and REDACTED not in o), line)
        out.append(line)
    return b"".join(out)
