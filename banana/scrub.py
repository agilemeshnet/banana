"""The secret scrubber: keys and passwords are cut out of text before it is stored.

It catches the common shapes of keys (private key blocks, API keys with well-known prefixes,
bearer tokens), anything written as NAME=value where the name says it is a secret, passwords
inside addresses, and the literal secrets in Banana's own .env. It cannot catch a secret that
looks like an ordinary word, so the conversation record is still best kept private.
"""
import re

from . import config

REDACTED = "[secret removed]"

SECRET_RES = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{20,}"),
]
KEYED_SECRET = re.compile(
    r"(?i)\b([A-Z0-9_]*(?:PASSWORD|PASSWD|SECRET|TOKEN|API_?KEY)[A-Z0-9_]*)(\s*[=:]\s*)(['\"]?)([^\s'\"]{6,})")
URI_CREDS = re.compile(r"(://[^/\s:@]+:)([^/\s@]+)(@)")
SECRET_NAME = re.compile(r"(?i)(PASSWORD|PASSWD|SECRET|TOKEN|API_?KEY|AUTH|CREDENTIAL|PRIVATE)")


def literal_secrets() -> list:
    return sorted({v for k, v in config.read_env_file().items() if SECRET_NAME.search(k) and len(v) >= 8},
                  key=len, reverse=True)


def scrub(text: str):
    """Returns (clean text, how many secrets were removed)."""
    n = 0
    for lit in literal_secrets():
        if lit in text:
            n += text.count(lit)
            text = text.replace(lit, REDACTED)
    for rx in SECRET_RES:
        text, k = rx.subn(REDACTED, text)
        n += k
    def keyed(m):
        nonlocal n
        value = m.group(4)
        if value.startswith(REDACTED[:7]):
            return m.group(0)                     # already removed above
        if not (re.search(r"\d", value) or len(value) >= 16):
            return m.group(0)                     # an ordinary word after "token:", not a secret
        n += 1
        return m.group(1) + m.group(2) + m.group(3) + REDACTED

    text = KEYED_SECRET.sub(keyed, text)
    text, k = URI_CREDS.subn(lambda m: m.group(1) + REDACTED + m.group(3), text)
    n += k
    return text, n
