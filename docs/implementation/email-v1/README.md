# Email v1: implementation plan

The design is in [Emailed signup links](../../planning.md#emailed-signup-links). This plan splits the work into chunks that can each be built, reviewed and committed on their own. It says what to change and in what order. The design says how the feature behaves, and it wins if the two disagree. A chunk that changes the design updates it in the same commit.

## Chunks

| # | Chunk | Needs | Status |
|---|---|---|---|
| 01 | [Shared signup helper for tests](01-test-signup-helper.md) | | Done (2026-12-31) |
| 02 | [Data model and migration](02-data-model.md) | | Done (2026-12-31) |
| 02a | [Outbox channels](02a-outbox-channels.md) | 02 | Not started |
| 03 | [Link and session tokens](03-tokens.md) | 02 | Not started |
| 04 | [Outbox and local delivery](04-outbox-and-local-delivery.md) | 02a, 03 | Not started |
| 05 | [Signup API and web relays](05-signup-api.md) | 01, 03, 04 | Not started |
| 06 | [Volunteer page and removal of the by-email endpoints](06-volunteer-page.md) | 05 | Not started |
| 07 | [Event Reply-To](07-event-reply-to.md) | 02, 04 | Not started |
| 08 | [Email verified column](08-email-verified-column.md) | 02 | Not started |
| 09 | [Mail queue and mailer functions](09-mailer-functions.md) | 04 | Not started |
| 10 | [Stack changes and mailer trigger](10-stack-changes.md) | 09 | Not started |
| 11 | [Google, DNS and SES setup](11-external-setup.md) | | Done (2026-12-21). DMARC's first report has arrived |
| 12 | [Test stack and release](12-test-stack-and-release.md) | All | Not started |

07 and 08 don't depend on the volunteer flow, so they can be done any time their needs are met.

**Start 11 now.** It has no code, and DNS changes and SES production access take days.

## Release

**Deploy nothing from this plan to production until 12.** From 06 on, a volunteer can only get back to a signup by email, which doesn't work until the mail functions, DNS and SES are in place. Until then, `main` isn't safe to deploy.

## Every chunk

- The whole test suite passes, Postgres and browser tests included.
- New `tests/api/` modules are also run on Postgres, as the existing `tests/postgres/test_pg_*.py` modules do.
- Its status in the table above is updated in the same commit.

## Decisions

Points the design doesn't settle.

| Decision | Choice | Chunk |
|---|---|---|
| Which key signs session tokens | `API_SECRET_KEY`, with its own salt. Only the API reads them, and ending sessions on rotation is harmless. Easy to change later. | 03 |
| Claim size, retries | 5 messages. Waits of 1, 2, 4, 8 and 8 minutes, 6 attempts, then give up. The schedule runs every minute. | 04, 10 |
| How long sent outbox rows are kept | No purging in v1. [To be revisited](../../planning.md#later-email-features). | 04 |
| Rate limits | [Per event by address and by IP, with a loose site-wide IP backstop](../../planning.md#rate-limits). Starting values. | 05 |
| Header that carries the token | `X-Signup-Token` | 05 |
| What the outbox records | One row per message and one per attempt, each with a disposition (`sent`, `failed`, `refused`, `cancelled`) and a detail, so the history survives. No `kind`: v1 sends one message. [A kind table is for later](../../planning.md#later-email-features). | 02, 04 |
| Room for other channels | The outbox has a `channel`, only `email` is built, and claims name the channels they can deliver. It isn't a `CHECK`ed list. Email stays a signup's identity. No Discord code, settings or tests. Added as [02a](02a-outbox-channels.md) because 02 is done. See [Other delivery channels](../../planning.md#other-delivery-channels). | 02a, 04, 09 |
| Names | The `Mail*` functions, `MAIL_*` settings and `MailerFunction` keep their names and would carry other channels. Renaming is cheap until 10 deploys them. | 04, 09, 10 |
| Deleting a signup with mail | Its rows stay, pointing at nothing, and mail still due blocks the delete. Scrubbing the address is for the deletion feature. | 02 |
