# Cross-Agent Collaboration — 3.1.6

Base: 0d49e6410d9cf5e2db57ef1b6d0bd2b5745ad112. Supervised collaboration ledger, not a live multi-agent runtime. Three separately approved and handed-off AI delegations in one private registry: ChatGPT architecture advisory (review_plan or suggest_next_steps), Codex initial reviewed Hub development, local AI evidence review. Both advisory contexts must contain identical historical evidence metadata and at least one Hub revision; every Hub revision in those contexts must equal the Codex base. No Architect evidence. This establishes shared references, not proof that agents read or acted on one another's output.

```sh
python3 -m hub.ai_collaboration --registry PATH propose contracts/ai_collaboration.example.json
python3 -m hub.ai_collaboration --registry PATH approve ID --plan-sha256 HASH
python3 -m hub.ai_collaboration --registry PATH collect ID --plan-sha256 HASH --role chatgpt --claims claims.json
# Repeat collect in order: codex, local_ai. Each underlying response must already be recorded/imported through its own bridge.
python3 -m hub.ai_collaboration --registry PATH finalize ID --plan-sha256 HASH --bundle-sha256 BUNDLE --decision accept --note "Operator review note"
```

Replace IDs with real local delegations. No external transfer or model calls by this module. Operator separately invokes or manually exchanges through existing bridges. Contributions collected in fixed review order only; no enforced chronology of generation, automated inter-agent messaging or proof of causal dependency. Each claim manifest explicitly supplied (may be empty: {"schema":1,"claims":[]}); extraction and completeness unverified. Existing response validator rechecks exact packet/response integrity and historical claims. Unsupported or contradicted claim blocks collaboration. Codex Builder must remain PROPOSED at collection and final recheck. QA decision binds exact bundle and revalidates all reports and links; no independent reviewer authentication or semantic certification. REVIEWED is operator-declared disposition, not test PASS or execution approval. Subsequent legacy bridge/Builder actions still require their own gates; this ledger does not revoke them or act as mandatory global gate. No raw response forwarding; manual transfer must be reviewed separately. Recheck is point-in-time, not atomic across all source records. One collaboration per delegation, including cancelled cases; create new reviewed delegations to revise. No auto-retry. Local registry trusted, not a sandbox. Rollback revert code, preserve private history.

Acceptance: seven regression tests and actual hosted CLI flow across three real delegation handoffs and bridge records, using synthetic ChatGPT/Codex responses and local executable fixture. Live model inference, independent QA, semantic validation and candidate execution NOT_RUN. No paid API or other repo writes.
