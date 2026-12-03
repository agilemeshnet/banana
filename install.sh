#!/bin/bash
# Banana installer for macOS. No Docker, no Homebrew, no administrator password.
#
# It puts everything in one runtime folder (BANANA_RUNTIME, default ~/.banana):
#   java/     Java 21 (Eclipse Temurin), a plain download
#   python/   a standalone Python 3.12, fetched only when this Mac's own Python is too old
#   neo4j/    Neo4j Community, a plain download, listening on this computer only
#   venv/     a Python environment holding the Neo4j driver, and the 4D layer when it can be had
#   vendor/   the Vista mint code (one file, fetched at a pinned commit)
#   .env      the settings and the database password (private to you)
# Run it again at any time: it skips what is already done.
#
# Settings you can pass in:  BANANA_RUNTIME, BANANA_BOLT_PORT, BANANA_HTTP_PORT
#   BANANA_PYTHON=PATH     use this Python and fetch none (3.9 or newer; 3.10 or newer for the 4D layer)
#   BANANA_4D=off          leave out the optional 4D layer (the recall engine, numpy, scikit-learn)
#   BANANA_ENGINE_SRC=DIR  install the recall engine from a local copy of its source, not GitHub
#   BANANA_VISTA_SRC=DIR   take the Vista mint code from a local copy of its source, not GitHub
set -euo pipefail

NEO4J_VERSION="5.26.19"
NEO4J_SHA256="da87ec6d1d5f348815589fe1becce86f1c097ed72d30487669c4bba01ed622a7"
NEO4J_URL="https://dist.neo4j.org/neo4j-community-${NEO4J_VERSION}-unix.tar.gz"
JAVA_FEATURE="21"
EMBED_MODEL="nomic-embed-text"
OLLAMA_URL="${BANANA_OLLAMA_URL:-http://127.0.0.1:11434}"
MIN_FREE_MB=1500
# The 4D layer's two outside pieces, each pinned to one commit of its public repo (both MIT).
ENGINE_COMMIT="3ab53ddb7876dce933fb9429ad4ab5985fec0687"
VISTA_COMMIT="edc02d5fc3040f7e998bd4e1e008fa997ee1781c"     # public; its mint_buckets.py matches the checksum below
VISTA_RAW="https://raw.githubusercontent.com/agilemeshnet/vista/${VISTA_COMMIT}"
VISTA_MINT_SHA256="864dcdd4478a5da3aca30e766720cf82adbd6101ee239d05488cb07bac19685a"
# A standalone Python, fetched only when this Mac's own is older than 3.10 (Apple's is 3.9). It is
# one pinned release of python-build-standalone, checked against the checksum written here.
PBS_RELEASE="20261201"
PBS_PYTHON="3.12.16"
PBS_SHA256_aarch64="36a3944fac60849b70a557f7b3ae6bbe71ffd8776a903b836e9517067de83f65"
PBS_SHA256_x86_64="67787e702e1deee0e5b718668371b122ae3df669298890c47a5a1b03874b1607"

REPO="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUNTIME="${BANANA_RUNTIME:-$HOME/.banana}"
BOLT_PORT="${BANANA_BOLT_PORT:-17687}"
HTTP_PORT="${BANANA_HTTP_PORT:-17474}"
PIP_OPTS=()
[ -n "${PIP_CACHE_DIR:-}" ] || PIP_OPTS=(--no-cache-dir)

say_step() { printf '\n== %s\n' "$1"; }
fail() { printf '\nSTOPPED: %s\n' "$1" >&2; exit 1; }
free_mb() { df -m "$1" | awk 'NR==2 {print $4}'; }
sha256_of() { shasum -a 256 "$1" | awk '{print $1}'; }

# ---------------------------------------------------------------- what this Mac has
say_step "Checking this Mac"
[ "$(uname -s)" = "Darwin" ] || fail "This installer is for macOS. On other systems, install Java 21, Neo4j Community ${NEO4J_VERSION} and Ollama yourself and see the README."
case "$(uname -m)" in
  arm64) JAVA_ARCH="aarch64"; PBS_ARCH="aarch64" ;;
  x86_64) JAVA_ARCH="x64"; PBS_ARCH="x86_64" ;;
  *) fail "Unknown processor type: $(uname -m)" ;;
esac

mkdir -p "$RUNTIME"/{downloads,logs,state}
chmod 700 "$RUNTIME"

need_space() {
  FREE="$(free_mb "$RUNTIME")"
  [ "$FREE" -ge "$MIN_FREE_MB" ] || fail "Only ${FREE} MB free where $RUNTIME lives; Banana wants at least ${MIN_FREE_MB} MB. Free some space, or put the runtime on another disk with BANANA_RUNTIME=/path/to/folder."
}
py_at_least() { "$1" -c "import sys, venv; sys.exit(0 if sys.version_info >= (3, $2) else 1)" >/dev/null 2>&1; }

# Fetch the pinned standalone Python into RUNTIME/python. Needs no administrator password and
# touches nothing outside the runtime folder. Returns 1, with the reason printed, if it cannot.
fetch_python() {
  local sum url tgz
  if [ "$PBS_ARCH" = "aarch64" ]; then sum="$PBS_SHA256_aarch64"; else sum="$PBS_SHA256_x86_64"; fi
  url="https://github.com/astral-sh/python-build-standalone/releases/download/${PBS_RELEASE}/cpython-${PBS_PYTHON}%2B${PBS_RELEASE}-${PBS_ARCH}-apple-darwin-install_only_stripped.tar.gz"
  tgz="$RUNTIME/downloads/cpython-${PBS_PYTHON}-${PBS_RELEASE}-${PBS_ARCH}-apple-darwin.tar.gz"
  need_space
  if [ ! -f "$tgz" ] || [ "$(sha256_of "$tgz")" != "$sum" ]; then
    echo "downloading Python ${PBS_PYTHON} (about 25 MB) into the runtime folder"
    curl -fL --progress-bar -o "$tgz.part" "$url" || { rm -f "$tgz.part"; echo "The Python download failed."; return 1; }
    mv "$tgz.part" "$tgz"
  fi
  if [ "$(sha256_of "$tgz")" != "$sum" ]; then
    echo "The Python download does not match its known checksum, so it was not used. Delete $tgz to try again."
    return 1
  fi
  rm -rf "$RUNTIME/python-unpack" && mkdir -p "$RUNTIME/python-unpack"
  tar -xzf "$tgz" -C "$RUNTIME/python-unpack" || { echo "The Python archive did not unpack."; return 1; }
  [ -x "$RUNTIME/python-unpack/python/bin/python3" ] || { echo "The Python archive did not unpack as expected."; return 1; }
  rm -rf "$RUNTIME/python" && mv "$RUNTIME/python-unpack/python" "$RUNTIME/python"
  rmdir "$RUNTIME/python-unpack" 2>/dev/null || true
  py_at_least "$RUNTIME/python/bin/python3" 10 || { echo "The fetched Python does not run on this Mac."; return 1; }
  echo "$PBS_PYTHON $PBS_RELEASE" > "$RUNTIME/state/python-fetched"
  echo "Python ${PBS_PYTHON}: installed in $RUNTIME/python and checked against its known checksum"
}

# Which Python: BANANA_PYTHON if given; else this Mac's own when it is new enough for everything
# (3.10); else a standalone one fetched into the runtime; else this Mac's own 3.9, without 4D.
PYTHON="${BANANA_PYTHON:-}"
if [ -n "$PYTHON" ]; then
  py_at_least "$PYTHON" 9 || fail "BANANA_PYTHON=$PYTHON is not a working Python 3.9 or newer."
else
  SYSTEM_PY=""
  for candidate in python3 /usr/bin/python3; do
    if command -v "$candidate" >/dev/null 2>&1 && py_at_least "$candidate" 9; then
      SYSTEM_PY="$(command -v "$candidate")"; break
    fi
  done
  if [ -x "$RUNTIME/python/bin/python3" ] && py_at_least "$RUNTIME/python/bin/python3" 10; then
    PYTHON="$RUNTIME/python/bin/python3"
    echo "using the Python already fetched into the runtime folder"
  elif [ -n "$SYSTEM_PY" ] && py_at_least "$SYSTEM_PY" 10; then
    PYTHON="$SYSTEM_PY"
  elif [ -n "$SYSTEM_PY" ] && [ "${BANANA_4D:-on}" = "off" ]; then
    PYTHON="$SYSTEM_PY"
  else
    if [ -n "$SYSTEM_PY" ]; then
      echo "This Mac's Python is $("$SYSTEM_PY" -c 'import platform; print(platform.python_version())'); the 4D layer needs 3.10 or newer."
    else
      echo "No Python 3.9 or newer was found on this Mac."
    fi
    if fetch_python; then
      PYTHON="$RUNTIME/python/bin/python3"
    elif [ -n "$SYSTEM_PY" ]; then
      PYTHON="$SYSTEM_PY"
      echo "Carrying on with this Mac's own Python. Everything except the 4D layer works with it."
    else
      fail "No Python could be had. Check the internet connection and run install.sh again, or install Apple's own with:
    xcode-select --install"
    fi
  fi
fi
echo "Python: $PYTHON ($("$PYTHON" -c 'import platform; print(platform.python_version())'))"
echo "Processor: $(uname -m)"

echo "Runtime folder: $RUNTIME"
FREE="$(free_mb "$RUNTIME")"
echo "Free space there: ${FREE} MB"

# ---------------------------------------------------------------- Java
say_step "Java ${JAVA_FEATURE}"
if [ -x "$RUNTIME/java/bin/java" ]; then
  echo "already here: $("$RUNTIME/java/bin/java" -version 2>&1 | head -1)"
else
  need_space
  META="$(curl -fsSL "https://api.adoptium.net/v3/assets/latest/${JAVA_FEATURE}/hotspot?architecture=${JAVA_ARCH}&image_type=jre&os=mac&vendor=eclipse")" \
    || fail "Could not reach adoptium.net to find Java. Check the internet connection and run install.sh again."
  JAVA_LINK="$(printf '%s' "$META" | "$PYTHON" -c 'import json,sys; print(json.load(sys.stdin)[0]["binary"]["package"]["link"])')"
  JAVA_SUM="$(printf '%s' "$META" | "$PYTHON" -c 'import json,sys; print(json.load(sys.stdin)[0]["binary"]["package"]["checksum"])')"
  JAVA_TGZ="$RUNTIME/downloads/$(basename "$JAVA_LINK" | sed 's/%2B/+/g')"
  if [ ! -f "$JAVA_TGZ" ] || [ "$(sha256_of "$JAVA_TGZ")" != "$JAVA_SUM" ]; then
    echo "downloading $(basename "$JAVA_TGZ") (about 50 MB)"
    curl -fL --progress-bar -o "$JAVA_TGZ.part" "$JAVA_LINK" || fail "The Java download failed. Run install.sh again."
    mv "$JAVA_TGZ.part" "$JAVA_TGZ"
  fi
  [ "$(sha256_of "$JAVA_TGZ")" = "$JAVA_SUM" ] || fail "The Java download does not match its published checksum. Delete $JAVA_TGZ and run install.sh again."
  rm -rf "$RUNTIME/java-unpack" && mkdir -p "$RUNTIME/java-unpack"
  tar -xzf "$JAVA_TGZ" -C "$RUNTIME/java-unpack"
  JAVA_BIN="$(find "$RUNTIME/java-unpack" -type f -path '*/bin/java' | head -1)"
  [ -n "$JAVA_BIN" ] || fail "The Java archive did not unpack as expected."
  JAVA_TOP="$RUNTIME/java-unpack/$(ls "$RUNTIME/java-unpack" | head -1)"
  rm -rf "$RUNTIME/java-${JAVA_FEATURE}" && mv "$JAVA_TOP" "$RUNTIME/java-${JAVA_FEATURE}"
  rmdir "$RUNTIME/java-unpack" 2>/dev/null || true
  JAVA_BIN="$(find "$RUNTIME/java-${JAVA_FEATURE}" -type f -path '*/bin/java' | head -1)"
  ln -sfn "$(dirname "$(dirname "$JAVA_BIN")")" "$RUNTIME/java"
  echo "installed: $("$RUNTIME/java/bin/java" -version 2>&1 | head -1)"
fi

# ---------------------------------------------------------------- Neo4j
say_step "Neo4j Community ${NEO4J_VERSION}"
NEO4J_DIR="$RUNTIME/neo4j-community-${NEO4J_VERSION}"
FRESH_DB=0
if [ -x "$NEO4J_DIR/bin/neo4j" ]; then
  echo "already here: $NEO4J_DIR"
else
  need_space
  NEO4J_TGZ="$RUNTIME/downloads/neo4j-community-${NEO4J_VERSION}-unix.tar.gz"
  if [ ! -f "$NEO4J_TGZ" ] || [ "$(sha256_of "$NEO4J_TGZ")" != "$NEO4J_SHA256" ]; then
    echo "downloading neo4j-community-${NEO4J_VERSION} (about 120 MB)"
    curl -fL --progress-bar -o "$NEO4J_TGZ.part" "$NEO4J_URL" || fail "The Neo4j download failed. Run install.sh again."
    mv "$NEO4J_TGZ.part" "$NEO4J_TGZ"
  fi
  [ "$(sha256_of "$NEO4J_TGZ")" = "$NEO4J_SHA256" ] || fail "The Neo4j download does not match its known checksum. Delete $NEO4J_TGZ and run install.sh again."
  tar -xzf "$NEO4J_TGZ" -C "$RUNTIME"
  FRESH_DB=1
  echo "unpacked: $NEO4J_DIR"
fi
ln -sfn "$NEO4J_DIR" "$RUNTIME/neo4j"

# ---------------------------------------------------------------- settings and password
say_step "Settings"
ENV_FILE="$RUNTIME/.env"
if [ ! -f "$ENV_FILE" ]; then
  # Letters and digits only: a password that begins with "-" is read by neo4j-admin as an option.
  PASSWORD="$("$PYTHON" -c 'import secrets, string; print("".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(32)))')"
  umask 077
  sed -e "s|^BANANA_DB_PASSWORD=.*|BANANA_DB_PASSWORD=${PASSWORD}|" \
      -e "s|^BANANA_BOLT_PORT=.*|BANANA_BOLT_PORT=${BOLT_PORT}|" \
      -e "s|^BANANA_HTTP_PORT=.*|BANANA_HTTP_PORT=${HTTP_PORT}|" \
      "$REPO/.env.example" > "$ENV_FILE"
  umask 022
  echo "wrote $ENV_FILE with a new random database password"
  NEW_PASSWORD=1
else
  echo "keeping the existing $ENV_FILE"
  NEW_PASSWORD=0
  BOLT_PORT="$(grep '^BANANA_BOLT_PORT=' "$ENV_FILE" | tail -1 | cut -d= -f2-)"; BOLT_PORT="${BOLT_PORT:-17687}"
  HTTP_PORT="$(grep '^BANANA_HTTP_PORT=' "$ENV_FILE" | tail -1 | cut -d= -f2-)"; HTTP_PORT="${HTTP_PORT:-17474}"
fi
chmod 600 "$ENV_FILE"

# Neo4j's own settings: this computer only, small memory, no usage reports.
CONF="$NEO4J_DIR/conf/neo4j.conf"
MARK="# ---- Banana settings (written by install.sh) ----"
if ! grep -qF "$MARK" "$CONF"; then
  # Neo4j refuses a setting that appears twice, so its own copies of these are commented out first.
  for KEY in server.default_listen_address server.bolt.listen_address server.http.listen_address \
             server.https.enabled dbms.usage_report.enabled server.memory.heap.initial_size \
             server.memory.heap.max_size server.memory.pagecache.size; do
    sed -i '' -e "s|^${KEY}=|#${KEY}=|" "$CONF"
  done
  cat >> "$CONF" <<CONF_END

$MARK
server.default_listen_address=127.0.0.1
server.bolt.listen_address=127.0.0.1:${BOLT_PORT}
server.http.listen_address=127.0.0.1:${HTTP_PORT}
server.https.enabled=false
dbms.usage_report.enabled=false
server.memory.heap.initial_size=512m
server.memory.heap.max_size=1g
server.memory.pagecache.size=256m
CONF_END
  echo "wrote Banana's settings into neo4j.conf (127.0.0.1 only, bolt ${BOLT_PORT}, http ${HTTP_PORT})"
fi

export JAVA_HOME="$RUNTIME/java"
export NEO4J_HOME="$RUNTIME/neo4j"
unset NEO4J_CONF || true
if [ ! -f "$RUNTIME/state/password-set" ]; then
  if [ -d "$NEO4J_DIR/data/databases/neo4j" ]; then
    echo "note: a database already exists here; its password is not changed."
  else
    PASSWORD="$(grep '^BANANA_DB_PASSWORD=' "$ENV_FILE" | tail -1 | cut -d= -f2-)"
    "$NEO4J_DIR/bin/neo4j-admin" dbms set-initial-password "$PASSWORD" >/dev/null \
      || fail "Could not set the database password."
    : > "$RUNTIME/state/password-set"
    echo "database password set"
  fi
fi

# ---------------------------------------------------------------- Python environment
say_step "Python environment"
if [ -x "$RUNTIME/venv/bin/python" ] && [ "${BANANA_4D:-on}" != "off" ] \
   && ! py_at_least "$RUNTIME/venv/bin/python" 10 && py_at_least "$PYTHON" 10; then
  # An environment made earlier with an older Python holds only downloaded packages, never notes.
  echo "rebuilding the Python environment with the newer Python (it holds only downloaded packages)"
  "$PYTHON" -m venv --clear "$RUNTIME/venv" || fail "Could not rebuild the Python environment."
  rm -f "$RUNTIME/state/engine-commit"
fi
if [ ! -x "$RUNTIME/venv/bin/python" ]; then
  "$PYTHON" -m venv "$RUNTIME/venv" || fail "Could not make a Python environment. On a fresh Mac run: xcode-select --install"
fi
"$RUNTIME/venv/bin/python" -m pip install --quiet --disable-pip-version-check ${PIP_OPTS[@]+"${PIP_OPTS[@]}"} -r "$REPO/requirements.txt" \
  || fail "Could not install the Neo4j driver with pip."
echo "driver: $("$RUNTIME/venv/bin/python" -c 'import neo4j; print(neo4j.__version__)')"

# ---------------------------------------------------------------- the 4D layer (optional)
# Richer recall: the recall engine, and the Vista mint code with numpy and scikit-learn. If any
# part cannot be had, Banana still works: plain recall needs none of it. Nothing here is fatal.
say_step "The 4D layer (optional)"
VPY="$RUNTIME/venv/bin/python"
pip_4d() { "$VPY" -m pip install --quiet --disable-pip-version-check ${PIP_OPTS[@]+"${PIP_OPTS[@]}"} "$@"; }
FOURD="ok"
if [ "${BANANA_4D:-on}" = "off" ]; then
  FOURD="skipped"
  echo "skipped (BANANA_4D=off). Plain recall is unaffected."
elif ! "$VPY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
  FOURD="skipped"
  cat <<PY_END
not installed: the recall engine needs Python 3.10 or newer, and this runtime's Python is $("$VPY" -c 'import platform; print(platform.python_version())').
Plain recall is unaffected. Run install.sh again to try fetching a newer Python, or point it at
one you already have:  BANANA_PYTHON=/path/to/python3 ./install.sh
PY_END
else
  need_space
  if "$VPY" -c 'import numpy, sklearn' >/dev/null 2>&1; then
    echo "numpy and scikit-learn: already here"
  else
    echo "installing numpy and scikit-learn (about 250 MB unpacked)"
    grep -v -e '^willow-substrate' -e '^#' "$REPO/requirements-4d.txt" > "$RUNTIME/state/requirements-4d-libs.txt"
    pip_4d -r "$RUNTIME/state/requirements-4d-libs.txt" || { FOURD="partial"; echo "could not install numpy and scikit-learn."; }
  fi
  if [ "$(cat "$RUNTIME/state/engine-commit" 2>/dev/null || true)" = "$ENGINE_COMMIT" ] \
     && "$VPY" -c 'import willow_substrate.backends.brain' >/dev/null 2>&1; then
    echo "recall engine: already here (commit ${ENGINE_COMMIT:0:7})"
  elif [ -n "${BANANA_ENGINE_SRC:-}" ]; then
    [ -f "$BANANA_ENGINE_SRC/pyproject.toml" ] || fail "BANANA_ENGINE_SRC=$BANANA_ENGINE_SRC holds no pyproject.toml."
    echo "installing the recall engine from the local copy at $BANANA_ENGINE_SRC"
    if pip_4d "$BANANA_ENGINE_SRC"; then echo "$ENGINE_COMMIT" > "$RUNTIME/state/engine-commit"
    else FOURD="partial"; echo "could not install the recall engine from that folder."; fi
  else
    echo "installing the recall engine from its public repo (commit ${ENGINE_COMMIT:0:7})"
    if pip_4d "$(grep '^willow-substrate' "$REPO/requirements-4d.txt")"; then echo "$ENGINE_COMMIT" > "$RUNTIME/state/engine-commit"
    else FOURD="partial"; echo "could not fetch the recall engine (is git installed, and is that commit published?)."; fi
  fi
  MINT="$RUNTIME/vendor/vista/mint_buckets.py"
  if [ -f "$MINT" ] && [ "$(sha256_of "$MINT")" = "$VISTA_MINT_SHA256" ]; then
    echo "Vista mint code: already here"
  else
    mkdir -p "$RUNTIME/vendor/vista"
    if [ -n "${BANANA_VISTA_SRC:-}" ]; then
      cp "$BANANA_VISTA_SRC/mint_buckets.py" "$MINT.part" && cp "$BANANA_VISTA_SRC/LICENSE" "$RUNTIME/vendor/vista/LICENSE" \
        || fail "BANANA_VISTA_SRC=$BANANA_VISTA_SRC holds no mint_buckets.py and LICENSE."
    else
      curl -fsSL -o "$MINT.part" "$VISTA_RAW/mint_buckets.py" && curl -fsSL -o "$RUNTIME/vendor/vista/LICENSE" "$VISTA_RAW/LICENSE" \
        || { rm -f "$MINT.part"; echo "could not fetch the Vista mint code (is that commit published?)."; }
    fi
    if [ -f "$MINT.part" ] && [ "$(sha256_of "$MINT.part")" = "$VISTA_MINT_SHA256" ]; then
      mv "$MINT.part" "$MINT"
      echo "Vista mint code: installed and checked against its known checksum (commit ${VISTA_COMMIT:0:7})"
    else
      [ ! -f "$MINT.part" ] || echo "the Vista mint code does not match its known checksum, so it was not installed."
      rm -f "$MINT.part"
      FOURD="partial"
    fi
  fi
  if [ "$FOURD" = "ok" ]; then
    echo "the 4D layer is installed"
  else
    echo "The 4D layer is not complete. Banana works without it: plain recall and the plain feeder need none of it."
    echo "Run install.sh again later to try once more; 'banana doctor' shows what is missing."
  fi
fi

# ---------------------------------------------------------------- start and schema
say_step "Starting the database"
export BANANA_RUNTIME="$RUNTIME"
"$REPO/bin/banana" db start || fail "The database did not start. Look in $NEO4J_DIR/logs/neo4j.log"
"$REPO/bin/banana" schema

# ---------------------------------------------------------------- the embedder
say_step "The embedder (Ollama, ${EMBED_MODEL})"
OLLAMA_OK=1
if ! curl -fsS --max-time 5 "$OLLAMA_URL/api/tags" >/dev/null 2>&1; then
  OLLAMA_OK=0
  cat <<OLLAMA_END
Ollama is not running on this Mac. Banana uses it to find notes by meaning.
  1. Download it from https://ollama.com/download and open it once.
  2. Then run:  ollama pull ${EMBED_MODEL}
  3. Then run:  $REPO/bin/banana doctor
Until then notes are still saved, and recall searches by words.
OLLAMA_END
elif curl -fsS --max-time 5 "$OLLAMA_URL/api/tags" | "$PYTHON" -c "
import json, sys
names = [m.get('name', '') for m in json.load(sys.stdin).get('models', [])]
sys.exit(0 if any(n == '${EMBED_MODEL}' or n.split(':')[0] == '${EMBED_MODEL}' for n in names) else 1)"; then
  echo "Ollama is running and has ${EMBED_MODEL}"
else
  need_space
  echo "Ollama is running; fetching ${EMBED_MODEL} (about 270 MB)"
  curl -fsS -X POST "$OLLAMA_URL/api/pull" -d "{\"model\": \"${EMBED_MODEL}\", \"stream\": false}" >/dev/null \
    || { OLLAMA_OK=0; echo "The pull did not finish. Run: ollama pull ${EMBED_MODEL}"; }
fi

# ---------------------------------------------------------------- the check
say_step "Doctor"
if "$REPO/bin/banana" doctor; then
  cat <<DONE_END

Banana is installed. Next:
  $REPO/bin/banana init ~/banana-home     (choose any folder; it asks three questions)
  cd ~/banana-home && claude

Every Banana starts from the Foundation: a short set of principles, kept as dated notes, and a
"How you think" section in its rules. The assistant may outgrow any of them by superseding it,
and the history stays. Nothing of yours is in it. To start with nothing instead:
  $REPO/bin/banana init ~/banana-home --empty
DONE_END
else
  [ "$OLLAMA_OK" = "1" ] || exit 2
  exit 1
fi
