"""Doctor: check every part Banana depends on and say plainly what is wrong."""
import shutil
import stat
import subprocess
import sys

from . import client as gate
from . import config, db, embed

NEEDED_INDEXES = ["passage_id_unique", "passage_ts", "passage_status", "passage_source_file", "topic_name",
                  "diary_ts", "conversation_turn_turn_id", "session_session_id", "passage_fulltext",
                  "passage_embedding", "vista_id", "vista_lattice_id", "engram_name", "landmark_name"]


def run() -> int:
    results = []

    def check(name, fn):
        try:
            ok, detail = fn()
        except Exception as e:
            ok, detail = False, f"{type(e).__name__}: {e}"
        results.append(ok)
        mark = {True: "ok  ", False: "FAIL", None: "note"}[ok]
        print(f"[{mark}] {name}: {detail}")
        return ok

    rt = config.runtime()
    s = config.settings()

    def python():
        v = sys.version_info
        own = " (Banana's own, in the runtime folder)" if str(rt / "python") in sys.base_prefix else ""
        return v >= (3, 9), f"{v.major}.{v.minor}.{v.micro}{own}" + ("" if v >= (3, 9) else " (3.9 or newer is needed)")

    def runtime():
        env = config.env_path()
        if not env.exists():
            return False, f"no {env}. Run install.sh"
        mode = stat.S_IMODE(env.stat().st_mode)
        if mode & 0o077:
            return False, f"{env} can be read by other users (mode {oct(mode)}). Fix: chmod 600 {env}"
        return bool(s["BANANA_DB_PASSWORD"]), f"{rt}, settings private" if s["BANANA_DB_PASSWORD"] else "no database password in .env"

    def java():
        j = db.java_home() / "bin" / "java"
        if not j.exists():
            return False, f"no Java at {j}. Run install.sh"
        r = subprocess.run([str(j), "-version"], capture_output=True, text=True, timeout=30)
        line = (r.stderr or r.stdout).strip().splitlines()[0]
        return r.returncode == 0, line

    def neo4j_conf():
        if not db.installed():
            return False, f"Neo4j is not in {db.neo4j_home()}. Run install.sh"
        listen = db.conf_value("server.default_listen_address")
        usage = db.conf_value("dbms.usage_report.enabled")
        bolt = db.conf_value("server.bolt.listen_address") or ""
        problems = []
        if listen != "127.0.0.1" or not bolt.startswith("127.0.0.1:"):
            problems.append(f"it should listen on 127.0.0.1 only (found {listen}, bolt {bolt})")
        if usage != "false":
            problems.append("usage reporting should be off")
        return not problems, "; ".join(problems) or f"this computer only (bolt {bolt}), usage reporting off"

    c = None

    def database():
        nonlocal c
        c = gate.GraphClient(timeout=5.0)
        c.ping()
        return True, f"answering at {c.uri}"

    def schema():
        rows = c.run("SHOW INDEXES YIELD name, state RETURN name, state", read_only=True)
        have = {r["name"]: r["state"] for r in rows}
        missing = [n for n in NEEDED_INDEXES if n not in have]
        waiting = [n for n in NEEDED_INDEXES if n in have and have[n] != "ONLINE"]
        if missing:
            return False, f"missing: {', '.join(missing)}. Fix: banana schema"
        if waiting:
            return False, f"not ready yet: {', '.join(waiting)}"
        return True, f"{len(NEEDED_INDEXES)} indexes online, the 768-wide meaning index among them"

    def append_only():
        refused = 0
        for q in ("MATCH (n) DETACH DELETE n", "MATCH (n) DELETE n", "DROP INDEX passage_ts",
                  "MATCH (p:Passage) REMOVE p.text"):
            try:
                gate.check_append_only(q)
            except gate.GateError:
                refused += 1
        return refused == 4, f"the gate refused {refused} of 4 destructive queries"

    def ollama():
        names = embed.models()
        if not embed.has_model():
            return False, (f"Ollama is running but has no '{s['BANANA_EMBED_MODEL']}'. "
                           f"Fix: ollama pull {s['BANANA_EMBED_MODEL']}")
        return True, f"answering at {s['BANANA_OLLAMA_URL']}, {s['BANANA_EMBED_MODEL']} present ({len(names)} models)"

    vec = None

    def embedding():
        nonlocal vec
        vec = embed.embed(["a short test sentence"], embed.QUERY_PREFIX)[0]
        return len(vec) == embed.DIMS, f"{len(vec)} numbers per text"

    def search():
        rows = c.run("CALL db.index.vector.queryNodes('passage_embedding', 3, $v) YIELD node, score "
                     "RETURN count(node) AS n", {"v": vec}, read_only=True)
        total = c.run("MATCH (p:Passage) RETURN count(p) AS n, "
                      "sum(CASE WHEN p.embedding IS NULL THEN 1 ELSE 0 END) AS bare", read_only=True)[0]
        extra = f"; {total['bare']} without an embedding (fix: banana embed)" if total["bare"] else ""
        return not total["bare"], f"meaning search runs; {total['n']} notes in memory{extra}"

    # ---- the 4D layer. It is optional, so a missing part is a note, not a failure, unless
    # the feeder is set to use it.
    wants_4d = s["BANANA_FEEDER"].strip().lower() == "4d"
    missing = False if wants_4d else None

    def engine_4d():
        if sys.version_info < (3, 10):
            return missing, (f"not available: the recall engine needs Python 3.10 or newer and this runtime has "
                             f"{sys.version_info.major}.{sys.version_info.minor}. Plain recall is unaffected. To add it, "
                             "run install.sh again: it fetches a newer Python into the runtime folder")
        try:
            from importlib import metadata
            from willow_substrate.backends.brain import BrainEventStore  # noqa: F401
            from willow_substrate.backends.hybrid import HybridRecallBackend  # noqa: F401
            version = metadata.version("willow-substrate")
        except Exception as e:
            return missing, (f"the recall engine (willow-substrate) does not import ({type(e).__name__}: {e}). "
                             "Plain recall is unaffected. Fix: run install.sh again")
        return True, f"the recall engine imports (willow-substrate {version}); the meaning arm is Banana's own embedder"

    def vista_4d():
        from . import vista
        n, need = vista.count(c), vista.min_notes()
        try:
            vista.mint_code()
            code = "mint code present"
        except vista.VistaError as e:
            return None, f"{e}"        # recall works without Vista: notes are simply not grouped
        cur = vista.current(c)
        if cur:
            return True, f"{code}; lattice present: {cur['blobs']} blobs over {cur['notes']} notes ({n} notes now)"
        if n < need:
            return None, f"{code}; no lattice yet, as expected: {n} notes so far and a lattice needs about {need}"
        return None, f"{code}; no lattice yet, and there are {n} notes, enough to mint one: banana vista mint"

    def engrams_4d():
        from . import engram, times
        k = engram.counts(c)
        marks = len(times.landmarks(c))
        if not k["total"]:
            return None, (f"no engrams yet (they are composed by hand when a discussion settles); "
                          f"{marks} landmark{'' if marks == 1 else 's'}")
        return True, (f"{k['heads']} working answer{'' if k['heads'] == 1 else 's'} ({k['total']} engram versions "
                      f"in all, agent label '{config.engram_agent()}'); {marks} landmark{'' if marks == 1 else 's'}")

    def feeder():
        mode = s["BANANA_FEEDER"].strip().lower()
        if mode not in ("plain", "4d", "off"):
            return False, f"BANANA_FEEDER is '{mode}'; it should be plain, 4d or off"
        return True, {"plain": "plain: every third message is grounded by meaning search",
                      "4d": "4d: every third message is grounded by 4D recall",
                      "off": "off: no grounding as you talk"}[mode]

    def voice():
        if not config.is_on("BANANA_VOICE"):
            return None, "off (BANANA_VOICE=off)"
        if not shutil.which("say"):
            return False, "BANANA_VOICE is on but this computer has no 'say' command"
        return True, f"on, voice '{s['BANANA_VOICE_NAME'] or 'system voice'}'"

    def disk():
        free = shutil.disk_usage(str(rt if rt.exists() else rt.parent)).free / 1e9
        return (free >= 1.0), f"{free:.1f} GB free where the memory lives" + ("" if free >= 1.0 else " (low)")

    print(f"Banana doctor. Runtime folder: {rt}")
    check("Python", python)
    check("Settings", runtime)
    check("Java", java)
    check("Neo4j install", neo4j_conf)
    db_ok = check("Database", database)
    if db_ok:
        check("Schema", schema)
    check("Append-only gate", append_only)
    if check("Ollama", ollama) and check("Embedder", embedding) and c is not None:
        check("Meaning search", search)
    check("Feeder", feeder)
    check("4D: engine", engine_4d)
    if db_ok:
        check("4D: Vista", vista_4d)
        check("4D: engrams", engrams_4d)
    check("Voice", voice)
    check("Disk", disk)
    if c is not None:
        c.close()
    bad = sum(1 for r in results if r is False)
    print("All good." if not bad else f"{bad} problem{'s' if bad > 1 else ''} found.")
    return 0 if not bad else 1
