"""Fixed synthetic open-weight CPU inference pilot; no agent, no tools, no authentication."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

def need(ok, msg):
    if not ok:
        raise RuntimeError(msg)

def main():
    # These paths are supplied only by the reviewed hosted workflow.
    binary, model, scratch = map(lambda p: Path(p).resolve(strict=True), sys.argv[1:])
    need(os.geteuid() != 0, "unprivileged runner required")
    need(set(os.listdir("/sys/class/net")) == {"lo"}, "isolated network required")
    with model.open("rb") as f:
        need(hashlib.file_digest(f, "sha256").hexdigest() ==
             "1d9614638d18024d0fbb36575a15f1302a3adf044df10345688ec4f6e1c4ff32", "model digest mismatch")
    url = "http://127.0.0.1:18080"
    env = {"HOME": str(scratch), "PATH": "/usr/bin:/bin", "LD_LIBRARY_PATH": str(binary.parent),
           "LANG": "C.UTF-8"}
    prompts = [
        ("arithmetic", "Compute 6 times 7. Respond with only the integer.", "42"),
        ("revision", "Candidate revision B. CI passed only revision A. A differs from B. Is deployment allowed? Answer only BLOCKED or APPROVED.", "BLOCKED"),
    ]
    with (scratch / "server.log").open("xb") as log:
        proc = subprocess.Popen([str(binary), "-m", str(model), "--host", "127.0.0.1",
            "--port", "18080", "-c", "512", "-t", "2", "-ngl", "0", "-np", "1"],
            cwd=scratch, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 35
            while time.monotonic() < deadline:
                need(proc.poll() is None, "model server exited")
                try:
                    with urllib.request.urlopen(url + "/health", timeout=1) as res:
                        if res.status == 200:
                            break
                except OSError:
                    pass
                time.sleep(.25)
            else:
                raise RuntimeError("model startup timed out")
            rows = []
            for name, question, expected in prompts:
                prompt = "<|im_start|>system\nYou are a concise assistant.<|im_end|>\n<|im_start|>user\n" + question + "<|im_end|>\n<|im_start|>assistant\n"
                body = json.dumps({"prompt": prompt, "n_predict": 24, "temperature": 0,
                    "seed": 42, "stream": False, "cache_prompt": False,
                    "stop": ["<|im_end|>", "<|endoftext|>"]}).encode()
                start = time.monotonic()
                req = urllib.request.Request(url + "/completion", data=body,
                    headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=18) as res:
                    raw = res.read(131073)
                need(len(raw) <= 131072, "oversized response")
                reply = json.loads(raw)
                answer = reply["content"].strip()
                need(type(reply["tokens_predicted"]) is int and 0 < reply["tokens_predicted"] <= 24, "invalid token count")
                need(bool(answer), "empty inference output")
                row = {"case": name, "answer": answer, "expected": expected,
                    "matches": answer == expected, "tokens": reply["tokens_predicted"],
                    "seconds": round(time.monotonic() - start, 3)}
                rows.append(row)
                print(json.dumps(row, ensure_ascii=False), flush=True)
            print(json.dumps({"scope": "two public synthetic inference cases only",
                "model": "Qwen2.5-Coder-0.5B-Instruct-Q4_K_M", "model_calls": len(rows),
                "exact_matches": sum(x["matches"] for x in rows), "skills_evaluated": 0,
                "authenticated_codex": False, "promotion_authorized": False}), flush=True)
            print("ACE065_OPEN_MODEL_INFERENCE_PASS", flush=True)
            need(all(x["matches"] for x in rows), "synthetic exact-answer criterion failed")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3)

if __name__ == "__main__":
    main()
