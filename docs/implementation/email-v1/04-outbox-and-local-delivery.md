# 04. Outbox and local delivery

[Plan](README.md) · Design: [Sending](../../planning.md#sending), [Sender](../../planning.md#sender), [Delivery methods](../../planning.md#delivery-methods)

**Goal:** queue a message, render it and deliver it locally. Nothing queues one from a request until [05](05-signup-api.md).

## Changes

- **Queue:** add an outbox row in the caller's transaction, recording From, Reply-To (the event's, else `MAIL_FROM`) and the signup.
- **Claim and report:** two functions on the database side. A claim takes up to 5 unsent messages that are due, counts an attempt on each and sets its next attempt time ([backoff](../../planning.md#sending)), then renders them with their links. A report records success or the error. Two claims at once never take the same row.
- **Deliver:** one claim, send and report loop with a replaceable transport. This chunk adds `file` (`.eml` files in `instance/outbox/`) and `capture`. `ses` comes in [09](09-mailer-functions.md).
- **Render:** the event's name and the link, and nothing the volunteer typed. See [Decided for v1](../../planning.md#decided-for-v1).
- **Never deliver in Lambda** from the API, whatever `MAIL_TRANSPORT` says.
- Settings: `MAIL_TRANSPORT` (default `file`), `MAIL_FROM`, `SITE_URL`. Development defaults locally. Add them to `_APP_ENV`.

Keep the loop free of Flask and database imports, so the mailer in 09 can use it as it is.

## Tests

- `unit/`: the rendered message, headers included.
- `api/`: queue then deliver; retries, the backoff waits, unreported claims and the attempt limit (pass the time in); nothing delivered in Lambda.
- `postgres/`: two concurrent claims.
