# 03. Link and session tokens

[Plan](README.md) · Design: [Links](../../planning.md#links), [Editing after signup](../../planning.md#editing-after-signup)

**Goal:** make and check both kinds of token. A module with no routes.

## Changes

- A new module in `api/` with: make a link token, make a session token, and read either, returning the signup and which kind it was.
- A link token is the signup id, its link version and an HMAC under `LINK_SECRET_KEY`. It never expires, and the same signup always gives the same one.
- A session token also carries an expiry, two hours out, and is signed for its own purpose, so neither kind passes as the other. See [Decisions](README.md#decisions) for its key.
- A token is only good for a signup of the event in the URL, and a link token only at the signup's current link version.
- `LINK_SECRET_KEY` setting: a development default locally, an error if missing in Lambda (detect with `AWS_LAMBDA_FUNCTION_NAME`).
- Add it to `_APP_ENV` in [conftest.py](../../../tests/conftest.py).

**Note:** the deployed app won't start its API function without this key once the check is in. [10](10-stack-changes.md) adds it to the stack.

## Tests

In `tests/unit/`: round trips, an altered token, the other kind, another event, an old link version, expiry (pass the time in, don't wait), and the missing key in Lambda.
