# ChatGPT Context Bridge 3.1.1

Base: 2c11ab1136ee315f45d3470a09e0cf8e7701addb. Operator-mediated JSON only: the Hub does not log in, open a browser, invoke a model, send data over the network, acquire credentials, or incur paid API calls. ChatGPT is an operator-declared destination, not an authenticated agent. Usage limits, privacy and costs of the external host are outside Hub enforcement.

Use a private local registry and reviewed checkout. Select 1..4 permitted verified memory records by ID. Inspect the proposed context and approve its exact plan digest before release. Example manifest: contracts/chatgpt.example.json (replace synthetic ID). Commands:

```sh
python3 -m hub.ai_gateway --registry PATH propose contracts/chatgpt.example.json --source MEMORY
python3 -m hub.ai_gateway --registry PATH approve ID --plan-sha256 HASH
# Use a private directory and restrictive file permissions; avoid shared paths.
umask 077
python3 -m hub.ai_gateway --registry PATH chatgpt-export ID --plan-sha256 HASH > packet.json
# Inspect packet; manually send only approved metadata to the authorized ChatGPT session.
# Ask it to return only the filled response_template JSON; save that JSON locally.
python3 -m hub.ai_gateway --registry PATH chatgpt-import ID --plan-sha256 HASH response.json
```

The existing 15-minute approval window and one-shot release apply. A failed output delivery is not replayable. Import is possible after release (approval expiry governs export, not receipt). Packet binds case ID, plan and context digests; only selected memory IDs allowed. Strict bounded JSON rejects duplicate keys, unknown fields and wrong context, without consuming valid import. Advice and limitations are untrusted text, never executed; schema validation does not prove correctness or model identity. Explicit Architect revision references are rejected at proposal and export. This does not classify all possible sensitive metadata; operator must inspect both directions and not include secrets, private source, raw logs or private Architect data. No automatic upload, code generation, execution, promotion or memory adoption. Manual/MCP legacy flows unchanged. Local trusted registry is not a cryptographic authentication boundary.

Acceptance: six new regression tests and real CLI round trip with synthetic response using public CI evidence; live ChatGPT exchange remains NOT_RUN until operator performs it. Rollback: revert code; existing old-provider records remain readable, ChatGPT pending cases require the bridge version (do not rewrite historical data).
