# nia serve --stdio: protocol `nia-stdio/0`

A decision server any language can use. Start the process, write one JSON object per line to its standard input, read one JSON object per line from its standard output. No Python, network or extra software is needed on the client side.

```powershell
nia serve --stdio
```
From a shell: `printf '{"id":1,"method":"hello"}\n' | nia serve --stdio`. Working clients: `examples/stdio/client.py` and `examples/stdio/client.mjs` (Node 18 or newer), both using the self-contained `examples/stdio/demo_pack`.

## What it is, and is not

- It returns **decisions** (an outcome and the rules behind it) and nothing else. It never returns an action and has no authority over any machine. The caller decides what to do, and under tighten-only authority a decision may only make the machine safer (pass, hold, veto, stop, hand over).
- It is **not** a real-time or safety-rated function. It suits supervisory rates (tens of hertz). A safety-rated controller stays in charge of protective stops.
- Time comes from the caller (`now_ms`). The server never reads a clock.
- **Unknown is conservative:** a missing, stale, null, non-finite or wrong-typed value never produces an allow on a rule that needs it.

## Requests and replies

Request: `{"id": <int|string|null>, "method": "<name>", "params": {...}}`. Reply: `{"id": ..., "result": {...}}` or `{"id": ..., "error": {"code": "...", "message": "..."}}`. The id is echoed (an id of any other type becomes `null`). Lines are at most 1,048,576 bytes. Malformed input never stops the server: every bad line gets an error reply.

### `hello`
Result: `{"protocol": "nia-stdio/0", "nia_version": "...", "methods": [...], "max_line_bytes": 1048576}`.

### `load` `{"pack": "<folder>"}`
Loads `profile.yaml`, `rules.yaml` and, if present, `derived.yaml` from the folder (relative to the server's working directory). Replaces any earlier pack and clears state. Result: `profile`, `version`, `rules` (ids), `signals`, `limits`, `derived` (names), `warmup_steps`. Error: `load_failed` (the message names the file and the problem).

### `decide` `{"now_ms": 1000, "signals": {...}, "commands": {...}}`
- `now_ms` (required): whole milliseconds, never decreasing between calls (`bad_params` otherwise, and state is unchanged).
- `signals` (optional): new values, stamped `now_ms`. Signals you do not send keep their earlier values until they go stale (each signal's `max_age_ms` in the profile). A `null` or non-finite value marks the signal unknown. Floats are fitted to whole-number and flag signals. Values must be numbers, strings or booleans.
- `commands` (optional): a command request to vet, for example `{"source": "untrusted", "speed_request": 2.0}`. When present, rules using `commands.*` apply to it.
- Derived signals (from `derived.yaml`) are computed on every `decide` from the raw values you have sent, so call it at your sampling rate. Until their history exists they are unknown (`"warming_up": true`).

Result:
```json
{"outcome": "SAFE_STOP", "violated_rules": ["TOY-MODE-01"], "unknown_signals": [], "vetoed_rules": [],
 "rule_results": [{"rule_id": "TOY-MODE-01", "applicable": true, "required": "FALSE", "violated": true, "outcome": "SAFE_STOP"}],
 "input_faults": {"rejected_values": [], "ignored_signals": [], "wrong_type_counts": {}, "out_of_order_counts": {}},
 "warming_up": false}
```
`outcome` is one of ALLOW, ALERT, MODIFY, HOLD, VETO, SAFE_STOP, HANDOVER (most restrictive wins). `vetoed_rules` lists the violated rules whose outcome is VETO (use it to reject a command request).

### `reset`
Forgets all signal values and derived history; keeps the pack. Result: `{"reset": true}`.

### `shutdown`
Replies `{"bye": true}` and exits with code 0. End of input also exits with code 0.

## Error codes

| Code | Meaning |
|---|---|
| `bad_json` | the line is not valid JSON |
| `bad_request` | the request is not an object, or has no string `method` |
| `bad_params` | missing or invalid parameters, or `now_ms` went backwards |
| `unknown_method` | the method does not exist |
| `not_loaded` | `decide` before `load` |
| `load_failed` | the pack could not be loaded (the message says why) |
| `too_large` | the line exceeded the size limit |
| `internal_error` | a bug; details go to the server's standard error, not to the client |

## Versioning

The protocol string is `nia-stdio/0` (draft). Additions will be backwards compatible; breaking changes will change the string. Conformance test vectors will be published with the spec.
