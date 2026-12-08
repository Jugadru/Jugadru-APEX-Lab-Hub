"""Read-only Hub publication preflight. No authority to publish or merge."""
import hashlib
import json
import re

REPO = "Jugadru/Jugadru-APEX-Lab-Hub"
SHA = re.compile(r"[0-9a-f]{40}")
BRANCH = re.compile(r"feature/[a-z0-9][a-z0-9_-]{0,63}")

def require(ok, message):
    if not ok:
        raise ValueError(message)

def oid(value):
    require(type(value) is str and SHA.fullmatch(value) and value != "0"*40,
            "exact nonzero SHA required")
    return value

def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True).encode()).hexdigest()

def ref(reader, branch):
    data = reader("/git/ref/heads/" + branch)
    require(data["ref"] == "refs/heads/" + branch and
            data["object"]["type"] == "commit", "ref identity mismatch")
    return oid(data["object"]["sha"])

def inventory(reader, commit):
    c = reader("/git/commits/" + commit)
    require(c["sha"] == commit, "commit identity mismatch")
    tree = oid(c["tree"]["sha"])
    data = reader("/git/trees/" + tree + "?recursive=1")
    require(data["sha"] == tree and data["truncated"] is False
            and type(data["tree"]) is list and len(data["tree"]) <= 20000,
            "incomplete tree")
    entries = {}
    for e in data["tree"]:
        path = e["path"]
        require(type(path) is str and 0 < len(path) <= 4096 and
                all(p not in ("", ".", "..", ".git") for p in path.split("/"))
                and "\x00" not in path and path not in entries, "invalid tree path")
        kind, mode = e["type"], e["mode"]
        require((kind, mode) in {("tree","040000"),("blob","100644"),
                                ("blob","100755"),("blob","120000"),
                                ("commit","160000")}, "unsupported tree entry")
        entries[path] = (kind, mode, oid(e["sha"]))
    return tree, {p:v for p,v in entries.items() if v[0] != "tree"}

def pr_identity(data, number, branch, base, head):
    require(type(number) is int and 0 < number < 10**9 and
            data["number"] == number and data["state"] == "open"
            and data["draft"] is True and data["merged"] is False, "not an open draft")
    for side, name, sha in (("base","main",base),("head",branch,head)):
        e = data[side]
        require(e["repo"]["full_name"] == REPO and e["ref"] == name
                and e["sha"] == sha, "PR identity mismatch")

def observe(reader, base, head, branch, reviewed_paths, pr=None):
    oid(base); oid(head)
    require(base != head and type(branch) is str and BRANCH.fullmatch(branch),
            "isolated feature branch required")
    require(type(reviewed_paths) is list and 0 < len(reviewed_paths) <= 64
            and all(type(p) is str and p for p in reviewed_paths)
            and len(set(reviewed_paths)) == len(reviewed_paths), "invalid reviewed paths")
    require(ref(reader, "main") == base and ref(reader, branch) == head, "stale refs")
    relation = reader("/compare/" + base + "..." + head)
    require(relation["base_commit"]["sha"] == base and
            relation["merge_base_commit"]["sha"] == base and
            relation["status"] == "ahead", "base not ancestor")
    bt, before = inventory(reader, base)
    ht, after = inventory(reader, head)
    changed = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
    require(changed == sorted(reviewed_paths), "reviewed path set mismatch")
    for p in changed:
        require(not p.startswith(".github/") and p != "AGENTS.md" and
                all(v is None or v[:2] == ("blob","100644")
                    for v in (before.get(p), after.get(p))), "protected path or special entry")
    if pr is not None:
        require(type(pr) is int and 0 < pr < 10**9, "invalid PR number")
        pr_identity(reader("/pulls/" + str(pr)), pr, branch, base, head)
    require(ref(reader, branch) == head and ref(reader, "main") == base, "refs moved during observation")
    if pr is not None:
        pr_identity(reader("/pulls/" + str(pr)), pr, branch, base, head)
    result = {"schema":1, "repository":REPO, "base":base, "head":head,
              "branch":branch, "base_tree":bt, "head_tree":ht, "changed":changed,
              "pr":pr, "status":"OBSERVED", "atomic_remote_snapshot":False,
              "merge_authorized":False, "publication_authorized":False}
    return {**result, "sha256":digest(result)}

def inspect_ci(reader, run_id, head, branch):
    """Reuse existing Hub gate, never promote from this observation."""
    from .. import ci_receipt
    return ci_receipt.receipt(run_id, head, branch, reader=reader)

def observe_reviewed_draft(draft, candidate, reader, pr=None):
    """Consume Development.draft output; do not substitute for its registry."""
    from ..development import scope
    require(draft["base"] == "main" and draft["draft"] is True
            and draft["merge_authorized"] is False
            and draft["review_state"] in ("REVIEW", "APPROVED"), "reviewed draft required")
    require(candidate["sha"] == draft["head_sha"] and candidate["branch"] == draft["head"],
            "candidate/draft mismatch")
    paths = scope(candidate["changed"])
    return observe(reader, draft["base_sha"], draft["head_sha"], draft["head"], paths, pr)
