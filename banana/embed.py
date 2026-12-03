"""The embedder: a place on the meaning map for every note.

Uses nomic-embed-text through the Ollama already running on this computer: 768 numbers per text,
made to unit length. The model has two task prefixes: 'search_document: ' for notes and
'search_query: ' for questions. Nothing leaves this computer.
"""
import json
import math
import urllib.error
import urllib.request

from . import config

DIMS = 768
EMBED_VERSION = 1
DOC_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "
MAX_CHARS = 2000


class EmbedError(RuntimeError):
    pass


def unit(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [round(x / n, 6) for x in v]


def _post(path: str, body: dict, timeout: float):
    url = config.get("BANANA_OLLAMA_URL").rstrip("/") + path
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def embed(texts, prefix: str = QUERY_PREFIX, timeout: float = 60.0):
    """Unit vectors for a list of texts."""
    model = config.get("BANANA_EMBED_MODEL")
    inputs = [prefix + (t or "")[:MAX_CHARS] for t in texts]
    try:
        try:
            vecs = _post("/api/embed", {"model": model, "input": inputs}, timeout)["embeddings"]
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            # an older Ollama: one text per call
            vecs = [_post("/api/embeddings", {"model": model, "prompt": t}, timeout)["embedding"]
                    for t in inputs]
    except Exception as e:
        raise EmbedError(
            f"The embedder did not answer ({e}). Is Ollama running, and is the model "
            f"'{model}' pulled? Check with: banana doctor") from e
    if len(vecs) != len(texts) or any(len(v) != DIMS for v in vecs):
        raise EmbedError(f"expected {len(texts)} vectors of {DIMS} numbers")
    return [unit(v) for v in vecs]


def models():
    """Names of the models Ollama has, or raises EmbedError."""
    url = config.get("BANANA_OLLAMA_URL").rstrip("/") + "/api/tags"
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return [m.get("name", "") for m in json.load(r).get("models", [])]
    except Exception as e:
        raise EmbedError(f"Ollama is not answering at {config.get('BANANA_OLLAMA_URL')} ({e})") from e


def has_model() -> bool:
    want = config.get("BANANA_EMBED_MODEL")
    return any(n == want or n.split(":")[0] == want for n in models())


# ---------------------------------------------------------------------------
# Filling in notes that have no embedding yet (the embedder was down when they were written)
# ---------------------------------------------------------------------------
Q_TODO = """
MATCH (p:Passage)
WHERE coalesce(p.kind, '') <> 'frontmatter' AND coalesce(p.embedding_version, 0) < $version
RETURN p.id AS id, coalesce(p.title, '') AS title, coalesce(p.text, '') AS text
"""

Q_SET = """
UNWIND $rows AS r
MATCH (p:Passage {id: r.id})
SET p.embedding = r.v, p.embedding_model = $model, p.embedding_version = $version,
    p.embedded_at = datetime()
"""


def doc_text(title: str, text: str) -> str:
    return (title + "\n\n" + text).strip()


def fill_missing(client, batch: int = 16) -> int:
    todo = client.run(Q_TODO, {"version": EMBED_VERSION})
    done = 0
    for i in range(0, len(todo), batch):
        chunk = todo[i:i + batch]
        vecs = embed([doc_text(r["title"], r["text"]) for r in chunk], DOC_PREFIX)
        client.run(Q_SET, {"rows": [{"id": r["id"], "v": v} for r, v in zip(chunk, vecs)],
                           "model": config.get("BANANA_EMBED_MODEL"), "version": EMBED_VERSION})
        done += len(chunk)
    return done
