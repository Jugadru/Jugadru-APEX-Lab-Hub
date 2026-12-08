# ACE.04 — GitHub publication preflight (0.1.0 candidate)

Base b68deda9ddc2bb12f11dc303f49c35c0501d08d1. Additive observation helper for the Hub only. No writes, no auto PR creation, no merge, no token discovery, no background service. Existing Development, Code Builder and CI receipt remain authoritative. Foundation owns revision reconciliation; do not repin it here. Private domain tooling remains private.

## Contract
Pass an operator-bound read-only reader for the fixed Hub repository (e.g. existing ci_receipt.fetch with the explicitly authorized Actions/Contents/Pull requests read permissions). No reader is installed or called automatically. observe(reader, base, head, branch, reviewed_paths, pr=None) requires exact 40-character SHAs, feature/ branch matching Development, current main/head, ahead relation with exact merge base, complete nontruncated trees, exact changed paths including mode/type, no changed executable/symlink/submodule or rules/workflow. Ref and optional same-repository open draft PR are checked twice. Missing or malformed API data raises; never interpret exceptions as success. Only use already-reviewed paths and trusted reader, not arbitrary task JSON. Output OBSERVED, canonical SHA-256, atomic_remote_snapshot=false, publication_authorized=false, merge_authorized=false. No authentication or cryptographic attestation; trusts reader data. No atomic cross-ref snapshot; ABA or changes between/after reads remain possible. A separate operator review, authoritative CI and remote lease are required. Low-level helper is not a protected-path gate; use observe_reviewed_draft with genuine Development.draft and candidate from Development.get, which calls existing scope. Do not parse the draft body as data.

inspect_ci delegates to the existing ci_receipt.receipt; no alternative acceptance logic. Actual diagnostics remain in Development. A failing step is not a proven root cause. The existing branch policy is feature/, not feat/. Prior candidates on feat/ remain separate and are not silently renamed or treated as Development-admitted.

Local Git update-ref with expected old oid is atomic for that ref (https://git-scm.com/docs/git-update-ref). GitHub REST non-force update is not a general CAS; see https://docs.github.com/en/rest/git/refs and https://docs.github.com/en/rest/pulls/pulls. Never assert a multi-ref transaction from sequential observations. No remote destructive or stale-lease test.

## Evidence
Python 3.13.5, real local Git, disposable repos. First 14 tests: six failures and two errors due to terminal NUL in fixture tree parser; corrected fixture, 14/14 passed. Added two delegation tests using stand-ins: 16/16 passed (0.939 s). Real refs, commits, trees and merge-base from Git; local stale update-ref rejected. API responses synthetic in tests, not a live remote race. Existing gate and draft integration with actual complete Hub NOT_RUN. Direct public Git transport returned 128; authenticated connector reads available. Historical main CI run 46168320304 attempt 1 job 141050772161 reported success at exact base; not candidate CI.

Test command: python3 -m unittest discover -s tests -p test_feature_github_preflight.py -v
Tested Git blobs: source 7cc6373fcd301d0404c82383f608f3e4775b3617, tests 2d87ea5fcbda2e371d7852e7a17155f4e86b923b.
No paid resources authorized. Draft with [skip ci] to avoid uncertain artifact/storage quota; CI required and NOT_RUN, no merge. ACE.01/02/03/06 still open. No AKA/CDC authority. Rollback close draft or revert additive files.

## Corrective scope policy

Direct observe now delegates to Development.scope before any API reads, not only through the draft wrapper. Regression reproduced six invalid/protected path subcase failures on original exact source, then two new tests PASS with six negative subcases and one positive control. Local harness used a reconstructed scope-function/constant extract of integrated Development, not the complete module or Hub checkout; full integration and existing 16-test regression remain NOT_RUN for this corrective SHA. Published tests import the actual integrated module in CI. No authorization, CI or merge implied.
