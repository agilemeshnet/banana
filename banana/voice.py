"""Voice: the first sentence of each reply, spoken with the Mac's own 'say' command.

Speaking never blocks: 'say' is started and left to finish on its own. Talking to the assistant
is macOS dictation, so there is no listening code here and no voice model is bundled.

Settings: BANANA_VOICE=on|off, BANANA_VOICE_NAME (empty: the system voice), BANANA_VOICE_RATE
(words per minute). For testing, BANANA_VOICE_OUT=/path/file.aiff renders to a file instead of
the speakers.
"""
import os
import re
import shutil
import signal
import subprocess

from . import config

CODE_BLOCK = re.compile(r"```.*?(?:```|\Z)", re.S)
INLINE_CODE = re.compile(r"`([^`]*)`")
LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
LIST_MARK = re.compile(r"^[ \t]{0,3}(#+|[-*+]|\d+\.|>)[ \t]+")
SENTENCE_END = re.compile(r"[.!?](?:[\"')\]]+)?(?=\s|$)")
MAX_WORDS = 40


def first_sentence(text: str) -> str:
    """The first sentence of a reply, as plain words fit to be spoken."""
    text = CODE_BLOCK.sub(" ", text or "")
    for line in text.splitlines():
        line = line.strip()
        if not line or set(line) <= set("-=*_|: "):
            continue
        line = LIST_MARK.sub("", line)
        line = LINK.sub(r"\1", line)
        line = INLINE_CODE.sub(r"\1", line)
        line = re.sub(r"[*_#|]+", "", line).strip()
        if not re.search(r"[A-Za-z0-9]", line):
            continue
        m = SENTENCE_END.search(line)
        sentence = line[:m.end()] if m else line
        words = sentence.split()
        if len(words) > MAX_WORDS:
            sentence = " ".join(words[:MAX_WORDS])
        return sentence.strip()
    return ""


def pid_path():
    return config.runtime() / "state" / "voice.pid"


def hush() -> None:
    """Stop a sentence that is still being spoken, so only one voice talks at a time."""
    try:
        pid = int(pid_path().read_text().strip())
        os.kill(pid, signal.SIGTERM)
    except Exception:
        pass


def command(sentence: str) -> list:
    s = config.settings()
    argv = ["say"]
    if s["BANANA_VOICE_NAME"].strip():
        argv += ["-v", s["BANANA_VOICE_NAME"].strip()]
    if s["BANANA_VOICE_RATE"].strip().isdigit():
        argv += ["-r", s["BANANA_VOICE_RATE"].strip()]
    if s["BANANA_VOICE_OUT"].strip():
        argv += ["-o", s["BANANA_VOICE_OUT"].strip()]
    return argv + ["--", sentence]


def speak(sentence: str, wait: bool = False) -> str:
    """Start speaking and return at once. Returns what happened, in a word or two."""
    if not config.is_on("BANANA_VOICE"):
        return "voice off"
    if not re.search(r"[A-Za-z0-9]", sentence or ""):
        return "nothing to say"
    if not shutil.which("say"):
        return "no say command"
    hush()
    proc = subprocess.Popen(command(sentence), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        pid_path().parent.mkdir(parents=True, exist_ok=True)
        pid_path().write_text(str(proc.pid))
    except Exception:
        pass
    if wait:
        proc.wait(timeout=120)
    return "spoken"
