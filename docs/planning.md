# Planning

Design notes for known issues, planned work and design decisions.

| Item | Status |
|---|---|
| [Enrichment row order](#enrichment-row-order) | Deferred (2026-12-17). No option chosen. |
| [Options with no visible values](#options-with-no-visible-values) | Design decision. Current behavior, no change planned. |
| [Switching to single-choice](#switching-to-single-choice) | TODO (expected-failure test). |
| [Single-choice limit](#single-choice-limit) | TODO (expected-failure test). Can happen today. |
| [Saving from a stale signup page](#saving-from-a-stale-signup-page) | TODO (expected-failure test). |
| [Concurrent signup saves](#concurrent-signup-saves) | TODO (expected-failure test). |
| [Volunteer authentication](#volunteer-authentication) | Deferred (2026-12-17) until email and calendar event support. |
| [Overwrites from two signup tabs](#overwrites-from-two-signup-tabs) | Deferred (2026-12-17) until email and calendar event support. |
| [Overwrites from two configure pages](#overwrites-from-two-configure-pages) | Open. Not scheduled. |
| [Password changes and existing sessions](#password-changes-and-existing-sessions) | Open. Not scheduled. |
| [README setup order for Postgres](#readme-setup-order-for-postgres) | Open. Not scheduled. |
| [Migrating auto-created SQLite databases](#migrating-auto-created-sqlite-databases) | Open. Not scheduled. |

## Enrichment row order

### Problem

On an event's configure page, **Add Row puts the new row at a random position** among that enrichment type's rows. An admin entering a list (fill in a row, Add Row, fill in the next) has to hunt for each new blank row, and the finished list isn't in the order it was entered.

To reproduce, open a type that has several rows and click Add Row a few times, typing a value into each new row. With n existing rows, the new one lands last only 1 time in n + 1.

### Cause

`Enrichment` in [api/models.py](../api/models.py) records nothing about order: it has no position and no creation time, and its id is a random UUIDv4. `get_config` in [api/event_config.py](../api/event_config.py) sorts rows by that id, which is stable from one load to the next but arbitrary.

The order the existing rows were created in was never stored, so no fix can recover it.

### Where row order shows

There are two independent orderings.

| Where | Ordered by | Set in |
|---|---|---|
| Configure page: the table | id | `get_config` |
| Configure page: "Row N" in save errors | id | `showProblems` in [admin_configure.js](../web/static/admin_configure.js), from `get_config`'s order |
| Configure page: "move their choices to" when deleting a row | id | `candidates` in the same file, from `get_config`'s order |
| Signup page: options, both checkboxes and dropdowns | visible values | `_enrichment_type_form` in [api/routes.py](../api/routes.py) |

Changing `get_config` alone fixes the configure page and leaves signup as it is. The signup sort is a stand-in (its comment says "No ordering column exists yet") with its own limits:

- It compares text literally: "Grade 1, Grade 10, Grade 2, Kindergarten", and "Zebra" before "apple".
- The field whose name sorts first is compared first. A type with `name` and `time` fields sorts by name, but one with `class` and `at` sorts by time.
- A row with no visible values, such as one just added, comes first, as "(no details)" (see [Options with no visible values](#options-with-no-visible-values)).
- Options with the same visible values have no defined order, as the relationship is loaded without an `order_by`.

### Requirements for a fix

- A new row appears last on the configure page, and stays there when edited.
- Existing rows keep the configure order they have now.
- The order is total and the same on SQLite and Postgres, so ties need a tiebreak such as id.
- It holds when rows are added from different Lambda instances.
- Signup order must not reveal hidden values. Today's sort deliberately ignores them (`test_option_order_uses_visible_values_only`).

### Options

| | A. Creation time | B. Time-ordered id | C. Position |
|---|---|---|---|
| Change | Add `created_on` to `Enrichment` | Create new rows with UUIDv7 ids | Add an integer `position` to `Enrichment` |
| Sort by | `created_on`, then id | UUID version, then id | `position`, then id |
| Migration | Yes | No | Yes |
| Existing rows | Backfill one shared past time, so id keeps their order | Untouched | Backfill numbers in current id order, per type |
| Can support manual reordering | No | No | Yes |

**A. Creation time.** The simplest to understand. `TimestampMixin` already provides the column, along with an `updated_on` that would need backfilling too. Order between instances is only as exact as their clocks, which is ample for rows added by hand.

**B. Time-ordered id.** The only option without a schema change, but the least obvious:

- Sorting by id alone is not enough, because v7 ids sort before most existing v4 ids. The version has to be compared first.
- Python 3.13, the Lambda runtime, has no `uuid.uuid7` (added in 3.14), so it needs a small helper or a dependency. Postgres 18's `uuidv7()` wouldn't cover SQLite.
- Signup sends option ids to the browser, so their creation times would become public.

**C. Position.** The most flexible. A new row gets the type's highest position plus one. Two simultaneous adds can get the same number, which the id tiebreak makes harmless unless reordering later needs positions to be unique. Reordering itself would be separate work (API and UI).

### Open questions

1. **Should signup follow the configure order?** That would let "Kindergarten" come before "Grade 1", but existing events' options would switch from alphabetical to today's arbitrary id order unless backfilled by visible values or reordered by hand. Backfilling by visible values conflicts with keeping the current configure order.
2. **Will admins need to reorder rows?** If so, only C supports it.

### Suggested direction

This is a suggestion, not a decision. If the answer to both questions is no, use A and change only `get_config`. If either is yes, use C, since an order that volunteers see will probably need to be adjustable.

### When implementing

- For A or C, generate the migration against Postgres (see [Changing the schema](../README.md#changing-the-schema)). Test it on databases that already have rows, on both SQLite and Postgres. A SQLite database built by `AUTO_CREATE_TABLES` won't gain the column at startup, because only missing tables are created.
- Add tests that a new row is last, that editing doesn't move it, and that existing rows keep their order.
- `row_number` in [test_configure_page.py](../tests/browser/test_configure_page.py) assumes id order and will need updating.
- If signup order changes, so must `test_option_order_uses_visible_values_only` and `test_options_order_by_calendar_start` in [test_fragment_visibility.py](../tests/api/test_fragment_visibility.py), and `test_options_render_by_interaction` in [test_volunteer_page.py](../tests/browser/test_volunteer_page.py).

## Options with no visible values

### Decision

**Every row of an offered enrichment type is an option volunteers can choose, whether or not it has visible values.** An option without any is shown as "(no details)". A type is offered while at least one of its fields is visible, so visibility is decided by type and field, never by row.

The rule is stated at the top of [test_fragment_visibility.py](../tests/api/test_fragment_visibility.py).

### What follows from it

- A row from Add Row can be chosen straight away, before Update Values has given it any values.
- A row whose values are all in hidden fields can be chosen too.
- Clearing a row's values, or hiding the fields they are in, doesn't withdraw it or undo volunteers' choices of it, as long as the type is still offered. `test_choice_whose_visible_values_are_all_hidden` in [test_visibility_flows.py](../tests/api/test_visibility_flows.py) covers hiding.
- To prepare a type out of volunteers' sight, keep all its fields hidden until it's ready. There is no equivalent for a single row.

### If it's revisited

- "No values" and "no visible values" are different rules. The second would also withdraw rows that deliberately have only hidden values.
- Withdrawing a row needs a rule for volunteers who already chose it. Links to options that aren't selectable survive saves untouched, so in a single-choice type a volunteer could pick another option and end up with two. See [Single-choice limit](#single-choice-limit).
- An explicit draft state on each row would avoid inferring readiness from its values, but needs a migration and admin UI.

## Switching to single-choice

**Today:** changing a type from multiselect to select is refused while any volunteer has chosen several of its options. The admin gets only a count, with no way to see who is affected or to resolve it.

**Needed:** a resolution workflow, for example showing who is affected and letting the admin pick the option each keeps, or contact them.

**Test:** `test_switch_refusal_supports_resolution` in [test_enrichment_interaction.py](../tests/api/test_enrichment_interaction.py). Its assertion is a placeholder to replace with the real design.

## Single-choice limit

**Today:** "at most one option" of a select type is checked against the submitted choices when a volunteer saves. Neither the models nor the database enforce it, so an offer can end up with two:

- **Through simultaneous saves, now.** If an offer has no choice in a type and two saves each add a different option, both succeed. The unique constraint covers only offer and option together. This was reproduced on SQLite by committing the second save before the first one's first write. It hasn't been run on Postgres, but nothing in the code locks the offer before reading it or raises the isolation level from the default READ COMMITTED.
- **Through any other path that creates links,** such as future staff-made links, or [withdrawing a row](#options-with-no-visible-values) that volunteers chose.

**Needed:** enforce the limit where every path goes through (model or database). A check in the model alone won't stop the simultaneous case, which needs a database constraint or a lock.

**Test:** `test_single_choice_type_never_gets_two_links` in [test_visibility_flows.py](../tests/api/test_visibility_flows.py). It doesn't cover simultaneous saves, so add a test for those in [test_pg_concurrency.py](../tests/postgres/test_pg_concurrency.py).

## Saving from a stale signup page

**Today:** if an admin hides a type after the page loaded and the volunteer adds one of its options, the whole save is refused. The message is `enrichments not selectable at this event: [<uuid>]`, which a volunteer can't act on. Their other edits stay in the form but aren't saved, and reloading the page loses them.

**Needed:** a message and workflow the volunteer can act on, without losing their other edits.

**Test:** `test_stale_page_submission_is_handled_for_the_volunteer` in [test_visibility_flows.py](../tests/api/test_visibility_flows.py). Its assertions are placeholders to replace with the real design.

## Concurrent signup saves

**Today:** when two saves add the same window to an existing offer at once, the loser gets a 500 instead of the intended 409 ("this sign-up was changed at the same time; please try again"). In `save_offer` in [api/routes.py](../api/routes.py), reading `offer.offer_enrichments` autoflushes the new window's INSERT, so the `IntegrityError` is raised outside the `try` around `commit()`.

**Needed:** return the 409 for this race too.

**Test:** `test_two_saves_adding_the_same_window` in [test_pg_concurrency.py](../tests/postgres/test_pg_concurrency.py).

## Volunteer authentication

**Today:** a volunteer is identified only by the email in the URL. Anyone who knows it can read or replace that volunteer's signup through `get_offer` and `save_offer` in [api/routes.py](../api/routes.py). The signup page's review step before overwriting an existing signup guards against accidents and is not access control.

**Why deferred:** proper email and calendar event support will in effect change the authentication model completely, so work on the current one would be wasted.

**When picked up:** design it as part of the email work.

## Overwrites from two signup tabs

**Today:** a save replaces the whole signup. If tab A loads, tab B saves, then A saves, B's change is lost without warning. Unlike the races above, the saves don't need to be simultaneous.

**Why deferred:** along with authentication, until the email and calendar work reshapes this flow.

**When picked up:** a new authentication model won't fix this by itself. If saving still replaces the whole signup, it needs a version check: send the `updated_on` that was loaded and answer 409 if it has changed. The check and the write have to be atomic. Rechecking in the page before each save would only narrow the gap.

## Overwrites from two configure pages

**Today:** Update Values sends every value of the type, including untouched ones, so it overwrites whatever another admin or tab saved since the page loaded. Edits carried across the page's own reloads are checked against the server's values, but Update Values is not.

**When picked up:** this doesn't depend on volunteer authentication. Either send only the edited values, which leaves conflicts only where both changed the same value, or send each value as loaded and refuse those that have changed. See `update_values` in [api/event_config.py](../api/event_config.py) and `bindValuesForm` in [admin_configure.js](../web/static/admin_configure.js).

## Password changes and existing sessions

**Today:** changing a user's password doesn't end their sessions. `update_user` in [api/admin.py](../api/admin.py) never calls `revoke_tokens` ([api/auth.py](../api/auth.py)), whose only caller is logout. After resetting the password of a compromised account, whoever holds its session keeps it for up to 8 hours (`AUTH_TOKEN_MAX_AGE`). A superuser has no direct way to end another user's sessions. Deleting the user does end them.

**When picked up:** first decide whether this is intended, as nothing records that it is. If it isn't, call `revoke_tokens` when the password changes, in the same commit. That would also sign out superusers who change their own password, unless they are issued a new token. This is admin authentication, so it doesn't have to wait for the [volunteer authentication](#volunteer-authentication) work.

## README setup order for Postgres

**Today:** [Local development](../README.md#local-development) says to set `DATABASE_URL`, run `db upgrade`, and then set `AUTO_CREATE_TABLES=0`. That fails on an empty database with `DuplicateTable`: `flask --app api` starts the app, which creates every table before the first migration runs. Setting the variable after the failure doesn't help, as the tables are already there.

**When picked up:** change the README to set `AUTO_CREATE_TABLES=0` before any `flask --app api` command or `run_api.py`. That order works. The AWS deployment is unaffected, as [template.yaml](../template.yaml) already sets it.

**Until then:** use that order. If an empty database has already hit this, recreate it and start again.

## Migrating auto-created SQLite databases

**Today:** by default the API creates missing tables on startup (`create_app` in [api/__init__.py](../api/__init__.py)) without recording a migration revision. When a later release adds a migration:

- `db upgrade` starts from the first migration and fails with "table ... already exists".
- Starting the app doesn't help, as it adds missing tables but never missing columns. Code that uses a new column then fails. Without `app_user.token_version`, for example, admin sign-in returns a 500.

**When picked up:** either have local setup use migrations (`AUTO_CREATE_TABLES=0`, then `db upgrade`), or stamp the head revision when tables are created in an empty database. Stamping must never happen on a database that already had tables, for the reason below.

**Until then:** back up the file, then with `AUTO_CREATE_TABLES=0`:

1. `flask --app api db stamp <revision>`, naming the revision that matches the schema the file has now.
2. `flask --app api db upgrade`
3. `flask --app api db check`, which should find no new operations.

Don't use `stamp head` unless the schema is current. On an older file it succeeds, and so does `db upgrade` afterwards, but the missing columns are never added. Only `db check` shows it. To recover, stamp the correct revision and upgrade again.
