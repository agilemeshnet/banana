#!/usr/bin/env python3
"""Prove that 4D recall never reaches an outside embedding service.

The recall engine can use a hosted embedder (Voyage) when the environment both opts in and
holds a key. Banana must never let it. This test sets the opt-in and a dummy key, the very
conditions under which the engine would go looking, then runs 4D recall and the 4D feeder while
recording every network name looked up and every connection opened. It passes only if:
  - every connection went to this computer (the database and Ollama);
  - the engine's word backend holds the empty dense arm Banana passed in;
  - the meaning arm is Banana's own (the local embedder and the graph's own index);
  - the engine's Voyage module was never even imported.

  BANANA_RUNTIME=/path/to/test-runtime $BANANA_RUNTIME/venv/bin/python tests/no_outside_embedder.py "a question"
"""
import os
import socket
import sys
from pathlib import Path

os.environ["VOYAGE_API_KEY"] = "dummy-key-for-the-test-not-real"
os.environ["WILLOW_ALLOW_VOYAGE"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

LOCAL = {"127.0.0.1", "localhost", "::1"}
seen = []

_getaddrinfo, _connect, _connect_ex = socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex


def host_of(address):
    return address[0] if isinstance(address, tuple) else str(address)


def getaddrinfo(host, *args, **kwargs):
    seen.append(("lookup", str(host)))
    return _getaddrinfo(host, *args, **kwargs)


def connect(self, address):
    seen.append(("connect", host_of(address)))
    return _connect(self, address)


def connect_ex(self, address):
    seen.append(("connect", host_of(address)))
    return _connect_ex(self, address)


socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex = getaddrinfo, connect, connect_ex

from banana import recall4d  # noqa: E402
from banana.client import GraphClient  # noqa: E402
from willow_substrate.backends.factory import voyage_opted_in  # noqa: E402

question = sys.argv[1] if len(sys.argv) > 1 else "what do I know"
fails = []


def check(name, ok):
    print(f"{'ok  ' if ok else 'FAIL'}  {name}")
    if not ok:
        fails.append(name)


with GraphClient() as client:
    gc, store, words, arm = recall4d.engine(client)
    if words is None:
        print("The memory is empty: load some notes first, or this test proves nothing.")
        sys.exit(1)
    events, note = recall4d.fused(store, words, arm, question, 40)
    lines = recall4d.feed(client, question, k=3, floor=0.0)
    print(f"4D recall ran: {len(events)} results for \"{question}\"; the 4D feeder gave {len(lines)} lines")

hosts = sorted({h for _, h in seen})
outside = [h for h in hosts if h not in LOCAL]
check("the engine was opted in to Voyage and a key was set (the conditions it would act on)",
      voyage_opted_in() and bool(os.environ.get("VOYAGE_API_KEY")))
check(f"network activity was recorded ({len(seen)} lookups and connections)", len(seen) > 0)
check(f"every lookup and connection went to this computer: {', '.join(hosts)}", not outside)
check("the engine's word backend holds Banana's empty dense arm", isinstance(words.dense, recall4d.NoDense))
check("the meaning arm is Banana's own embedder and index", isinstance(arm, recall4d.OwnDense) and bool(arm.qvec))
check("the engine's Voyage module was never imported", "willow_substrate.backends.vista_voyage" not in sys.modules)
check("the recall itself returned results", len(events) > 0 and not note)
print("no outside embedder: " + ("PROVED" if not fails else f"NOT proved ({len(fails)} failed)"))
sys.exit(1 if fails else 0)
