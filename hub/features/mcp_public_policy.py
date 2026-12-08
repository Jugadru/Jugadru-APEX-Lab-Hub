"""Public-only MCP 2025-06-18 stdio sidecar; no execution or registry access."""
import argparse
import json
import math
import re
import signal
import sys

from .. import foundation

VERSION = "2025-06-18"
MAX_LINE = 16384
MAX_MESSAGES = 32
VERSION_PATTERN = r"^[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}(?![\s\S])"
CAP_PATTERN = r"^[a-z][a-z0-9_.-]{0,79}(?![\s\S])"
BOOL = {"type": "boolean"}
NO_ARGS = {"type": "object", "properties": {}, "additionalProperties": False}

def object_schema(properties):
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}

CATALOG = object_schema({
    "supported_foundation_versions": {"type": "array", "items": {"type": "string"}},
    "mapped_capability_ids": {"type": "array", "items": {"type": "string"}},
    "context_release_available_here": BOOL, "execution_authorized": BOOL,
    "remote_access": BOOL})
CHECK = object_schema({
    "version_supported": BOOL, "mapping_declared": BOOL,
    "registry_verified": BOOL, "execution_authorized": BOOL})
TOOLS = [
    {"name": "apex_public_capabilities",
     "description": "Read integrated Hub Foundation policy only, not live readiness.",
     "inputSchema": NO_ARGS, "outputSchema": CATALOG},
    {"name": "apex_foundation_compatibility",
     "description": "Check version and mapping ID against local reviewed policy; no execution.",
     "inputSchema": object_schema({
         "version": {"type": "string", "pattern": VERSION_PATTERN, "maxLength": 11},
         "capability": {"type": "string", "pattern": CAP_PATTERN, "maxLength": 80}}),
     "outputSchema": CHECK},
]
for tool in TOOLS:
    tool["annotations"] = {"readOnlyHint": True, "destructiveHint": False,
                           "idempotentHint": True, "openWorldHint": False}

def pairs(items):
    out = {}
    for k, v in items:
        if k in out:
            raise ValueError("duplicate key")
        out[k] = v
    return out

def invalid(_):
    raise ValueError("nonfinite JSON")

def finite(value):
    n = float(value)
    if not math.isfinite(n):
        raise ValueError("nonfinite JSON")
    return n

def matches(value, pattern):
    return type(value) is str and re.fullmatch(pattern, value) is not None

def call(name, args):
    if type(args) is not dict:
        raise ValueError("invalid arguments")
    if name == TOOLS[0]["name"] and not args:
        return {"supported_foundation_versions": sorted(foundation.VERSIONS),
                "mapped_capability_ids": sorted(foundation.ADAPTERS),
                "context_release_available_here": False,
                "execution_authorized": False, "remote_access": False}
    if (name == TOOLS[1]["name"] and set(args) == {"version", "capability"}
            and matches(args["version"], VERSION_PATTERN)
            and matches(args["capability"], CAP_PATTERN)):
        return {"version_supported": args["version"] in foundation.VERSIONS,
                "mapping_declared": args["capability"] in foundation.ADAPTERS,
                "registry_verified": False, "execution_authorized": False}
    raise ValueError("unknown tool or invalid arguments")

def send(writer, rid, result=None, error=None):
    obj = {"jsonrpc": "2.0", "id": rid}
    if error:
        obj["error"] = {"code": error[0], "message": error[1]}
    else:
        obj["result"] = result
    writer.write(json.dumps(obj, ensure_ascii=True, separators=(",", ":")).encode()+b"\n")
    writer.flush()

def serve(reader, writer):
    phase, seen = "NEW", set()
    for _ in range(MAX_MESSAGES):
        raw = reader.readline(MAX_LINE+1)
        if not raw or len(raw) > MAX_LINE or not raw.endswith(b"\n"):
            return
        try:
            v = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs,
                           parse_constant=invalid, parse_float=finite)
        except (ValueError, RecursionError):
            send(writer, None, error=(-32700, "Parse error"))
            continue
        if (type(v) is not dict or set(v)-{"jsonrpc", "id", "method", "params"}
                or v.get("jsonrpc") != "2.0" or type(v.get("method")) is not str):
            send(writer, None, error=(-32600, "Invalid request"))
            continue
        method, params = v["method"], v.get("params", {})
        if "id" not in v:
            if (method == "notifications/initialized" and phase == "INITIALIZED"
                    and type(params) is dict and not (set(params)-{"_meta"})
                    and type(params.get("_meta", {})) is dict):
                phase = "READY"
            continue
        rid = v["id"]
        if not ((type(rid) is str and 0 < len(rid) <= 100)
                or (type(rid) is int and abs(rid) <= 2**53-1)):
            send(writer, None, error=(-32600, "Invalid id"))
            continue
        if rid in seen:
            send(writer, rid, error=(-32600, "Duplicate id"))
            continue
        seen.add(rid)
        error, result = None, None
        if type(params) is not dict or ("_meta" in params and type(params["_meta"]) is not dict):
            error = (-32602, "Invalid params")
        else:
            params = {k: x for k, x in params.items() if k != "_meta"}
            if method == "initialize" and phase == "NEW":
                info = params.get("clientInfo")
                if (set(params) != {"protocolVersion", "capabilities", "clientInfo"}
                        or not matches(params["protocolVersion"], r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
                        or type(params["capabilities"]) is not dict or type(info) is not dict
                        or not all(type(info.get(k)) is str and 0 < len(info[k]) <= 200
                                   for k in ("name", "version"))):
                    error = (-32602, "Invalid initialize")
                else:
                    phase = "INITIALIZED"
                    result = {"protocolVersion": VERSION, "capabilities": {"tools": {"listChanged": False}},
                              "serverInfo": {"name": "apex-public-policy", "version": "0.1.0"}}
            elif method == "ping" and not params:
                result = {}
            elif phase != "READY":
                error = (-32002, "Initialize first")
            elif method == "tools/list" and not params:
                result = {"tools": TOOLS}
            elif method == "tools/call":
                try:
                    if set(params)-{"name", "arguments"}:
                        raise ValueError("invalid call")
                    payload = call(params.get("name"), params.get("arguments", {}))
                    result = {"content": [{"type": "text", "text": json.dumps(payload, sort_keys=True)}],
                              "structuredContent": payload, "isError": False}
                except ValueError:
                    error = (-32602, "Unknown tool or invalid arguments")
            elif method in ("initialize", "ping", "tools/list"):
                error = (-32602, "Invalid params or phase")
            else:
                error = (-32601, "Method not found")
        send(writer, rid, result, error)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--public-metadata-only", required=True, action="store_true")
    p.parse_args()
    signal.alarm(60)
    try:
        serve(sys.stdin.buffer, sys.stdout.buffer)
    except OSError:
        return 2
    finally:
        signal.alarm(0)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
