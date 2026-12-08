"""Offline Codex exec JSONL receipt adapter; no model execution or network."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import sqlite3

MAX_TRACE = 2_000_000
MAX_LINE = 1_000_000
MAX_EVENTS = 4096
MAX_RESPONSE = 800_000
DIGEST = re.compile(r"[0-9a-f]{64}")

def require(ok, message):
    if not ok:
        raise ValueError(message)

def unique(pairs):
    obj = {}
    for k, v in pairs:
        require(k not in obj, "duplicate JSON key")
        obj[k] = v
    return obj

def reject_constant(_):
    raise ValueError("nonfinite JSON")

def finite_float(text):
    value = float(text)
    require(math.isfinite(value), "nonfinite JSON")
    return value

def decode(raw):
    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject_constant,
                      parse_float=finite_float)

def read_trace(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        require(stat.S_ISREG(os.fstat(f.fileno()).st_mode), "regular file required")
        raw = f.read(MAX_TRACE + 1)
    require(len(raw) <= MAX_TRACE, "trace exceeds limit")
    return raw

def inspect(raw, exit_code):
    require(type(exit_code) is int and exit_code == 0, "host exit not successful")
    require(type(raw) is bytes and 0 < len(raw) <= MAX_TRACE, "invalid trace size")
    # JSONL records are separated by LF (CRLF is JSON whitespace).
    # Unicode separators within a JSON string are data, not framing.
    lines = raw.decode("utf-8").split("\n")
    if lines[-1] == "":
        lines.pop()
    require(0 < len(lines) <= MAX_EVENTS, "event count exceeds limit")
    state, active, finished, last = "new", {}, set(), None
    count = 0
    for line in lines:
        require(0 < len(line.encode("utf-8")) <= MAX_LINE, "invalid event size")
        event = decode(line)
        require(type(event) is dict, "event object required")
        kind = event.get("type")
        if state == "new":
            require(kind == "thread.started" and type(event.get("thread_id")) is str
                    and bool(event["thread_id"].strip()), "thread start required")
            state = "thread"
        elif state == "thread":
            require(kind == "turn.started", "turn start required")
            state = "turn"
        elif state == "turn" and kind in ("item.started", "item.updated", "item.completed"):
            item = event.get("item")
            require(type(item) is dict, "item object required")
            key, category = item.get("id"), item.get("type")
            require(type(key) is str and 0 < len(key) <= 256, "invalid item id")
            require(category in ("reasoning", "agent_message"), "unapproved item type")
            require(key not in finished, "duplicate completed item")
            if kind == "item.started":
                require(key not in active, "duplicate active item")
                active[key] = category
            elif kind == "item.updated":
                require(active.get(key) == category, "unbound item update")
            else:
                require(key not in active or active[key] == category, "item type changed")
                active.pop(key, None)
                finished.add(key)
                if category == "agent_message":
                    last = item.get("text")
                    require(type(last) is str, "message text required")
                    count += 1
        elif state == "turn" and kind == "turn.completed":
            require(not active and count == 1, "one completed response required")
            state = "done"
        else:
            raise ValueError("unexpected, failed or trailing event")
    require(state == "done", "incomplete turn")
    require(len(last.encode("utf-8")) <= MAX_RESPONSE, "response exceeds limit")
    response = decode(last)
    require(type(response) is dict, "response object required")
    return {"schema": 1, "status": "TRACE_ACCEPTED", "trace_sha256": hashlib.sha256(raw).hexdigest(),
            "events": len(lines), "host_exit_declared": exit_code,
            "model_identity_verified": False, "cost_verified": False,
            "execution_authorized": False}, response

def reviewed(raw, exit_code, reviewed_trace_sha256):
    receipt, response = inspect(raw, exit_code)
    require(type(reviewed_trace_sha256) is str and DIGEST.fullmatch(reviewed_trace_sha256)
            and receipt["trace_sha256"] == reviewed_trace_sha256, "trace review mismatch")
    return receipt, response

def intake(bridge, case_id, plan_sha256, raw, exit_code, reviewed_trace_sha256):
    receipt, response = reviewed(raw, exit_code, reviewed_trace_sha256)
    result = bridge.intake(case_id, plan_sha256, response)
    return {**receipt, "bridge_state": result["state"],
            "builder_id": result.get("builder_id")}

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("inspect", "intake"))
    p.add_argument("trace", type=Path)
    p.add_argument("--host-exit", type=int, required=True)
    p.add_argument("--registry", type=Path)
    p.add_argument("--case")
    p.add_argument("--plan-sha256")
    p.add_argument("--reviewed-trace-sha256")
    a = p.parse_args(argv)
    try:
        raw = read_trace(a.trace)
        if a.mode == "inspect":
            require(not any((a.registry, a.case, a.plan_sha256, a.reviewed_trace_sha256)),
                    "intake arguments not allowed during inspection")
            out, _ = inspect(raw, a.host_exit)
        else:
            require(all((a.registry, a.case, a.plan_sha256, a.reviewed_trace_sha256)),
                    "explicit intake binding required")
            # Existing bridge remains the only authority for approval and code proposal.
            reviewed(raw, a.host_exit, a.reviewed_trace_sha256)
            from .codex_bridge import Bridge
            out = intake(Bridge(a.registry), a.case, a.plan_sha256, raw, a.host_exit,
                         a.reviewed_trace_sha256)
        print(json.dumps(out, sort_keys=True))
        return 0 if out.get("bridge_state", "IMPORTED") == "IMPORTED" else 1
    except (ValueError, OSError, TypeError, KeyError, RecursionError, ImportError, sqlite3.Error):
        print(json.dumps({"status": "BLOCKED"}))
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
