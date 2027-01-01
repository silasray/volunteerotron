# 04. Outbox and local delivery

[Plan](README.md) · Design: [Sending](../../planning.md#sending), [Sender](../../planning.md#sender), [Delivery methods](../../planning.md#delivery-methods)

**Goal:** queue a message, render it and deliver it locally. Nothing queues one from a request until [05](05-signup-api.md).

## Changes

- **Queue:** add an outbox row in the caller's transaction, recording its channel (`OutboxChannel.EMAIL`, from [02a](02a-outbox-channels.md)), the recipient, From, Reply-To (the event's, else `MAIL_FROM`) and the signup, due now. A message with no next attempt time would never be sent. An unknown channel is an error.
- **Claim and report:** two functions on the database side. A claim takes the channels the caller can deliver, and up to 5 messages on them that are due. It adds an attempt row to each and sets its next attempt time ([backoff](../../planning.md#sending); cleared when it's the 6th), then renders them with their links. Messages on other channels stay where they are. A claim with no channels takes nothing. A report records the attempt's disposition (`sent`, `failed` or `refused`) and detail, and clears the message's next attempt time unless it failed with attempts left. Two claims at once never take the same row.
- **Deliver:** one claim, send and report loop with a replaceable transport. This chunk adds `file` (`.eml` files in `instance/outbox/`) and `capture`. `ses` comes in [09](09-mailer-functions.md). Transports are registered by channel: these are email's, and another channel adds its own. The loop passes each rendered message to its channel's transport and never reads the message's body. A claimed message whose channel has no transport is reported `refused`, with the reason.
- **Render:** the event's name and the link, and nothing the volunteer typed. See [Decided for v1](../../planning.md#decided-for-v1). Renderers are registered by channel too. A rendered message is its channel, recipient and a body that only that channel's transport reads. The email renderer's body is the headers and text, and `capture` keeps the channel with each message.
- **Never deliver in Lambda** from the API, whatever `MAIL_TRANSPORT` says.
- Settings: `MAIL_TRANSPORT` (default `file`), `MAIL_FROM`, `SITE_URL`. Development defaults locally. Add them to `_APP_ENV`.

Keep the loop free of Flask and database imports, so the mailer in 09 can use it as it is. Keep it free of anything email-specific too, so another channel adds a transport and a renderer and doesn't change it.

## Tests

- `unit/`: the rendered message, headers included.
- `unit/`: the loop with a fake transport on a made-up channel, so it's shown not to depend on email. A channel with no transport is refused.
- `api/`: a claim naming only `email` leaves a message on another channel due and unclaimed, and a claim naming none takes nothing.
- `api/`: queue then deliver; retries, the backoff waits, unreported claims, the attempt limit and a refused message (pass the time in); nothing delivered in Lambda.
- `postgres/`: two concurrent claims.
