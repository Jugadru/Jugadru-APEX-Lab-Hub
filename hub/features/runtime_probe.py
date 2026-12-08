"""Bounded Linux runtime diagnostics. Fixed probes only; not a security sandbox."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import uuid

MODES = ("ok", "exit", "wall", "output", "memory", "cpu", "descendant")
CAP = 65536
WORKER = r"""
import ctypes, os, resource, signal, subprocess, sys, time
# Linux parent-death notification; check expected parent after registration
# to close the launch race. Only this probe's dedicated session is killed.
def parent_lost(*_):
    os.killpg(os.getpgrp(), signal.SIGKILL)
signal.signal(signal.SIGTERM, parent_lost)
libc = ctypes.CDLL(None, use_errno=True)
if libc.prctl(1, signal.SIGTERM, 0, 0, 0) != 0:
    sys.exit(74)
if os.getppid() != int(sys.argv[2]):
    parent_lost()
resource.setrlimit(resource.RLIMIT_AS, (128*1048576,)*2)
resource.setrlimit(resource.RLIMIT_CPU, (1,2))
resource.setrlimit(resource.RLIMIT_FSIZE, (65536,)*2)
resource.setrlimit(resource.RLIMIT_CORE, (0,0))
signal.signal(signal.SIGXCPU, signal.SIG_DFL)
signal.signal(signal.SIGXFSZ, signal.SIG_DFL)
signal.alarm(6)
mode = sys.argv[1]
if mode == "ok":
    print(6*7)
elif mode == "exit":
    sys.exit(17)
elif mode == "wall":
    time.sleep(5)
elif mode == "output":
    os.write(1, b"x"*131072)
    os.write(1, b"x")
elif mode == "memory":
    try:
        bytearray(192*1048576)
    except MemoryError:
        sys.exit(73)
elif mode == "cpu":
    while True:
        pass
elif mode == "descendant":
    child = "import signal,time; signal.alarm(5); f=open('heartbeat','ab',buffering=0); exec('while True:\\n f.write(b\\\"x\\\"); time.sleep(.03)')"
    subprocess.Popen([sys.executable,"-I","-S","-c",child])
    time.sleep(5)
"""

def digest(data):
    return hashlib.sha256(data).hexdigest()

def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()

def seal(obj):
    return {**obj, "sha256": digest(canonical(obj))}

def publish(path, obj):
    # Exclusive immutable publication; temp file on the same filesystem.
    fd, tmp = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(canonical(seal(obj))+b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.link(tmp, path)
        dfd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        os.unlink(tmp)

@contextmanager
def locked(case):
    fd = os.open(case/"lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)

def start(case, mode, wall):
    if mode not in MODES or type(wall) is not int or not 1 <= wall <= 4:
        raise ValueError("invalid fixed probe")
    if (case/"result.json").exists():
        raise ValueError("already terminal")
    data = {"schema":1,"case":case.name,"state":"RUNNING","mode":mode,
            "wall_seconds":wall,"worker_sha256":digest(WORKER.encode()),
            "source_sha256":digest(Path(__file__).read_bytes())}
    publish(case/"start.json", data)
    return seal(data)

def read_start(case):
    with (case/"start.json").open("rb") as f:
        raw = f.read(8193)
    if len(raw) > 8192:
        raise ValueError("oversized checkpoint")
    row = json.loads(raw)
    if row.get("case") != case.name or row.get("state") != "RUNNING" or row != seal(
            {k:v for k,v in row.items() if k!="sha256"}):
        raise ValueError("invalid checkpoint")
    return row

def observe(case, mode, wall):
    deadline = time.monotonic()+wall
    timed = False
    with (case/"worker.log").open("xb") as log:
        p = subprocess.Popen([sys.executable,"-I","-S","-B","-c",WORKER,mode,str(os.getpid())],
                             cwd=case,env={"PATH":os.defpath,"LANG":"C","HOME":str(case),
                                           "TMPDIR":str(case)},stdin=subprocess.DEVNULL,
                             stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        try:
            # Observe exit without reaping; retain leader PID until group cleanup.
            while os.waitid(os.P_PID,p.pid,os.WEXITED|os.WNOHANG|os.WNOWAIT) is None:
                if time.monotonic() >= deadline:
                    timed = True
                    break
                time.sleep(.01)
        finally:
            try:
                os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:
                pass
            p.wait(timeout=3)
    path = case/"worker.log"
    with path.open("rb") as f:
        raw = f.read(CAP+1)
    code = p.returncode
    if timed:
        reason = "WALL_TIMEOUT"
    elif len(raw) >= CAP or code == -signal.SIGXFSZ:
        reason = "OUTPUT_LIMIT"
    elif code == 73 and mode == "memory":
        reason = "MEMORY_ERROR"
    elif code == -signal.SIGXCPU:
        reason = "CPU_LIMIT"
    elif code == 0 and mode == "ok" and raw == b"42\n":
        reason = "OK"
    else:
        reason = "NONZERO_OR_UNEXPECTED"
    return {"state":"PASS" if reason=="OK" else "FAIL","reason":reason,
            "exit":code,"leader_reaped":True,"group_kill_attempted":True,
            "log_bytes":len(raw),"log_sha256":digest(raw),
            "aggregate_isolation_verified":False}

def run(root, mode, wall=2):
    if mode not in MODES or type(wall) is not int or not 1 <= wall <= 4:
        raise ValueError("invalid fixed probe")
    root = Path(root).resolve(strict=True)
    case = root/("runtime-"+uuid.uuid4().hex)
    case.mkdir(mode=0o700)
    with locked(case):
        checkpoint = start(case,mode,wall)
        try:
            result = observe(case,mode,wall)
        except (OSError, subprocess.SubprocessError):
            result = {"state":"BLOCKED","reason":"SUPERVISION_ERROR"}
        row = {**result,"case":case.name,"start_sha256":checkpoint["sha256"]}
        publish(case/"result.json",row)
        return seal(row)

def recover(case):
    case = Path(case).resolve(strict=True)
    with locked(case):
        row = read_start(case)
        if (case/"result.json").exists():
            raise ValueError("already terminal")
        result = {"case":case.name,"start_sha256":row["sha256"],"state":"INCONCLUSIVE",
                  "reason":"INTERRUPTED_NO_REPLAY","orphan_death_verified":False}
        publish(case/"result.json",result)
        return seal(result)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--trusted-local",action="store_true",required=True)
    sub = p.add_subparsers(dest="action",required=True)
    r = sub.add_parser("probe")
    r.add_argument("root",type=Path)
    r.add_argument("mode",choices=MODES)
    r.add_argument("--wall",type=int,default=2)
    sub.add_parser("recover").add_argument("case",type=Path)
    a=p.parse_args()
    try:
        row=run(a.root,a.mode,a.wall) if a.action=="probe" else recover(a.case)
        print(json.dumps(row,sort_keys=True))
        return 0 if row["state"]=="PASS" else 1
    except (OSError,ValueError,KeyError,TypeError):
        print("APEX_RUNTIME_BLOCKED",file=sys.stderr)
        return 2

if __name__=="__main__":
    raise SystemExit(main())
