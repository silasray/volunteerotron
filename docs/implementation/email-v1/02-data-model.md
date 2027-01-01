# 02. Data model and migration

[Plan](README.md) · Design: [Rollout](../../planning.md#rollout-1), [Sending](../../planning.md#sending), [Soft verification](../../planning.md#soft-verification)

**Goal:** the schema for the whole release, in one migration. Nothing uses it yet.

## Changes

In [models.py](../../../api/models.py) and one migration:

| Where | What |
|---|---|
| `VolunteerOffer` | `link_version`, integer, default 0. `verified_on`, nullable `UTCDateTime`. |
| `Event` | `reply_to`, nullable string |
| `OutboxMessage` | Recipient, From name, From address, Reply-To, signup id, created time, next attempt time. No token or link, and no kind. See [Decisions](README.md#decisions). |
| `OutboxAttempt` | Message id, attempt time, report time, disposition, detail. One row per claim. |

- The migration sets `verified_on` to the migration's time on every existing signup.
- Marking a signup verified must not move `updated_on`. `TimestampMixin` has `onupdate` on that column, so a plain attribute assignment would. `VolunteerOffer.mark_verified` does it with one conditional `UPDATE`, which also makes it safe when two requests race, and returns whether it was the first. It logs both outcomes by signup id: the first at INFO and a repeat at WARNING, as a burst of repeats would be someone hammering a link.
- `OutboxMessage.volunteer_offer_id` is nullable, `ON DELETE SET NULL`, so deleting a signup keeps the record of what was sent. A `CHECK` stops a message with no signup from being due, so the database refuses to delete a signup whose mail is still due: whatever deletes signups cancels it first.
- `OutboxAttempt.disposition` is one of `OutboxDisposition`, a `StrEnum`, so code says `OutboxDisposition.SENT` and still gets the string. The database enforces it with a `CHECK` rather than a native enum, which is easier to extend. A second `CHECK` makes `reported_on` and `disposition` both set or both empty.
- Generated against Postgres, as the [README](../../../README.md#changing-the-schema) says. SQLite drops columns by rebuilding tables, so the downgrade turns foreign keys off around that, as `e7c4a9d1b052` does.

Adjusted afterward by [02a](02a-outbox-channels.md), which adds the outbox's channel and makes `from_address` optional for other channels.

## Tests

In [test_email_schema.py](../../../tests/api/test_email_schema.py), also run on Postgres:

- The migration, with existing signups: they come out verified at one time, with `updated_on` unchanged, and the downgrade and upgrade again.
- `mark_verified`: `updated_on` stays, a second mark keeps the first time, a stale copy that marks second isn't first, and each outcome is logged without the address.
- The outbox: its `CHECK`s and foreign keys, a signup's deletion keeping a finished message and refused while mail is due.

## Done when

`flask --app api db check` finds no differences.
