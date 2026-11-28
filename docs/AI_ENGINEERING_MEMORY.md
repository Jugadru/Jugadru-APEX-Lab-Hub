# AI Engineering Memory — 3.1.7

Base: f170ba134be6013f334ebf55c7dbbca3a2f46ff4. Separate private table for operator-declared AI-derived lessons, decisions, solutions and failure notes. Existing knowledge.py remains the source of verified engineering evidence and its annotations. AI notes never become VERIFIED and are never accepted by existing Advisory evidence selection. No model training, vector index, automatic learning, code execution, publication or paid API.

```sh
python3 -m hub.ai_memory --registry PATH source COLLABORATION_ID
python3 -m hub.ai_memory --registry PATH remember contracts/ai_memory.example.json
python3 -m hub.ai_memory --registry PATH search --query scope --department software
python3 -m hub.ai_memory --registry PATH audit NOTE_ID
python3 -m hub.ai_memory --registry PATH context --id NOTE_ID
```

Replace manifest source ID and digest with exact returned provenance, then write operator-reviewed text. Source must be REVIEWED or REJECTED through collaboration QA with three exact intact contributions; rejected bundle permits lessons/failure notes only. This is a record of a QA decision, not proof of failure or solution effectiveness. Reuse existing collaboration checks, including original unapproved Codex Builder state, packet/response integrity and explicit claims. Stored provenance includes source/plan/bundle hashes, base, evidence projection hash and per-role report/response hashes; no raw agent outputs or code copied into memory. Free text supplied by operator is not classified: keep secrets and private Architect material out, review before any sharing.

Immutable records with digest, idempotent identical annotation, one superseding note per prior note, compatible department/kind only; prior notes retained. Search by text, kind, department, tag and exact base; superseded notes hidden by default. Search may show stale historical records; audit checks point-in-time exact current provenance, not independent scientific truth. If underlying Builder advances beyond PROPOSED, audit fails by design under existing collaboration checks; historical note remains intact and context selection blocks. New reviewed collaboration can support updated notes. Context requires explicit 1..4 unsuperseded notes, current matching source, 16 KiB budget, labels DECLARED, no automatic handoff to provider or external transmission. Operator reviews text and uses separate authorized bridge policy; this packet is not accepted as verified evidence. All checks are point-in-time; not atomic across independent source records. Trusted local registry is not a sandbox. Capacity 2048 notes. Rollback revert code, preserve private additive table and history.

Acceptance: seven regression tests and actual CLI lifecycle smoke on prior synthetic collaboration (remember, duplicate, search, supersede, audit, context, wrong source rejection). No genuine model exchange or scientific validation.
