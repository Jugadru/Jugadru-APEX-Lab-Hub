# External AI Integration Audit — 3.1.9

Base: 75e8b1bf93e813da4ad2e66c4a5e48f4444df456. Final 3.1 contract audit for a selected reviewed three-provider collaboration in one private registry, not a security certification or general scan of all registries.

```sh
python3 -m hub.ai_audit --registry PATH COLLABORATION_ID --memory-id NOTE_ID
```

Optional memory ID; absent memory is NOT_RUN. Read-only SQLite transaction; no registry constructors, model calls, external network, execution or state mutation. Check provider deny-by-default catalog; exact ordered collaboration, delegation, advisory, Codex and Builder event sequences and terminal snapshots; shared evidence and base, approved handoffs, existing response validation reused in same snapshot, resource receipt recomputed from historical observed counters/current policy, optional declared memory hash and provenance. Requires original Builder still PROPOSED, current 3.1.8 admission receipt, reviewed (not rejected) collaboration. Historical cases without these conditions are blocked; does not rewrite or invalidate past observations. Hashes are consistency checks within trusted local storage, not signatures or resistance to coordinated tampering. No real external identity or billing verification, source artifact re-audit, semantic correctness, model execution, live GPU metrics or hardware/network isolation. PASS means only selected chain contract integrity; operational_readiness NOT_RUN. A failed audit exits 2 with no sensitive payload. Successful report includes digest and explicit limitations, not raw advice or code. No mandatory execution gate for legacy paths. Rollback revert code; no migration.

Acceptance: six regression tests and actual hosted CLI audit of previous synthetic collaboration, resource and memory records; negative event tampering in separate copy; original registry bytes unchanged. Physical GTX 1650/real runtime tests must be separately performed on actual hardware in 3.2; no claim of readiness from CI. No paid API.
