# Local AI Integration — 3.1.3

Base: d379713651226960ec42aaae80335bdcab7ea924. An explicit one-shot local llama-completion adapter, not an installed model or background service. No downloads, remote model API, tokens, credentials or automatic installation. CLI arguments reviewed against https://github.com/ggml-org/llama.cpp/blob/master/tools/completion/README.md ; actual binary compatibility and model inference are NOT_RUN until operator validates a reviewed build. Trusted runtime and dependent libraries can execute native code: --offline and a reduced environment are not a network or execution sandbox. Run only reviewed binaries/models on an isolated authorized machine. No arbitrary executable or filesystem path accepted from task JSON; operator passes canonical local files separately.

Profiles: cpu = 2 threads, 0 GPU layers; hybrid = 2 threads, 8 GPU layers (experimental request, not verified GPU usage). Both request 4096 context tokens, 256 new tokens, 120-second subprocess timeout, 64 KiB per output stream, no core dumps, GGUF <= 4 GiB. These are requested runtime settings, not RAM/VRAM reservations. Hashing/loading overhead is not included in subprocess timeout. No guarantee of compatibility, prompt token fit, quality or performance. Start with small quantized 1–3B models after checking license, memory and driver support; GTX 1650 physical benchmark is separate.

```sh
python3 -m hub.ai_gateway --registry PATH local-propose contracts/local_ai.example.json --source MEMORY --runtime /absolute/llama-completion --model /absolute/model.gguf --profile cpu
python3 -m hub.ai_gateway --registry PATH approve ID --plan-sha256 HASH
python3 -m hub.ai_gateway --registry PATH local-run ID --plan-sha256 HASH --runtime /absolute/llama-completion --model /absolute/model.gguf --trusted-runtime
```

Select actual verified memory IDs in manifest; explicit Architect revision metadata denied. Inspect approved plan before executing; hashes bind executable/model bytes and profile, not model identity or linked libraries. Approval expires after 15 minutes; preflight rechecks hashes before claim, execution consumes one attempt; interrupted or failed execution cannot replay. local-recover marks abandoned LOCAL_RUNNING as LOCAL_FAILED after operator inspects child processes. Local runtime output is untrusted advisory text, not executable or validated scientific evidence. No auto-adoption, code writes or promotion. Fixture subprocess test demonstrates adapter and registry, not genuine model inference. Revert code to roll back; preserve private registry history. Existing external/manual bridges unchanged.

## Candidate 3.2.5 — original evidence review

For an existing recorded advisory, explicitly bind the private memory and original evidence registry roots:

```sh
python3 -m hub.ai_validation --registry ADVISORY advisory ID --memory MEMORY --source SOURCE
```

Both roots are required together; all selected records must originate from the supplied source registry. The verifier reads the immutable memory, compares its exact metadata with the released context and reprojects the original source using the existing knowledge domain validators. The report includes per-record status and the actual domain verification scope; missing, damaged or mismatched evidence blocks disposition. This is a read-only point-in-time comparison, not a new test, full source-code audit, independent scientific review or model semantic validation. Research comparison scope is limited to its existing projection contract. Do not copy private reports into the public repository. Historical invocations without the optional roots are unchanged; semantic validation remains NOT_RUN and promotion unauthorized.

## NOT_RUN plan evidence

`python3 -m hub.knowledge --registry MEMORY ingest department_plan ID --source SOURCE` accepts an actual reviewed, undelegated department plan. The exact reconstructed plan, reviews, link and event sequence are checked. The memory record is VERIFIED only in the sense of plan metadata integrity; its explicit outcome and execution evidence are NOT_RUN. No execution is performed by ingestion. Advisory context includes the distinct plan-only scope and the existing controller recommends COLLECT_EVIDENCE. If the plan is later delegated or otherwise changes, point-in-time re-verification fails; the preserved historical record is not rewritten. A completed observed department result uses the existing separate department kind and evidence checks. This does not provide a native five-state model test, a source-code checkout verification or approval to execute. No migration; revert this commit to roll back code (retain private history).
