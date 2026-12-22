# 02. Data model and migration

[Plan](README.md) · Design: [Rollout](../../planning.md#rollout-1), [Sending](../../planning.md#sending), [Soft verification](../../planning.md#soft-verification)

**Goal:** the schema for the whole release, in one migration. Nothing uses it yet.

## Changes

In [models.py](../../../api/models.py) and one migration:

| Where | What |
|---|---|
| `VolunteerOffer` | `link_version`, integer, default 0. `verified_on`, nullable `UTCDateTime`. |
| `Event` | `reply_to`, nullable string |
| New outbox table | Kind, recipient, From name, From address, Reply-To, signup id, created time, next attempt time, attempts, last error, sent time. No token or link. |

- The migration sets `verified_on` on every existing signup.
- Marking a signup verified must not move `updated_on`. `TimestampMixin` has `onupdate` on that column, so a plain attribute assignment would. Give the model one method that does it correctly.
- Decide what deleting an event's data does to outbox rows that refer to a signup. Nothing deletes signups today.
- Generate against Postgres, as the [README](../../../README.md#changing-the-schema) says.

## Tests

- The migration on SQLite and Postgres, with existing signups: they come out verified, with `updated_on` unchanged.
- Marking verified leaves `updated_on` alone, and a second mark keeps the first time.
- Downgrade and upgrade again.

## Done when

`flask --app api db check` finds no differences.
