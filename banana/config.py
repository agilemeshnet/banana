"""Settings. Everything Banana needs to know lives in one file: RUNTIME/.env.

RUNTIME is the folder install.sh made (BANANA_RUNTIME, default ~/.banana). It holds the database,
the Java it runs on, the Python environment, the logs and the .env with the database password.
A setting in the process environment wins over the same setting in the .env file.
"""
import datetime as dt
import os
from pathlib import Path

DEFAULTS = {
    "BANANA_NAME": "Banana",
    "BANANA_BOLT_PORT": "17687",
    "BANANA_HTTP_PORT": "17474",
    "BANANA_DB_USER": "neo4j",
    "BANANA_DB_PASSWORD": "",
    "BANANA_OLLAMA_URL": "http://127.0.0.1:11434",
    "BANANA_EMBED_MODEL": "nomic-embed-text",
    "BANANA_TZ": "",                 # empty: this computer's own time zone
    "BANANA_FEEDER": "plain",        # plain | 4d | off
    "BANANA_FEEDER_EVERY": "3",      # ground on every third message
    "BANANA_FEEDER_MIN_SCORE": "0.72",   # Neo4j cosine score, 0.5 means unrelated
    "BANANA_RECORD": "on",           # keep the conversation record: on | off
    "BANANA_VOICE": "on",            # speak the first sentence of each reply: on | off
    "BANANA_VOICE_NAME": "",         # empty: the system voice
    "BANANA_VOICE_RATE": "",         # words per minute; empty: the voice's own pace
    "BANANA_VOICE_OUT": "",          # testing only: render speech to this file instead of the speakers
    "BANANA_AUTOSTART": "on",        # start the database at session start if it is not running
    "BANANA_CONTEXT_WINDOW": "200000",
    "BANANA_ENGRAM_AGENT": "composed-engram",   # the agent label on engrams composed by hand
    "BANANA_VISTA_MIN_NOTES": "50",  # no Vista lattice is minted below this many notes
    "BANANA_VISTA_AUTO": "on",       # place new notes into an existing lattice at session start and end
    "BANANA_VISTA_MINT": "",         # path of the Vista mint code; empty: RUNTIME/vendor/vista/mint_buckets.py
}

AGENT = "Banana"          # the agent label on every node Banana writes
SCOPE = "banana"          # the scope on Topic nodes
REPO = Path(__file__).resolve().parent.parent


def runtime() -> Path:
    return Path(os.environ.get("BANANA_RUNTIME") or Path.home() / ".banana").expanduser()


def env_path() -> Path:
    return runtime() / ".env"


def read_env_file(path=None) -> dict:
    out = {}
    try:
        lines = Path(path or env_path()).read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        out[key.strip()] = value
    return out


def settings() -> dict:
    s = dict(DEFAULTS)
    s.update(read_env_file())
    for key in DEFAULTS:
        if os.environ.get(key) is not None:
            s[key] = os.environ[key]
    return s


def get(key: str) -> str:
    return settings().get(key, "")


def is_on(key: str) -> bool:
    return get(key).strip().lower() in ("on", "1", "true", "yes")


def set_env_value(key: str, value: str) -> None:
    """Set one line in RUNTIME/.env, keeping every other line as it is."""
    path = env_path()
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    new = f"{key}={value}"
    for i, line in enumerate(lines):
        if line.strip().startswith(key + "="):
            lines[i] = new
            break
    else:
        lines.append(new)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)


def bolt_uri() -> str:
    return f"bolt://127.0.0.1:{get('BANANA_BOLT_PORT')}"


# ---------------------------------------------------------------------------
# Time. Notes carry local wall-clock time as plain ISO text, e.g. 2026-03-01T09:30:00.
# ---------------------------------------------------------------------------
def tzinfo():
    name = get("BANANA_TZ").strip()
    if name:
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(name)
        except Exception:
            pass
    return None


def now() -> dt.datetime:
    """The time now, as an aware datetime in the configured zone (or the computer's own)."""
    tz = tzinfo()
    return dt.datetime.now(tz) if tz else dt.datetime.now().astimezone()


def now_local_iso() -> str:
    return now().replace(tzinfo=None).isoformat(timespec="seconds")


def tz_label() -> str:
    n = now()
    return get("BANANA_TZ").strip() or (n.tzname() or "local time")


def tz_name() -> str:
    """An IANA zone name the database can use: the configured zone, else this computer's own."""
    name = get("BANANA_TZ").strip()
    if name and tzinfo() is not None:
        return name
    try:
        real = os.path.realpath("/etc/localtime")
        if "/zoneinfo/" in real:
            return real.split("/zoneinfo/", 1)[1]
    except OSError:
        pass
    return "UTC"


def to_utc(d: dt.datetime) -> dt.datetime:
    """A naive local wall-clock time (or any aware time) as an aware UTC time."""
    if d.tzinfo is None:
        tz = tzinfo()
        d = d.replace(tzinfo=tz) if tz else d.astimezone()
    return d.astimezone(dt.timezone.utc)


def from_utc(d: dt.datetime) -> dt.datetime:
    """An aware time (a naive one is taken as UTC) as naive local wall-clock time."""
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.astimezone(tzinfo()).replace(tzinfo=None)


def engram_agent() -> str:
    return get("BANANA_ENGRAM_AGENT").strip() or DEFAULTS["BANANA_ENGRAM_AGENT"]


def vista_mint_path() -> Path:
    custom = get("BANANA_VISTA_MINT").strip()
    return Path(custom).expanduser() if custom else runtime() / "vendor" / "vista" / "mint_buckets.py"
