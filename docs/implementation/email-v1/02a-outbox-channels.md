# 02a. Outbox channels

[Plan](README.md) · Design: [Other delivery channels](../../planning.md#other-delivery-channels), [Sending](../../planning.md#sending)

**Goal:** the outbox can hold a message for a channel other than email, so a later Discord integration adds to it and doesn't change it. v1 writes only `email`. Nothing uses the new column yet. An addition to [02](02-data-model.md), which is done and gets only a pointer to this chunk.

## Changes

In [models.py](../../../api/models.py) and one migration:

| Where | What |
|---|---|
| `OutboxMessage.channel` | String, not null, default `email`, also as the database default. Indexed with `next_attempt_on`, since a claim filters on both. |
| `OutboxMessage.from_address` | Becomes nullable. It is the email channel's field. |
| `OutboxMessage` | A `CHECK`, `channel <> 'email' OR from_address IS NOT NULL`, so an email message still has a sender. |

- **`OutboxChannel`**, a `StrEnum` beside `OutboxDisposition`, with one member, `EMAIL`. Code says `OutboxChannel.EMAIL` and still gets the string. Unlike the disposition, **no `CHECK` lists the values**: a channel is added in code, with no migration. Queuing and claiming check the name, so a typo can't queue mail nothing will send.
- `recipient` keeps its name and type. Its comment says it is an address on the channel. `from_name` and `reply_to` were already nullable.
- The existing `CHECK` that stops a message with no signup from being due is unchanged. Messages with no signup, such as organizer notices, come with their kind.
- SQLite drops and alters constraints by rebuilding tables, so the downgrade turns foreign keys off around that, as [02](02-data-model.md) does.
- Generated against Postgres, as the [README](../../../README.md#changing-the-schema) says. The downgrade refuses to run while any message is on another channel, as it can't be turned back into email.

## Tests

In [test_email_schema.py](../../../tests/api/test_email_schema.py), also run on Postgres:

- The migration, with existing messages: they come out as `email` with their sender kept, and the downgrade and upgrade again.
- An email message with no From address is refused. A message on another channel with none is accepted.
- The default channel is `email`.

## Done when

`flask --app api db check` finds no differences.
