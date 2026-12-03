"""Start, stop and check the database that install.sh put in the runtime folder.

Neo4j runs as an ordinary background program from RUNTIME/neo4j, on the Java in RUNTIME/java.
No Docker and no system service: nothing is installed outside the runtime folder.
"""
import os
import socket
import subprocess
import time

from . import config


def neo4j_home():
    return config.runtime() / "neo4j"


def java_home():
    return config.runtime() / "java"


def _env() -> dict:
    env = dict(os.environ)
    env["NEO4J_HOME"] = str(neo4j_home())
    env["JAVA_HOME"] = str(java_home())
    env.pop("NEO4J_CONF", None)
    return env


def installed() -> bool:
    return (neo4j_home() / "bin" / "neo4j").exists() and (java_home() / "bin" / "java").exists()


def _neo4j(*args, timeout: float = 120.0):
    return subprocess.run([str(neo4j_home() / "bin" / "neo4j"), *args], env=_env(),
                          capture_output=True, text=True, timeout=timeout)


def port_open(timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", int(config.get("BANANA_BOLT_PORT"))), timeout=timeout):
            return True
    except (OSError, ValueError):
        return False


def answering() -> bool:
    if not port_open():
        return False
    try:
        from .client import GraphClient
        with GraphClient(timeout=3.0) as c:
            return c.ping()
    except Exception:
        return False


def wait_ready(seconds: float = 90.0) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if answering():
            return True
        time.sleep(1.0)
    return False


def start(wait: float = 90.0) -> str:
    if not installed():
        return "not installed: run install.sh"
    if answering():
        return "already running"
    r = _neo4j("start")
    if r.returncode != 0 and "already running" not in (r.stdout + r.stderr):
        return "failed to start: " + (r.stderr or r.stdout).strip()[-400:]
    return "started" if wait_ready(wait) else f"started, but not answering after {int(wait)} s (see {neo4j_home()}/logs)"


def stop() -> str:
    if not installed():
        return "not installed"
    r = _neo4j("stop")
    out = (r.stdout + r.stderr).strip()
    return "stopped" if r.returncode == 0 else "stop failed: " + out[-400:]


def status() -> str:
    if not installed():
        return "not installed: run install.sh"
    r = _neo4j("status")
    lines = (r.stdout + r.stderr).strip().splitlines()
    line = next((x.strip() for x in lines if "Neo4j" in x), "state unknown")
    return f"{line}; {'answering' if answering() else 'not answering'} on 127.0.0.1:{config.get('BANANA_BOLT_PORT')}"


def conf_value(key: str):
    """The last uncommented value of a setting in neo4j.conf, or None."""
    value = None
    try:
        for line in (neo4j_home() / "conf" / "neo4j.conf").read_text().splitlines():
            line = line.strip()
            if line.startswith(key + "="):
                value = line.split("=", 1)[1].strip()
    except OSError:
        pass
    return value
