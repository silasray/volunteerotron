# Planning

Design notes for known issues, planned work and design decisions.

| Item | Status |
|---|---|
| [Enrichment row order](#enrichment-row-order) | Implemented (2026-12-19). Postgres tests passed (2026-12-19). |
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
| [Retrying after a session expires](#retrying-after-a-session-expires) | Open. Not scheduled. |
| [Manage page at full width](#manage-page-at-full-width) | Open. Not scheduled. |
| [Editing order values directly](#editing-order-values-directly) | Idea to consider. Not scheduled. |

## Design guidelines

- **The signup page should be comfortable on mobile.**
- **The admin pages are designed for desktop browsers first.** Nothing may be blocked on mobile, but admin behaviors don't need to be optimized for it.
- **A layout may not fit the window, but it must never make a feature inaccessible.**

## Enrichment row order

Designed and implemented 2026-12-19, mainly in [api/ordering.py](../api/ordering.py). The Postgres tests passed the same day.

### Goals

- Admins can arrange rows by drag and drop, or sort them by their values.
- The admin page and the signup page show rows in the same order.
- A new row appears at the bottom.

The manage page shows only computed columns, not lists of rows, so it isn't affected.

### Model

- A new content type, `row_order`. An `EnrichmentFragmentType` of this type is a field like any other: named, hidden or shown, added and deleted. There is at most one per enrichment type.
- Its values are integers, one per row, in a new table alongside `TextEnrichment` and `CalendarEnrichment`.
- `EnrichmentFragmentType` gains an integer sort priority, default 0.
- `Enrichment.position` is not needed.

The one-per-type rule is checked in the API while holding the enrichment type's lock, so it needs no extra index.

### Sort order

Priority 0 means the field isn't sorted by. Otherwise lower numbers sort first. Fields with equal priority are taken with `row_order` first, then left to right: the admin page's column order, which is by field name.

| Content type | Ascending by |
|---|---|
| `row_order` | Number |
| `text` | Value, ignoring case |
| `calendar` | Start, then end |

- Empty values sort last.
- Rows that tie on every sorted field, including when no field has a priority, are ordered by their other visible values, left to right, then by id. A `row_order` field at priority 0 plays no part.
- **Hidden fields sort like any other.** The server does the sorting, and hidden values never go to volunteers. The order can hint at them, but only if an admin gives a hidden field a priority.

Sorting is an `ORDER BY` with a join for each sorted field, built in one shared place in the API.

A `row_order` field is created with priority 1, so manual order overrides other priorities. Changing it to anything but 1 shows a warning to confirm. Cancelling returns the box to the saved priority. Other fields are created with priority 0.

### Setting a priority

- A typed value is entered on Enter or on leaving the box.
- It saves immediately and keeps unsaved cell edits, through the field's `PATCH` endpoint.
- Anything but a whole number of 0 or more shows an error. The typed value stays in the box, and the saved priority doesn't change.

### The `row_order` field

- An enrichment without one shows an **Add Row Order** button to the right of the field headers. Tooltip: "Arrange rows by drag and drop. This overrides other sort priorities."
- The button, the only way to add one, opens the usual Add Field dialog with the content type preset. The dialog's content type list doesn't offer `row_order`. The admin chooses the name, and the usual duplicate name rule applies.
- New enrichment types get one automatically, named "Order".
- It is created hidden. Hiding and showing then work as for any field: if shown, volunteers see the numbers, and it counts as a visible field that makes the enrichment available.
- It is always the rightmost column. Values are displayed and can't be edited. Dialogs that name a row by its values include the number.
- Its column's Delete button deletes the field and its values after a confirmation, like any field with values. The manual order is lost.
- Adding it to an enrichment with rows numbers them 1,000,000, 2,000,000 and so on, in the order the other sort rules give, so nothing moves.

### Positions

- Spacing is 1,000,000.
- A new row gets the last number plus 1,000,000.
- A moved row gets a number between its new neighbors. Moving to the top or bottom steps 1,000,000 past the end, but never below 1.
- A move writes only the moved row. When there is no free number for it, it ties with a neighbor, and the usual tie rules order the two until rows are dragged apart. Numbers are shown, so an admin can see a tie.
- If a new row's number wouldn't fit in a 32-bit integer, the type's rows are renumbered in the same transaction.
- Deleting a row leaves a gap.
- Adds, moves and deletes, including of a whole enrichment, lock the enrichment type.
- A list too long to renumber (over 2,147 rows) is refused with a clear error.

### Dragging

- Available only with a `row_order` field whose priority isn't 0. Otherwise there are no handles or arrow key moves.
- Priority 0 affects only sorting and dragging. The field still numbers new rows, so restoring the priority restores the arrangement.
- Allowed only between rows that tie on every field sorted ahead of `row_order`.
- Drag a handle, in its own column on the left, or use the up and down arrow keys. Rows shift as you drag, Escape cancels, and the move saves on release.
- The page sends the two new neighbors from the same tie group, with null at the group's edge. The server takes the number midway between them, or 1,000,000 before or after the only one. The result is kept between 1 and the largest 32-bit integer.
- The request names the two neighbors. If they are no longer adjacent, or a named row is gone, the server answers 409 and the page reloads with a message, keeping unsaved edits.
- If the server doesn't respond, the rows snap back and a dialog explains, with no reload.
- If two admins move the same row, the last move wins.
- The enrichment's text boxes are briefly disabled while a move saves. Success shows no message.

### Unsaved edits

Rows never move while an admin is typing. They take their new order after saving.

### Migration

- Every existing enrichment type gets a hidden `row_order` field named "Order", with priority 1. Rows are numbered in the order signup shows them today, so volunteers see no change: by visible values in field name order, comparing case as today, rows without any first, then by id. A type with every field hidden is numbered by id.
- An existing type with a field already named "Order" ends up with two. Only the content type matters.
- Other fields get priority 0.
- This replaces the unreleased `position` migration (`d5b8e2a1f637`). A database upgraded with it must be downgraded first.
- Downgrading removes the `row_order` fields and their values.

Two database limits the migration handles. Only the SQLite one has been tried:

- **Postgres** can't use a new enum value in the transaction that adds it, so adding `row_order` must be committed before the fields are inserted.
- **SQLite** needs `enrichment_fragment_type` rebuilt to allow the new value. Other tables refer to it and foreign keys are enforced, so test on a database that has values.

### Rollout

- A SQLite database built by `AUTO_CREATE_TABLES` needs [stamping and upgrading](#migrating-auto-created-sqlite-databases).
- On AWS, run `migrate` right after `sam deploy`. Code that reads the new column fails until it finishes.

### Tests

- Sorting: each content type, priorities and ties, empty values, the fallback, and hidden fields, whose values must not reach volunteers.
- The admin and signup pages give the same order.
- The `row_order` field: added by default, one per type, not editable, removed and re-added without rows moving.
- Positions: adds, moves, moves within a tie group, stale moves, ties and renumbering.
- Priorities: invalid input, and the warning with its cancel.
- Reordering with unsaved edits, including a refused move.
- The migration on SQLite and Postgres with data, including time slots staying in start order.
- Concurrent adds and moves on Postgres.

### Alternatives considered

| Option | Why not |
|---|---|
| `position` column on `Enrichment` | Separate from value sorting, so each needs its own rules |
| Creation time, or time-ordered ids | No reordering |
| Linked list | Every read has to walk the chain, and a faulty write can break it |
| Separate ordering table | Renumbers as many rows, and adds a join |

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

## Retrying after a session expires

**Today:** when an admin's session has expired, a background save fails with advice to sign in again in another tab and retry. From reading the code, the retry fails too: signing in issues a new CSRF token, and the open page still sends the old one (`login` and `_check_csrf` in [web/admin.py](../web/admin.py)). Reloading works but loses unsaved edits. It hasn't been reproduced.

**Needed:** let the open page retry successfully, or keep its edits across a reload. It affects every background save ([admin_forms.js](../web/static/admin_forms.js), and Update Values and row moves in [admin_configure.js](../web/static/admin_configure.js)).

## Manage page at full width

**Today:** admin pages use the whole window width, but the manage page's layout hasn't been adapted to it. On a very wide screen the windows and the email list stretch across the page, far from the Sort panel.

**Needed:** adapt the manage page layout to the full window width, following the [design guidelines](#design-guidelines).

## Editing order values directly

**Today:** `row_order` numbers are shown but can't be edited; dragging is the only way to change them. Moves can leave rows with equal numbers, which an admin clears by dragging (see [Enrichment row order](#enrichment-row-order)).

**To consider:** some form of "advanced" mode that lets an admin edit the ordering values directly.
