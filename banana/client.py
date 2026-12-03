"""The one door to Banana's database.

Every part of Banana reaches the graph through GraphClient.run(). Nothing else in this repo
imports the neo4j driver. The client does three things:

  1. It connects only to this computer (127.0.0.1) with the settings in RUNTIME/.env.
  2. It is append-only. A query that would delete, drop or strip anything is refused before it
     is sent. A memory is corrected by writing a new note that supersedes the old one.
  3. It stamps who asked and when onto the parameters of every query, for provenance.

The gate is a guard against mistakes, not a security wall: Neo4j Community has no user roles,
so someone who opens the database by another route can still delete. Keep values such as note
text in parameters, never pasted into the query, or a note that says "delete" will be refused.
"""
import datetime as dt
import re
import uuid

from . import config

FORBIDDEN = [
    (re.compile(r"\bDETACH\b", re.I), "DETACH"),
    (re.compile(r"\bDELETE\b", re.I), "DELETE"),
    (re.compile(r"\bREMOVE\b", re.I), "REMOVE"),
    (re.compile(r"\bDROP\b", re.I), "DROP"),
    (re.compile(r"\bCALL\s+dbms\b", re.I), "CALL dbms"),
    (re.compile(r"\bLOAD\s+CSV\b", re.I), "LOAD CSV"),
    (re.compile(r"\bapoc\.", re.I), "apoc"),
]
WRITE_WORDS = re.compile(r"\b(CREATE|MERGE|SET|FOREACH)\b", re.I)


class GateError(ValueError):
    """The append-only gate refused a query."""


def check_append_only(query: str) -> None:
    for rx, word in FORBIDDEN:
        if rx.search(query):
            raise GateError(
                f"Refused: {word} is not allowed. Banana's memory is append-only; "
                "correct a note with 'banana supersede' instead.")


def check_read_only(query: str) -> None:
    check_append_only(query)
    if WRITE_WORDS.search(query):
        raise GateError("Refused: this command only reads.")


class GraphClient:
    def __init__(self, agent_id: str = config.AGENT, timeout: float = 10.0):
        s = config.settings()
        if not s["BANANA_DB_PASSWORD"]:
            raise ConnectionError(
                f"No database password in {config.env_path()}. Run install.sh first.")
        self.agent_id = agent_id
        self.uri = config.bolt_uri()
        from neo4j import GraphDatabase
        kwargs = dict(auth=(s["BANANA_DB_USER"], s["BANANA_DB_PASSWORD"]),
                      connection_timeout=timeout, max_transaction_retry_time=timeout)
        try:
            self.driver = GraphDatabase.driver(self.uri, notifications_min_severity="OFF", **kwargs)
        except Exception:      # an older driver without the notifications setting
            self.driver = GraphDatabase.driver(self.uri, **kwargs)

    def close(self) -> None:
        self.driver.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _provenance(self, parameters) -> dict:
        stamp = {
            "_created_by": self.agent_id,
            "_created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "_request_id": str(uuid.uuid4()),
        }
        return {**stamp, **(parameters or {})}

    def run(self, query: str, parameters=None, read_only: bool = False) -> list:
        """Run one Cypher query through the gate and return the rows as plain dicts."""
        if read_only:
            check_read_only(query)
        else:
            check_append_only(query)
        try:
            with self.driver.session() as session:
                return [record.data() for record in session.run(query, self._provenance(parameters))]
        except GateError:
            raise
        except Exception as e:
            name = type(e).__name__
            if name in ("ServiceUnavailable", "SessionExpired", "ConnectionRefusedError"):
                raise ConnectionError(
                    f"The database is not answering at {self.uri}. Try: banana db start") from e
            if name == "AuthError":
                raise ConnectionError(
                    f"The database refused the password in {config.env_path()}.") from e
            raise

    def ping(self) -> bool:
        return self.run("RETURN 1 AS ok", read_only=True)[0]["ok"] == 1
