# Codex Development Bridge — 3.1.2

Base: 9503d064b39a612edc55fa9eb277a49003068b12. This is a manual JSON task and response exchange, not Codex login, SDK, CLI invocation, model execution or API. No paid API calls, browser automation, external network transfer or account connection by Hub. Operator may use an authorized Codex host separately; its usage limits and costs are not measured by Hub. Provider identity is unverified. Codex remains disabled in the advisory Gateway; catalog development_bridge describes this distinct local route.

Scope: initial PLANNED Hub development request only, max 8 Builder-allowlisted paths, clean exact base checkout, Git expected blobs, no existing test modifications, no Architect or other domain repository. Packet exports objective and reviewed plan text, path/blob metadata, not source bytes, local paths, logs or credentials. Operator must inspect and remove sensitive information before approval; free text is not automatically classified. Send only approved packet to trusted host and request structured full-text edits. Never authorize the host to run commands or write to your repository as part of this flow.

```sh
python3 -m hub.codex_bridge --registry PATH prepare DEVELOPMENT_ID --checkout HUB
python3 -m hub.codex_bridge --registry PATH approve CASE_ID --plan-sha256 HASH
umask 077
python3 -m hub.codex_bridge --registry PATH export CASE_ID --plan-sha256 HASH > packet.json
# Manually send inspected packet; save filled response_template as response.json.
python3 -m hub.codex_bridge --registry PATH import CASE_ID --plan-sha256 HASH response.json
# Inspect the returned builder_id and builder_plan_sha256 using existing Code Builder show.
# Separate explicit Builder approve + trusted isolated build required; no automatic execution.
```

Export approval lasts 15 minutes; one export and one accepted import. Invalid response does not consume import. Exact development snapshot, case/plan digests, file scope, expected Git blobs, syntax and existing Builder policy enforced. Import creates only a PROPOSED Builder record; tests, code execution, Git writes, CI publication and merge are outside this bridge. Interrupted import may leave an orphan PROPOSED Builder record; recover marks BLOCKED, never retries automatically. Inspect operator registry manually. Existing trusted local registry is not an authentication or execution sandbox. Syntax validation is not security review. Revert code for rollback; preserve additive private records.

Acceptance: six regression tests, hosted actual CLI exchange with synthetic response, no live Codex model or candidate execution in this new smoke. Existing independent Builder and full CI tests remain required.
