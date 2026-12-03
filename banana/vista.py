"""Vista: notes that sit close together on the meaning map, gathered into blobs.

The clustering is the Vista mint code (a separate MIT project, fetched at a pinned commit by
install.sh and imported read only, never edited): cluster() and build_vistas(). HDBSCAN (minimum
cluster 2, minimum samples 1) over unit vectors; a blob's centre mu is the normalised mean of its
notes; its spread sigma is the RMS cosine distance (floors 0.08, and 0.30 for a blob of one); a
note's weight in its blob is exp(-d^2 / 2 sigma^2). Three things are Banana's own:

  time    a blob's extent comes from when its notes happened. Time is a label: it never enters
          the centre or the clustering.
  weight  importance = ln(1 + distinct notes); freshness = the newest note's happened_end, a
          label and tie-breaker only. No calendar fade. The mint code's own calendar weight is
          kept beside it as alpha_calendar, for comparison only.
  name    "Gaussian-weighted", not a fitted splat.

Blobs do not retrieve. 4D recall finds notes by meaning and by words, then uses the blobs to
group what it found, so a restatement and the discussion behind it arrive as one answer.

A lattice minted from a handful of notes means nothing: every note would be its own blob. So
the mint refuses below BANANA_VISTA_MIN_NOTES (default 50) and says so.

  banana vista status          is there a lattice, and how many notes are waiting for a blob
  banana vista mint            mint a new lattice; the last one is kept and marked superseded
  banana vista mint --dry-run  mint in memory and report, write nothing
  banana vista assign          place notes written since the mint into the current lattice: the
                               nearest blob when within two spreads of its centre, else a new
                               blob of one; centres and spreads stay as minted

Assign also runs by itself, at the start and the end of a session, whenever a lattice exists
(BANANA_VISTA_AUTO=off stops that). Minting never runs by itself.
"""
import datetime as dt
import hashlib
import importlib.util
import math
import statistics
import sys
import types
from collections import Counter

from . import config

AGENT = "Banana-Vista"
LATTICE = "(:VistaLattice {member_kind: 'Passage', status: 'current'})"
ELIGIBLE = """p.status = 'current' AND NOT EXISTS { (:Passage)-[:SUPERSEDES]->(p) }
  AND coalesce(p.kind, '') <> 'frontmatter' AND p.embedding IS NOT NULL"""


class VistaError(RuntimeError):
    pass


def min_notes() -> int:
    try:
        return max(2, int(config.get("BANANA_VISTA_MIN_NOTES") or 50))
    except ValueError:
        return 50


def mint_code():
    """The Vista mint module, loaded from its file without running its own command line."""
    path = config.vista_mint_path()
    if not path.exists():
        raise VistaError(f"The Vista mint code is not installed (nothing at {path}). Run install.sh again; "
                         "see 'The 4D layer' in the README.")
    try:
        import numpy  # noqa: F401
        import sklearn  # noqa: F401
    except ImportError as e:
        raise VistaError(f"Vista needs numpy and scikit-learn ({e}). Run install.sh again.") from e
    sys.dont_write_bytecode = True
    path_before = list(sys.path)
    stub = "cwb" not in sys.modules
    if stub:
        sys.modules["cwb"] = types.ModuleType("cwb")     # the mint code imports this only for its own main()
    try:
        spec = importlib.util.spec_from_file_location("vista_mint_buckets", str(path))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = path_before                        # leave the path as it was found
        if stub:
            del sys.modules["cwb"]
    return module


Q_COUNT = f"MATCH (p:Passage) WHERE {ELIGIBLE} RETURN count(p) AS n"

Q_NOTES = f"""
MATCH (p:Passage)
WHERE {ELIGIBLE}
RETURN p.id AS id, coalesce(p.title, '') AS title, p.source_file AS f, p.embedding AS v,
       p.happened_start AS hs, p.happened_end AS he, p.happened_kind AS kind, p.written_by AS wb
ORDER BY p.id SKIP $skip LIMIT $limit
"""

Q_LINKS = f"""
MATCH (p:Passage)
WHERE {ELIGIBLE}
OPTIONAL MATCH (p)-[:ABOUT]->(t:Topic)
OPTIONAL MATCH (p)-[:NAMES_LANDMARK]->(l:Landmark)
RETURN p.id AS id, collect(DISTINCT t.name) AS topics, collect(DISTINCT l.name) AS landmarks
"""

Q_LATTICE = """
OPTIONAL MATCH (old:VistaLattice {member_kind: 'Passage', status: 'current'})
WITH collect(old) AS olds
MERGE (lat:VistaLattice {id: $id})
ON CREATE SET lat += $props, lat.created = datetime(), lat.status = 'current'
WITH lat, olds
UNWIND (CASE WHEN size(olds) = 0 THEN [null] ELSE olds END) AS old
FOREACH (_ IN CASE WHEN old IS NOT NULL AND old <> lat THEN [1] ELSE [] END |
  MERGE (lat)-[:SUPERSEDES]->(old)
  SET old.status = 'superseded')
"""

Q_VISTAS = """
UNWIND $rows AS r
MERGE (v:Vista:PassageVista {id: r.id})
ON CREATE SET v += r.props, v.agent = $agent, v.written_at = datetime()
WITH v, r
MATCH (lat:VistaLattice {id: r.lattice})
MERGE (v)-[:IN_LATTICE]->(lat)
"""

Q_MEMBERS = """
UNWIND $rows AS r
MATCH (p:Passage {id: r.pid})
MATCH (v:PassageVista {id: r.vid})
MERGE (p)-[m:MEMBER_OF {lattice: r.lattice}]->(v)
ON CREATE SET m.weight = r.weight, m.cos_dist = r.cos_dist
"""

Q_WAY_TOPIC = """
UNWIND $rows AS r
MATCH (v:PassageVista {id: r.vid})
MATCH (w:Topic {name: r.name, scope: $scope})
MERGE (v)-[h:HAS_WAYPOINT {kind: r.kind}]->(w)
ON CREATE SET h.mass = r.mass, h.members = r.members
"""

Q_WAY_LANDMARK = """
UNWIND $rows AS r
MATCH (v:PassageVista {id: r.vid})
MATCH (w:Landmark {name: r.name, scope: $scope})
MERGE (v)-[h:HAS_WAYPOINT {kind: r.kind}]->(w)
ON CREATE SET h.mass = r.mass, h.members = r.members
"""

Q_CURRENT = f"""
MATCH (lat{LATTICE[1:]}
OPTIONAL MATCH (v:PassageVista)-[:IN_LATTICE]->(lat)
RETURN lat.id AS id, toString(lat.created) AS created, lat.notes AS notes, count(v) AS blobs,
       sum(CASE WHEN v.is_singleton THEN 1 ELSE 0 END) AS singles
"""

Q_UNASSIGNED = f"""
MATCH (lat{LATTICE[1:]}
MATCH (p:Passage)
WHERE {ELIGIBLE}
  AND NOT EXISTS {{ MATCH (p)-[:MEMBER_OF {{lattice: lat.id}}]->(:PassageVista) }}
RETURN lat.id AS lattice, p.id AS id, coalesce(p.title, '') AS title, p.source_file AS f, p.embedding AS v
"""

Q_CENTRES = """
MATCH (v:PassageVista)-[:IN_LATTICE]->(:VistaLattice {id: $lat})
RETURN v.id AS id, v.mu AS mu, v.sigma AS sigma
"""

Q_ASSIGN = """
UNWIND $rows AS r
MATCH (p:Passage {id: r.pid})
MATCH (v:PassageVista {id: r.vid})
MERGE (p)-[m:MEMBER_OF {lattice: r.lattice}]->(v)
ON CREATE SET m.weight = r.weight, m.cos_dist = r.cos_dist, m.assigned = 'incremental', m.assigned_at = datetime()
"""

Q_BLOB_STATS = """
MATCH (v:PassageVista {id: $vid})<-[:MEMBER_OF]-(p:Passage {status: 'current'})
RETURN p.source_file AS f, p.happened_start AS hs, p.happened_end AS he, p.happened_kind AS kind
"""

Q_STATS = """
MATCH (v:PassageVista {id: $vid})
SET v.member_count = $n, v.distinct_sources = $src, v.importance = $imp, v.time_start = $ts, v.time_end = $te,
    v.freshness = $fr, v.time_known = $tk, v.sources = $sources, v.stats_at = datetime()
"""


def parse(s):
    try:
        return dt.datetime.fromisoformat(s) if s else None
    except ValueError:
        return None


def count(client) -> int:
    return client.run(Q_COUNT, read_only=True)[0]["n"]


def current(client):
    rows = client.run(Q_CURRENT, read_only=True)
    return rows[0] if rows and rows[0]["id"] else None


def load(client):
    rows, skip = [], 0
    while True:
        page = client.run(Q_NOTES, {"skip": skip, "limit": 800}, read_only=True)
        rows += page
        skip += len(page)
        if len(page) < 800:
            break
    links = {r["id"]: r for r in client.run(Q_LINKS, read_only=True)}
    return rows, links


def build(rows: list, links: dict) -> list:
    import numpy as np
    mb = mint_code()
    matrix = np.array([r["v"] for r in rows], dtype=np.float32)
    matrix /= np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-9)
    entries = []
    for r in rows:
        t = parse(r["he"]) or parse(r["wb"]) or dt.datetime(2000, 1, 1)
        entries.append({"path": r["id"], "name": r["title"] or r["id"], "fm_name": r["title"] or r["id"],
                        "type": "note", "mtime": t.timestamp()})
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", FutureWarning)     # the clustering library's notes to its own callers
        labels = mb.cluster(matrix)
    vistas = mb.build_vistas(matrix, entries, labels)
    by_id = {r["id"]: r for r in rows}
    out = []
    for v in vistas:
        ms = [by_id[m["path"]] for m in v["members"]]
        sources = sorted({m["f"] for m in ms})
        known = [m for m in ms if m["kind"] in ("stated", "inferred") and m["hs"]]
        n = len(ms)
        topics, marks = Counter(), Counter()
        for m in ms:
            lk = links.get(m["id"], {})
            topics.update(set(lk.get("topics") or []))
            marks.update(set(lk.get("landmarks") or []))
        way = [("topic", k, c) for k, c in topics.items()] + [("landmark", k, c) for k, c in marks.items()]
        out.append(dict(
            slug=v["slug"], mu=[round(float(x), 6) for x in v["mu"]], sigma=round(v["sigma"], 6),
            alpha_calendar=round(v["alpha"], 6), is_singleton=n == 1,
            importance=round(math.log1p(len(sources)), 6), distinct_sources=len(sources), member_count=n,
            time_start=min(m["hs"] for m in known) if known else None,
            time_end=max((m["he"] for m in ms if m["he"]), default=None),
            freshness=max((m["he"] for m in known), default=None),
            time_known=round(len(known) / n, 3),
            centroid_id=v["centroid_path"], centroid_title=v["centroid_name"], sources=sources[:12],
            members=[dict(pid=m["path"], weight=round(m["weight"], 6), cos_dist=round(m["cos_dist"], 6))
                     for m in v["members"]],
            waypoints=[dict(kind=k, name=nm, members=c, mass=round(c / n, 4)) for k, nm, c in way]))
    return out


def report(blobs: list, rows: list) -> list:
    n = len(rows)
    singles = [b for b in blobs if b["is_singleton"]]
    multi = sorted((b for b in blobs if not b["is_singleton"]), key=lambda b: -b["member_count"])
    lines = [f"blobs: {len(blobs)} from {n} notes; blobs of one: {100 * len(singles) / len(blobs):.1f}% of blobs, "
             f"{100 * len(singles) / n:.1f}% of notes"]
    if multi:
        sizes = [b["member_count"] for b in multi]
        lines.append(f"blobs of two or more: {len(multi)}, median size {statistics.median(sizes)}, largest {sizes[0]}; "
                     f"spread (sigma) median {statistics.median(b['sigma'] for b in multi):.3f}")
        lines.append("largest blobs:")
        for b in multi[:8]:
            lines.append(f"  {b['member_count']:4} notes, sigma {b['sigma']:.3f}, "
                         f"{(b['time_start'] or '?')[:10]}..{(b['time_end'] or '?')[:10]}  {b['centroid_title'][:60]}")
    return lines


def write(client, blobs: list, rows: list) -> str:
    ids = sorted(r["id"] for r in rows)
    lat = f"notes-{config.now():%Y%m%d}-{hashlib.sha1('|'.join(ids).encode()).hexdigest()[:8]}"
    client.run(Q_LATTICE, {"id": lat, "props": dict(
        member_kind="Passage", scope=config.SCOPE, agent=AGENT, notes=len(rows),
        method="Vista mint: HDBSCAN(min_cluster_size=2, min_samples=1, eom) on unit vectors; "
               "mu = normalised mean; sigma = RMS cosine distance, floors 0.08 / 0.30; weight exp(-d^2/2sigma^2)",
        weight="importance = ln(1 + distinct notes); freshness = newest happened_end, a label only",
        embed_model=f"{config.get('BANANA_EMBED_MODEL')} (768, search_document:)",
        name_note="Gaussian-weighted, not fitted")})
    vrows = []
    for b in blobs:
        props = {k: b[k] for k in ("slug", "mu", "sigma", "alpha_calendar", "is_singleton", "importance",
                                   "distinct_sources", "member_count", "time_start", "time_end", "freshness",
                                   "time_known", "centroid_id", "centroid_title", "sources")}
        props["lattice"] = lat
        vrows.append(dict(id=f"{lat}:{b['slug']}", lattice=lat, props=props))
    for i in range(0, len(vrows), 200):
        client.run(Q_VISTAS, {"rows": vrows[i:i + 200], "agent": AGENT})
    mrows = [dict(pid=m["pid"], vid=f"{lat}:{b['slug']}", lattice=lat, weight=m["weight"], cos_dist=m["cos_dist"])
             for b in blobs for m in b["members"]]
    for i in range(0, len(mrows), 500):
        client.run(Q_MEMBERS, {"rows": mrows[i:i + 500]})
    wrows = [dict(vid=f"{lat}:{b['slug']}", **w) for b in blobs for w in b["waypoints"]]
    for q, kind in ((Q_WAY_TOPIC, "topic"), (Q_WAY_LANDMARK, "landmark")):
        sel = [w for w in wrows if w["kind"] == kind]
        for i in range(0, len(sel), 500):
            client.run(q, {"rows": sel[i:i + 500], "scope": config.SCOPE})
    return lat


def mint(client, dry_run: bool = False):
    """Returns (ok, text). Refuses, with the reason, when there are too few notes."""
    n, need = count(client), min_notes()
    if n < need:
        some = "no notes" if n == 0 else f"only {n} note{'' if n == 1 else 's'}"
        return False, (f"Not minting: there are {some} with a place on the meaning map, and a Vista lattice "
                       f"needs about {need}. Clustering so few would make nearly every note a blob of its own, "
                       "which tells you nothing. Recall works without a lattice; mint when the memory has grown. "
                       "(The threshold is BANANA_VISTA_MIN_NOTES.)")
    rows, links = load(client)
    blobs = build(rows, links)
    lines = report(blobs, rows)
    if dry_run:
        return True, "\n".join(lines + ["dry run: nothing written"])
    lat = write(client, blobs, rows)
    return True, "\n".join(lines + [f"minted: lattice {lat} ({len(blobs)} blobs over {len(rows)} notes)"])


def assign(client) -> str:
    """Place notes written since the mint into the current lattice, without moving any centre."""
    if not current(client):
        return "There is no Vista lattice yet, so there is nothing to place notes into. See: banana vista status"
    rows = client.run(Q_UNASSIGNED, read_only=True)
    if not rows:
        return "assign: every current note already has a blob in the current lattice"
    import numpy as np
    lat = rows[0]["lattice"]
    cs = client.run(Q_CENTRES, {"lat": lat}, read_only=True)
    mu = np.array([r["mu"] for r in cs], dtype=np.float32)
    sig = np.array([r["sigma"] for r in cs], dtype=np.float32)
    joined, new_blobs, touched, lines = [], [], set(), []
    for r in rows:
        v = np.array(r["v"], dtype=np.float32)
        v /= max(float(np.linalg.norm(v)), 1e-9)
        cos = mu @ v
        j = int(np.argmax(cos))
        d = float(1.0 - cos[j])
        if d <= 2.0 * float(sig[j]):
            w = float(np.exp(-(d ** 2) / (2.0 * float(sig[j]) ** 2 + 1e-9)))
            joined.append(dict(pid=r["id"], vid=cs[j]["id"], lattice=lat, weight=round(w, 6), cos_dist=round(d, 6)))
            touched.add(cs[j]["id"])
            lines.append(f"  joins {cs[j]['id'].split(':', 1)[1][:44]:44} d={d:.3f} (2 sigma {2 * sig[j]:.3f})  {r['title'][:50]}")
        else:
            slug = "b_" + "".join(ch for ch in r["title"].lower() if ch.isalnum() or ch == "-")[:40] + "_" + \
                   hashlib.sha1(r["id"].encode()).hexdigest()[:8]
            vid = f"{lat}:{slug}"
            props = dict(slug=slug, lattice=lat, mu=[round(float(x), 6) for x in v], sigma=0.30,
                         is_singleton=True, centroid_id=r["id"], centroid_title=r["title"], assigned="incremental")
            new_blobs.append(dict(id=vid, lattice=lat, props=props))
            joined.append(dict(pid=r["id"], vid=vid, lattice=lat, weight=1.0, cos_dist=0.0))
            touched.add(vid)
            lines.append(f"  own blob (nearest d={d:.3f} > 2 sigma {2 * sig[j]:.3f})  {r['title'][:50]}")
    if new_blobs:
        client.run(Q_VISTAS, {"rows": new_blobs, "agent": AGENT})
    client.run(Q_ASSIGN, {"rows": joined})
    for vid in sorted(touched):
        ms = client.run(Q_BLOB_STATS, {"vid": vid}, read_only=True)
        known = [m for m in ms if m["kind"] in ("stated", "inferred") and m["hs"]]
        srcs = sorted({m["f"] for m in ms})
        client.run(Q_STATS, dict(
            vid=vid, n=len(ms), src=len(srcs), imp=round(math.log1p(len(srcs)), 6),
            ts=min((m["hs"] for m in known), default=None), te=max((m["he"] for m in ms if m["he"]), default=None),
            fr=max((m["he"] for m in known), default=None), tk=round(len(known) / max(len(ms), 1), 3),
            sources=srcs[:12]))
    lines.append(f"assign: {len(joined)} note{'' if len(joined) == 1 else 's'} placed in lattice {lat} "
                 f"({len(new_blobs)} in a blob of their own)")
    return "\n".join(lines)


def auto_assign(client) -> str:
    """Place waiting notes into the lattice that exists, for the hooks. It never mints: with no
    lattice it does nothing. Returns one short word for the hook log."""
    if not config.is_on("BANANA_VISTA_AUTO"):
        return "off"
    if not current(client):
        return "no lattice"
    waiting = len(client.run(Q_UNASSIGNED, read_only=True))
    if not waiting:
        return "nothing waiting"
    try:
        import numpy  # noqa: F401
    except ImportError:
        return f"{waiting} waiting, numpy missing"
    assign(client)
    return f"placed {waiting}"


def status(client) -> str:
    n, need = count(client), min_notes()
    cur = current(client)
    if not cur:
        if n < need:
            return (f"No Vista lattice yet, and that is as it should be: {n} note{'' if n == 1 else 's'} so far, "
                    f"and a lattice needs about {need}. Recall works without one.")
        return f"No Vista lattice yet. There are {n} notes, enough to mint one: banana vista mint"
    waiting = len(client.run(Q_UNASSIGNED, read_only=True))
    line = (f"Vista lattice {cur['id']}: {cur['blobs']} blobs ({cur['singles']} of one note) over "
            f"{cur['notes']} notes, minted {(cur['created'] or '')[:16].replace('T', ' ')} UTC.")
    if waiting:
        line += f" {waiting} note{'' if waiting == 1 else 's'} written since have no blob yet: banana vista assign"
    return line
