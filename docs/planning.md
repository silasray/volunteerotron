# Planning

Design notes for known issues, planned work and design decisions. Larger features also get an implementation plan in [implementation/](implementation/), split into chunks that can each be reviewed on their own.

| Item | Status |
|---|---|
| [Admin commands reachable from the web function](#admin-commands-reachable-from-the-web-function) | Implemented and deployed (2026-12-21). [Deployment steps](#deploying-the-admin-command-split-2026-12-21). |
| [Enrichment row order](#enrichment-row-order) | Implemented (2026-12-19). Postgres tests passed (2026-12-19). Deployed (2026-12-21). |
| [Options with no visible values](#options-with-no-visible-values) | Design decision. Current behavior, no change planned. |
| [Switching to single-choice](#switching-to-single-choice) | TODO (expected-failure test). |
| [Single-choice limit](#single-choice-limit) | TODO (expected-failure test). Can happen today. |
| [Saving from a stale signup page](#saving-from-a-stale-signup-page) | TODO (expected-failure test). |
| [Concurrent signup saves](#concurrent-signup-saves) | TODO (expected-failure test). |
| [Emailed signup links](#emailed-signup-links) | Designed (2026-12-21). Not implemented. [Implementation plan](implementation/email-v1/README.md). [Deployment checklist](#deployment-checklist). |
| [Later email features](#later-email-features) | Recorded (2026-12-21). Not scheduled. |
| [Current-state design document](#current-state-design-document) | Deferred (2026-12-21). Not scheduled. |
| [Monitoring](#monitoring) | Separate initiative. Not designed or scheduled. |
| [Volunteer authentication](#volunteer-authentication) | Designed (2026-12-21) as [emailed signup links](#emailed-signup-links). |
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

## Admin commands reachable from the web function

**Priority: high.** Independent of the email work. Implemented and deployed 2026-12-21.

**Before:** one function, `ApiFunction`, handled both the web app's requests and the admin commands `bootstrap-db`, `migrate` and `create-user`. The web function could invoke it, and AWS permissions apply to a whole function, not to a kind of payload. The web code only sent requests, but someone who compromised the web function could have run `create-user` and made themselves a superuser.

**Now:** the commands run in `AdminFunction` (`admin_handler` in [lambda_handlers.py](../lambda_handlers.py)), built from the same code package, which nothing in the stack may invoke. `ApiFunction` handles requests only. The web function's permission names `ApiFunction` exactly, as SAM's `LambdaInvokePolicy` also allows any function whose name begins with that one ([template.yaml](../template.yaml)). No default credentials are needed: the first superuser is still created with `create-user`, by someone with AWS access.

**Email:** [emailed signup links](#emailed-signup-links) adds mail commands, which return volunteers' links. They go on a third function, not this one, so the mailer can't run `create-user`.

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

## Emailed signup links

Designed 2026-12-21. Not implemented. This is phase 1 of email support. Built in the order given by the [implementation plan](implementation/email-v1/README.md).

### Scope

In phase 1, a volunteer is emailed a private link to their signup, and the link replaces loading a signup by typing an email address. Replies go to people; the app receives no mail. Each event can set its own Reply-To address.

Later phases, which phase 1 should leave room for:

- Admin email: password recovery and credential management.
- Calendar invites and updates to volunteers, and their responses back to the app.
- Configurable email for events and organizations (see [Later email features](#later-email-features)).
- Other delivery channels, starting with Discord. v1 builds none, but [leaves room for them](#other-delivery-channels).

### Users

- **Admin users** have login credentials. They have no email address today.
- **Volunteers** have no credentials. Their only way back to a signup is the link sent to their email.

### Volunteer flows

| Case | Behavior |
|---|---|
| New address for the event | Save the signup and email its link. The page stays on the signup and can keep saving it. |
| Address already signed up for the event | Save nothing and send nothing. The page says the address is already signed up and offers to email its link. |
| Lost link | The volunteer asks for the link by entering their address. It's emailed if a signup exists. |
| Opening a link | The page loads that signup. Saving updates it. The address can't be changed. |

- **Only two things send email in v1:** creating a signup, and asking for its link. Saving changes sends nothing.
- A signup attempt reveals whether an address is already signed up. Hiding that isn't possible while a new volunteer can keep editing on the page. Probing is rate limited, and trying an address that isn't signed up creates a signup and emails its owner.
- A link request answers the same whether or not a signup exists, so it can't be used to probe silently.
- The confirmation shows the address entered, so a typo can be noticed.
- A new signup is saved before its address is verified, so someone can sign up an address they don't own. The owner gets the email and can uncheck everything from the link. Deleting the signup is a [later feature](#later-email-features).
- The Load button and the merge-and-review step on Submit go away ([volunteer.js](../web/static/volunteer.js)).

### Links

- A link is the event's volunteer page with a token in the URL fragment (`#...`). Fragments aren't sent to the server, so tokens stay out of access logs. The page sends the token in a request header.
- The token is the signup's id, its link version and an HMAC of both, keyed with a new generated secret, `LINK_SECRET_KEY`, which the web app doesn't have.
- No token is stored, and the app can recreate a signup's link at any time.
- Links don't expire. There is no reliable "end of event", since an admin can add a window at any time.
- There is no revocation in v1. The link version is there so it can be added without breaking links.
- The key is separate from `API_SECRET_KEY` because replacing it breaks every link.
- Opening a link changes nothing except marking the signup verified (see [Soft verification](#soft-verification)).

### Editing after signup

- Creating a signup returns a **session token** to the page, not the link. It saves the same signup and expires after two hours. It also carries its expiry and is signed for a separate purpose, so it can't pass as a link.
- The page keeps it in memory only. After a reload, the volunteer uses the emailed link.
- When a save is refused because the session expired, the page keeps what's on screen, says nothing since the last save was stored, and offers to email the link.
- The link isn't returned because whoever typed the address may not own it. They would keep access for good, instead of for two hours.
- While the page is on a signup, the address can't be changed.
- A **Clear form** button empties the form and unlocks the address, to start another signup. It drops the page's token, including one from a link, which it also removes from the URL. The saved signup doesn't change. If there are unsaved changes, it asks first.
- A note by the email field says: "Already signed up? Use the link in your email to view or change your signup." The offer to email the link stays available for anyone who can't find it.

### Page states and transitions

| State | How the volunteer gets there | Email field | Saves with |
|---|---|---|---|
| **Blank** | Opening or reloading the page without a link, or Clear form | Editable | Nothing yet: Submit creates a signup |
| **Taken** | Submit for an address already signed up | Editable | Nothing |
| **Session** | Submit created a signup | Locked | Session token |
| **Expired** | A save in Session was refused after two hours | Locked | Nothing |
| **Linked** | Opening the emailed link | Locked | Link token |
| **Bad link** | Opening a link that's altered or for another event | Editable | Nothing yet, as in Blank |

"Email me my link" is available in every state. It uses the address in the field and answers the same whether or not a signup exists.

| From | Action or event | Result | To |
|---|---|---|---|
| Blank | Submit, new address | Saved. Link emailed. "Check your email", showing the address. | Session |
| Blank | Submit, address already signed up | Nothing saved or sent. The page says so and that these choices weren't saved. Entries stay. | Taken |
| Blank | Submit refused: invalid input, a choice no longer offered, rate limit, or server unreachable | Error. Entries stay. | Blank |
| Blank | Submit saved but the response was lost, then Submit again | "Already signed up". The link was still emailed. | Taken |
| Blank | Email me my link | The same answer for any valid address | Blank |
| Blank | Reload, or back and forward | The browser may restore typed values. Nothing was saved. | Blank |
| Taken | Change the address and Submit | As Submit from Blank | Session or Taken |
| Taken | Email me my link | Link emailed. Following it loads the saved signup, not the entries on this page. | Taken |
| Session | Save | Saved. No email. | Session |
| Session or Linked | Save refused for another reason, such as a choice no longer offered | Error. Entries stay. | Unchanged |
| Session | Wait past two hours | Nothing visible until the next save | Session |
| Session | Save after two hours | The expiry message above. Entries stay. | Expired |
| Session | Reload, or close the tab | The session is lost. Saved data is safe, unsaved changes are lost. The restored address gives "already signed up" on Submit. | Blank |
| Session | Leave the page, then come back with the back button | Either the page is as it was, or it reloads | Session or Blank |
| Session | Clear form | Asks first if there are unsaved changes | Blank |
| Session | Open the emailed link in another tab | Two tabs on one signup. The last save wins. | Session, plus Linked |
| Any | Put a link in this tab's address bar | Only the fragment changes, so the browser doesn't reload. The page must watch for this (`hashchange`) and load the link, asking first if there are unsaved changes. | Linked or Bad link |
| Session | Mistyped the address | No email arrives. To fix: uncheck everything and save, then Clear form and sign up again. | Blank |
| Expired | Save again | The same message | Expired |
| Expired | Email me my link, then follow it | Loads the saved signup. The old tab still shows the unsaved entries. | Linked, in the new tab |
| Expired | Reload or Clear form | Entries are dropped, after asking on Clear | Blank |
| Linked | Page load | The saved signup replaces anything the browser restored. Marked verified the first time. | Linked |
| Linked | Save | Saved. No email. | Linked |
| Linked | Reload | Loads the saved signup again. Unsaved changes are lost. | Linked |
| Linked | Clear form | Removes the token from the page and the URL | Blank |
| Linked | Open the same link in another tab | Two tabs on one signup. The last save wins. | Linked |
| Linked | Load fails: server unreachable | Error asking to reload. Submit is disabled, so an empty form can't overwrite the signup. | Linked |
| Bad link | Page load | "That link doesn't work", offering to email a new one. The fragment is removed. | Bad link |
| Bad link | Submit | As Submit from Blank | Session or Taken |

In every state:

- Controls are locked while a request is in progress, as today, so a double click can't submit twice.
- A failed mailer trigger doesn't change what the page shows. The schedule sends the message later.
- Leaving or reloading with unsaved changes gives no warning, as today.

### Soft verification

Opening the emailed link shows that the address received it. Nothing waits on this: an unverified signup works like any other. It exists so that admins have a way to sort out spam signups.

- A signup is marked verified, with the time, the first time it's loaded with its link. A session token doesn't count. Marking it doesn't change `updated_on`, which tracks only what the volunteer provides.
- The manage page shows it through a new provider in [enrichment_providers.py](../api/enrichment_providers.py): a column, "Email verified", for every event, holding the verification time.
- That needs a new column kind, `timestamp`, beside `boolean`, `text` and `number`. It isn't a stored field's content type. The provider sends an ISO 8601 time, or null if unverified.
- **Display:** the manage page's template draws column values as they arrive ([admin_manage.html](../web/templates/admin_manage.html)), so [admin_manage.js](../web/static/admin_manage.js) must reformat these in the browser's zone. Unverified shows "–", like other empty values.
- **Filter:** "On or after" or "Before", with a date. No date means any. An unverified signup counts as earlier than every date, so "On or after" an early date gives the verified ones and "Before" it gives the unverified ones. It takes two controls, where each filter today has one.
- **Sort:** verified rows can be moved to the top or bottom, as true booleans can. The Sort panel's empty message, which mentions only yes/no columns, needs rewording.
- v1 doesn't remove signups. A real volunteer who never opened the link looks the same as spam.
- The migration marks existing signups verified, so they aren't mistaken for spam.
- It isn't proof: a mail scanner that runs the page's script would also verify a signup.
- Filtering doesn't undo the mail already sent. Spam with made-up addresses causes bounces, which can get SES sending paused. The per-IP [rate limits](#rate-limits) are the only guard against that in v1.

### API

| Endpoint | Purpose |
|---|---|
| `POST /<organization>/<event_name>/offers` | Create a signup and return it with a session token. Answer 409 if the address is already signed up. |
| `GET` and `PUT /<organization>/<event_name>/offer` | Read and save the signup named by a link or session token. |
| `POST /<organization>/<event_name>/link-requests` | Queue the link for an address. |
| The configure page's admin endpoints | Read and set the event's Reply-To. |

- The web app relays the three signup endpoints, as it relays signups today.
- **Remove `GET` and `PUT .../offers/<email>`** and their web relays. Security doesn't improve while they exist. About 20 test files call them and need updating, including some expected-failure tests for other items.
- `POST` endpoints are [rate limited](#rate-limits).
- Emails contain no text typed into the form, such as the name, so the form can't be used to send someone else's message.

#### Rate limits

Only creating a signup and asking for a link are limited. Loading and saving aren't. Each limit is one count covering both requests.

| Counted by | Limit | Purpose |
|---|---|---|
| Email address, per event | 3 an hour, 10 a day | Stops repeat mail to one inbox |
| Client IP, per event | 10 a minute, 60 an hour | Stops one client hammering an event |
| Client IP, site-wide | 300 an hour | Backstop only, far above normal use |

The tight limits are per event, so someone active in many events isn't held back. The site-wide limit is there because per-event limits alone give an abuser a fresh allowance for every event. These are starting values.

### Sending

Through Amazon SES. The API Lambda has no route to the internet, so it queues mail and another function sends it.

1. In the same transaction as the signup, the API adds a row to a new outbox table.
2. The web Lambda then invokes a new mailer Lambda, outside the VPC, without waiting for it. A schedule, every minute, also invokes it to retry anything unsent.
3. The mailer invokes a new mail queue function, in the private network, to claim pending messages, naming the [channels](#other-delivery-channels) it can deliver (only email in v1). It renders them, with their links.
4. The mailer sends each one through SES and reports the result back.

- Claiming and reporting are commands on the mail queue function, which only the mailer may invoke. The web app can't reach them, and the mailer can't reach the API function or the admin commands.
- Claiming a message adds a row to a second table, one per attempt, and sets the earliest time the message can be claimed again: 1, 2, 4 and then 8 minutes later. The mailer's report fills in how the attempt ended. A claim that is never reported has no outcome, and the message is retried all the same. In that case it can be sent twice, which is harmless.
- After 6 attempts, about 23 to 28 minutes after the first, the message is given up on: claiming the 6th clears its next attempt time.
- An attempt ends as `sent` (the transport took it), `failed` (it may work later, so it's retried), `refused` (the app declined to send it, such as a recipient the test stack doesn't allow; not retried) or `cancelled` (its signup or event went away first). Its detail is the SES message id for `sent`, and the reason otherwise.
- A message's next attempt time is empty once nothing more will happen to it, whether it was sent, refused, cancelled or given up. Its last attempt says which.
- An outbox row records its channel (always `email` in v1), the recipient's address on that channel, From name and address, Reply-To and the signup it's about. It never holds the token. It has no kind: v1 sends one message. See [Later email features](#later-email-features).
- The From name, From address and Reply-To are the email channel's. Other channels leave them empty. An email message must have a From address.
- Deleting a signup keeps its outbox rows, as the record of what was sent, and leaves them pointing at nothing. The database refuses the delete while a message is still due, so cancel its mail first. The rows still hold the address, so deleting a person's data, a volunteer's or an admin's, has to scrub it too. See [Later email features](#later-email-features).
- In Lambda the API only queues mail. Outside Lambda there is no mailer. See [Testing approach](#testing-approach).

### Sender

- **From** is one address from configuration for every event: `volunteers@silas.nyc`.
- **Reply-To** is the event's address if it has one, and otherwise the same default.
- Replies usually quote the original, including the volunteer's link, so whoever reads them can change that signup. Keep the default group or mailbox private.

### Event Reply-To

- A new optional field on the event, set on the configure page by an organization admin, like the event's other settings. Clearing it restores the default.
- It must be a single plain address: no display name, list or line breaks. It names an address, not a person: [later](#later-email-features) it may point at a user instead.
- It isn't verified in v1. A typo sends volunteers' replies, and their links, to the wrong place, so the page shows the address in use.
- Volunteers see it in their mail, but the public volunteer form data doesn't include it.
- A queued message keeps the Reply-To it was created with.

### Other delivery channels

Recorded 2027-01-01. Nothing here is built in v1. It says what v1 leaves room for, so that a Discord integration extends what email v1 builds instead of reworking it. Discord's three useful shapes:

| Shape | What it does | What it needs beyond v1 |
|---|---|---|
| **A. Channel posts** | Notices to organizers in a Discord channel, through a webhook or a bot | A per-event setting (the webhook URL is a secret), a kind of message for organizers, and a transport |
| **B. Direct messages to volunteers** | Delivers a volunteer's link privately, as email does | A verified Discord user ID for the volunteer (Discord sign-in), a channel choice on the signup, and a bot |
| **C. Scheduled events** | A Discord event per window, the closest thing to a calendar invite. Volunteers mark "Interested", and the app reads who did. | Stored Discord event ids, a sync step and a poll, alongside the calendar-invite work |

#### What v1 does for them

- **The outbox has a channel.** `OutboxMessage.channel` holds `email`, the only value v1 writes. `recipient` is an address on that channel: a Discord user ID for a direct message, or a channel ID for a post. The sender fields become optional for other channels, and a `CHECK` keeps them required for email. Added by [02a](implementation/email-v1/02a-outbox-channels.md), since chunk 02 is done.
- **The channel isn't a `CHECK`ed list.** Code knows the channels, and a message on a channel nothing can deliver is refused and recorded. Adding one needs no migration of the outbox.
- **Claims name their channels.** The mailer says which channels it has a transport for, and a claim returns only those. A mailer that can't send Discord leaves Discord messages waiting, so a channel can be rolled out, or switched off, without touching email.
- **Rendering and transports are per channel.** A claim returns a rendered message with its channel, recipient and a body that only that channel's transport reads. The delivery loop never looks inside it. `MAIL_TRANSPORT` is email's setting, and a channel adds its own.
- **A link is the same on every channel.** The token is a signup's id, link version and HMAC, and doesn't depend on how it's delivered. A direct message can carry the link as an email does.
- **Nothing a volunteer typed goes into a message on any channel.** On Discord that also stops them injecting mentions.
- **Email stays a signup's identity.** A signup is unique by event and address, and a volunteer always has one. Discord attaches to a signup as another way to reach it, and doesn't replace the address. Discord-only volunteers would change the signup's key, the flows and the [page states](#page-states-and-transitions). That would be a redesign, not an extension.
- **The mailer is the place for outbound calls.** It's outside the private network, so it can reach Discord, and the API can't. It already runs every minute, which is when a later step could sync scheduled events and poll for responses.
- **The mail queue function's commands are a list.** v1 has claim and report. Later commands, such as recording a Discord event's id, are added to it, and each has to be checked in [test_template.py](../tests/unit/test_template.py) to be unreachable from the web function.

#### What stays for later

- **Channel posts (A)** are organizer notices, a second kind of message. They can't carry a volunteer's link, because everyone in the channel could open it. The [kinds table](#later-email-features) is added then, and the renderer is chosen by kind and channel. The webhook URL is stored on the event or organization, kept out of volunteer-facing data, and given to the mailer in the claim, not kept in the outbox. Only URLs of the form `https://discord.com/api/webhooks/...` are accepted.
- **Direct messages (B)** need a Discord user ID that the volunteer has proven is theirs, which means Discord OAuth with the `identify` scope. The code exchange needs the internet, so it runs in the web function, which isn't in the private network. It then has to hand the ID to the API in a way the API can trust, a new path between the two. The ID, the volunteer's preferred channel and a way to mark the signup verified from Discord are added to the signup. A message to someone with direct messages closed fails, and falls back to email.
- **Scheduled events (C)** need a table for the Discord event id of each window, a sync step that creates and updates events, and a poll of who is interested. It isn't an outbox message, and it shares the mailer's schedule and network position.
- **Secrets:** the bot token is the mailer's only. The OAuth client secret is the web function's only.
- **Configuration** follows the closest-wins rule in [Later email features](#later-email-features): event, then organization, then the default.

### Setup

#### AWS resources

All in [template.yaml](../template.yaml), in the stack's region:

| Resource | Details |
|---|---|
| `MailQueueFunction` | In the private network, set up to reach the database as `ApiFunction` is. Takes only the claim and report commands. Same code package. |
| `MailerFunction` | Outside the VPC. Handler in [lambda_handlers.py](../lambda_handlers.py), so the build script needs no change. It builds no Flask app. Timeout 50 seconds. |
| Schedule on the mailer | A SAM `Schedule` event, `rate(1 minute)` |
| `LinkSecretKeySecret` | Generated like the other app keys. Retained if the stack is deleted, as losing it breaks every link. About $0.40 a month. |

The private network gets no new route, endpoint or NAT gateway.

#### Permissions

| Function | May | Policy |
|---|---|---|
| Web | Invoke the mailer (new) | `lambda:InvokeFunction` on `MailerFunction`'s ARN |
| Web | Invoke the API (existing) | Unchanged |
| Mailer | Invoke the mail queue, to claim and report | `lambda:InvokeFunction` on `MailQueueFunction`'s ARN |
| Mailer | Send mail | `ses:SendEmail` on the `silas.nyc` identity, with a condition that `ses:FromAddress` is the sender address |
| API | Nothing new | It neither sends nor invokes |
| Mail queue | Connect to the database | As `ApiFunction` |

On the test stack, also limit recipients with `ForAllValues:StringLike` on `ses:Recipients`. In the SES sandbox, the policy may also have to cover the recipients' verified identities.

#### Settings

| Setting | API | Mail queue | Web | Mailer |
|---|---|---|---|---|
| Database settings | Already set | Yes | | |
| `LINK_SECRET_KEY`, from the secret, resolved at deploy | Yes | Yes | | |
| `SITE_URL`, for building links | | Yes | | |
| `MAIL_FROM`, the sender and default Reply-To | Yes | | | |
| `MAILER_FUNCTION_NAME` | | | Yes | |
| `MAIL_QUEUE_FUNCTION_NAME` | | | | Yes |
| `MAIL_TRANSPORT=ses` | | | | Yes |
| `MAIL_ALLOWED_RECIPIENTS`, test stack only | | | | Yes |

The API records the From address and Reply-To on each queued message. The mail queue function adds the link when it renders.

- **`SITE_URL`:** `https://<DomainName>/` once `DelegationComplete` is true. Before then, or without a domain, a new `SiteUrl` parameter filled from the `ExecuteApiUrl` output. Referring to the HTTP API from this function would risk a circular dependency.
- **Locally,** `LINK_SECRET_KEY`, `SITE_URL` and `MAIL_FROM` have development defaults, as `API_SECRET_KEY` does. In Lambda, a missing one is an error.
- **The web function invokes the mailer asynchronously,** and logs a failure without failing the request.
- **Batches:** a claim takes up to 5 messages. The shortest wait before another claim, 1 minute, is longer than the mailer's timeout. Concurrent mailers are safe, so no reserved concurrency is needed.
- **Logs** never include links or tokens.

#### SES

1. Verify the `silas.nyc` domain identity with Easy DKIM. This gives three CNAME records.
2. Set a custom MAIL FROM domain, `mail.silas.nyc`, so SPF also aligns for DMARC.
3. Turn on the account-level suppression list for bounces and complaints.
4. Leave email feedback forwarding on, so bounce notices reach the sender address.
5. Leave click and open tracking off, as click tracking rewrites links.
6. Request production access, as transactional mail. Describe the signup flow and how bounces and complaints are handled. Until it's granted, SES sends only to verified addresses.

Identities, DKIM records and production access are per region.

#### DNS, by hand in the `silas.nyc` zone

The stack doesn't write to this zone. The Google MX records don't change.

| Name | Type | Value |
|---|---|---|
| Three `<token>._domainkey.silas.nyc` | CNAME | From SES |
| `mail.silas.nyc` | MX | `10 feedback-smtp.<region>.amazonses.com` |
| `mail.silas.nyc` | TXT | `v=spf1 include:amazonses.com ~all` |
| `silas.nyc` | TXT | `v=spf1 include:_spf.google.com ~all` |
| `google._domainkey.silas.nyc` | TXT | From the Google Admin console |
| `_dmarc.silas.nyc` | TXT | `v=DMARC1; p=none; rua=mailto:<address for reports>` |

The last three cover existing Google mail, which already delivers through the MX records: no SPF or DMARC record was found on 2026-12-21, nor a DKIM key under Google's default name. If anything else sends as `silas.nyc`, add it to SPF. Keep DMARC at `p=none` until reports show all real mail passing.

#### Google Workspace

- Create `volunteers@silas.nyc` as a group, or an alias of one mailbox.
- A group must **accept mail from people outside the organization**, or volunteers' replies bounce. Check its spam moderation, and limit who can read the archive.
- Turn on DKIM for the domain in the Admin console, if it isn't already.

The [README](../README.md) needs these steps, the new settings and how local mail works.

### Deployment checklist

For the first deployment of email v1. The details are in [Setup](#setup) above. Delete this checklist once it's done, and update the status at the top.

#### Before deploying

Start the first two groups early: DNS changes take time to spread, and AWS has to approve production access.

A change isn't done until its **Verify** step passes. Rough upper limits on the waits, which aren't guarantees:

| Change | Can take up to |
|---|---|
| New or changed DNS records | 48 hours, though Route 53 is usually minutes |
| SES noticing DKIM and MAIL FROM records | 72 hours |
| SES production access | About a day for a reply, longer if AWS asks questions |
| Google DKIM and group settings | 48 hours |

Google Workspace (already receiving mail for `silas.nyc`, so the MX records stay as they are):

- [x] Create the `volunteers@silas.nyc` group or alias, if it doesn't exist.
- [x] For a group, allow mail from outside the organization, and limit who can read the archive. An alias of your own mailbox needs neither.
  - **Verify:** a message from an outside address arrives, not held for moderation.
- [x] Check the Admin console for whether DKIM is already authenticating `silas.nyc`. If it isn't, generate the key, publish its record, then select **Start authentication**. Publishing the record alone doesn't turn signing on.
  - **Verify:** the original of a message sent from Workspace to an outside Gmail address shows DKIM `PASS` for `silas.nyc`.
- [x] Add the SPF record. There was none on 2026-12-21. Include anything else that sends as `silas.nyc`.
  - **Verify:** that same original shows SPF `PASS`.
- [x] Add the DMARC record with `p=none`, with an address for reports. There was none on 2026-12-21.
  - **Verify:** the original shows DMARC `PASS`, and a first report arrives within a few days.

SES, in the stack's region:

- [x] Verify the `silas.nyc` identity and publish the three DKIM records.
- [x] Set the `mail.silas.nyc` MAIL FROM domain and publish its MX and TXT records.
  - **Verify:** `VerifiedForSendingStatus` is true, and both `DkimAttributes.Status` and `MailFromAttributes.MailFromDomainStatus` are `SUCCESS`:

    ```powershell
    aws sesv2 get-email-identity --email-identity silas.nyc --region <region>
    ```

- [x] Turn on the account-level suppression list, and leave feedback forwarding on.
  - **Verify:** `SuppressedReasons` from the next command lists `BOUNCE` and `COMPLAINT`, and `FeedbackForwardingStatus` from the previous one is true.
- [x] Request production access.
  - **Verify:** `ProductionAccessEnabled` is true, `EnforcementStatus` is `HEALTHY`, and `SendQuota` is enough:

    ```powershell
    aws sesv2 get-account --region <region>
    ```

- [x] Send a test message through SES before any code depends on it, to an outside mailbox:

  ```powershell
  aws sesv2 send-email --from-email-address volunteers@silas.nyc --destination ToAddresses=<you> --content "Simple={Subject={Data=Test},Body={Text={Data=Test}}}" --region <region>
  ```

  - **Verify:** it arrives outside spam, its original shows SPF, DKIM and DMARC `PASS`, and a reply reaches the group.
- [x] Send one to `bounce@simulator.amazonses.com` the same way.
  - **Verify:** the bounce notice arrives at `volunteers@silas.nyc`.

To see whether a DNS record is publicly visible yet, ask an outside resolver:

```powershell
Resolve-DnsName silas.nyc -Type TXT -Server 8.8.8.8                   # SPF
Resolve-DnsName _dmarc.silas.nyc -Type TXT -Server 8.8.8.8
Resolve-DnsName google._domainkey.silas.nyc -Type TXT -Server 8.8.8.8
Resolve-DnsName mail.silas.nyc -Type MX -Server 8.8.8.8
Resolve-DnsName mail.silas.nyc -Type TXT -Server 8.8.8.8
Resolve-DnsName <token>._domainkey.silas.nyc -Type CNAME -Server 8.8.8.8   # each of the three
```

The release:

- [x] The [admin command split](#admin-commands-reachable-from-the-web-function) is deployed and its steps are done.
- [ ] The whole test suite passes.
- [ ] The release has passed the checks on the [test stack](#deployed-test-stack).
- [ ] The README is updated.
- [ ] Check whether the site's domain is live. If not, the deploy needs the `SiteUrl` parameter.
- [ ] Take a database snapshot, as the release includes a migration.

#### Deploying

- [ ] Build, then `sam deploy --guided`, keeping the saved answers.
- [ ] Run `migrate` on the admin function straight away. Signups can fail until it finishes.
- [ ] If `SiteUrl` is needed, set it from the `ExecuteApiUrl` output and deploy again.

#### After deploying

- [ ] Check that the mailer's schedule is running.
  - **Verify:** its CloudWatch log shows a run every minute, without errors.
- [ ] Recheck `aws sesv2 get-account` a few days later, to see that `EnforcementStatus` is still `HEALTHY`.
- [ ] Set the Reply-To on each event that needs its own.
- [ ] Sign up with a real address. Check that the email arrives, outside the spam folder.
- [ ] In the message's original headers, check that SPF, DKIM and DMARC all pass.
- [ ] Open the link, change the signup and save.
- [ ] Reply to the email and check that it arrives at the Reply-To address.
- [ ] Request a link for that address and check that it arrives.
- [ ] On the manage page, check that "Email verified" shows the time, and try the filter.
- [ ] Check that the old address, `/<organization>/<event_name>/volunteer/offer?email=...` on the site, no longer returns a signup.
- [ ] Check that no messages are left unsent.
- [ ] Tell existing volunteers that the Load button is gone and how to request their link.
- [ ] After a few weeks of DMARC reports showing real mail passing, decide whether to tighten `p=none`.

### Rollout

- Migrations add the link version and verification time to signups, the Reply-To address to events, and the outbox tables, then give the outbox a channel.
- Existing signups get a link through a link request.

### Testing approach

Only the production stack should be able to email real people. Everywhere else, the integration points are replaced as follows.

#### Integration points

| Integration point | Local development | Automated tests | Deployed test stack |
|---|---|---|---|
| Sending through SES | Files in `instance/outbox/` | In-memory capture, or a stubbed SES client | Real SES, restricted recipients |
| Web invoking the mailer | Not used | Fake Lambda client | Real |
| Mailer claiming and reporting | Not used | Fake Lambda client calling the mail queue handler | Real |
| Mailer schedule | Not used | The test calls the handler | Real |
| Bounces and complaints | Not simulated | Stubbed SES errors | SES mailbox simulator |

#### Delivery methods

The claim, send and report loop is one piece of code with a replaceable delivery method:

| `MAIL_TRANSPORT` | Behavior |
|---|---|
| `file` (default) | Writes each message as an `.eml` file, so its link can be opened |
| `capture` | Keeps messages in memory for a test to read |
| `ses` | Sends through SES. Set only by [template.yaml](../template.yaml). |

These are the email channel's transports. Each [channel](#other-delivery-channels) would have its own, chosen by its own setting, and `capture` keeps messages of every channel, each with its channel, for a test to read.

Outside Lambda, with `file` or `capture`, the API runs the loop itself after committing, so local development and most tests need neither AWS nor a second process.

Two rules keep mail from leaving, or being lost, by accident:

- **The default can't send.** Real sending needs `ses`, set explicitly.
- **In Lambda, nothing is delivered by default.** The API only queues, whatever `MAIL_TRANSPORT` says. A mailer without `ses` fails without claiming anything, so messages wait in the outbox.

#### Automated tests

These extend the layout in [conftest.py](../tests/conftest.py), and none of them reaches AWS.

| Tests | What is replaced | What they cover |
|---|---|---|
| `unit/` | Nothing | Tokens, and message rendering |
| `api/` | Delivery is `capture` | Volunteer flows, which actions send mail, sender headers, outbox states, rate limits |
| `api/`, mailer | A botocore `Stubber` in place of SES | The exact SES request, errors, throttling, retries. A stubbed request that doesn't match SES's API fails. |
| `web/` | `fake_api`, and a fake Lambda client | The mailer trigger, including that a failed trigger doesn't fail the signup |
| `integration/` | The Lambda client, as in [test_lambda_transport.py](../tests/integration/test_lambda_transport.py) | The deployed path: signup, trigger, claim, send, report |
| `browser/` | Delivery is `capture` | Sign up, keep editing, clear the form, then open the emailed link and change the signup |
| `postgres/` | Delivery is `capture` | The migration, and concurrent claims |

- Add the new mail settings to the variables [conftest.py](../tests/conftest.py) clears, so a developer's shell can't turn on real sending.
- Add `boto3` to `requirements-dev.txt` for the stubs. Lambda provides it when deployed.
- Test addresses use `example.com`.
- Claim lapses are tested by passing in the time, not by waiting.

#### Deployed test stack

Mocks can't show that IAM permissions, the Lambda invocations, the VPC boundary, DNS records and real mail clients work. A second stack covers those, checked by hand before a release that changes mail.

- **Recipients are restricted.** The mailer's IAM policy limits who it may send to, using SES's recipient condition key, to our test addresses and the mailbox simulator. The app checks the same list, so a refused message is recorded clearly.
- **As a further safeguard,** the stack can go in a region where the account is still in the SES sandbox, which sends only to verified addresses. It needs its own verified identity and DKIM records.
- **Simulator addresses** (`success@`, `bounce@`, `complaint@` and `suppressionlist@simulator.amazonses.com`) exercise outcomes without affecting our sending reputation.
- **Real mail:** send to Gmail and Outlook test mailboxes. Check that the link survives, the message passes DKIM and DMARC, and a reply reaches the group.
- **Data:** never a copy of production data.

It adds the cost of a second database, so delete it when not in use.

#### Later phases

Calendar invites use the same delivery methods, with tests reading the attached `.ics`. Incoming responses can be tested by handing saved sample messages from several mail clients to the receiving function.

A Discord channel would be tested the same way: a fake transport in the tests, and a stubbed HTTP client for the request itself, including a rate-limit reply. The deployed test stack would use a private test server. Nothing reaches a real Discord server from a test.

### Tests

- Each volunteer flow, and identical link request responses whether or not a signup exists.
- Saving, by link or session token, sends no mail.
- Tokens: altered, expired session, and used on another event.
- The by-email endpoints are gone.
- The page transitions above, in `browser/`, including expiry, a link put in an open tab, and a failed load.
- In Lambda, the API never delivers, and a mailer without `ses` claims nothing.
- Verification: set by a link and not by a session token, `updated_on` unchanged, and existing signups marked by the migration.
- The "Email verified" provider, and the `timestamp` kind on the manage page: display, both comparisons with unverified signups, and ordering.
- Reply-To: the event's address, the default when unset, invalid input, who may set it, and its absence from the public form data.
- Rate limits.
- Outbox: retries, lapsed claims and the attempt limit.
- Simultaneous new signups for one address.

### Decided for v1

- **What the email says:** the event's name and the link, telling the volunteer to follow it to review their signup status for times and details. Listing times would need a time zone for each event, and calendar invites will remove that need.
- **No email for later edits.** Only a new signup and a link request send mail.
- **Email only, with room for channels.** The outbox gets a channel and nothing else changes for it. No Discord code, settings, secrets or tests are built. See [Other delivery channels](#other-delivery-channels).
- **[Overwrites from two signup tabs](#overwrites-from-two-signup-tabs) stays deferred.** Links don't fix it, and opening the emailed link while the signup page is still open makes two tabs.

### Alternatives considered

| Option | Why not |
|---|---|
| Gmail API or Workspace SMTP | A stored Google credential or password, and neither can send as users on other domains |
| Own mail server | Port 25 approval, IP reputation and upkeep |
| VPC endpoint or NAT gateway, so the API sends | A monthly charge |
| Random token stored as a hash | The existing link couldn't be emailed again |
| Require verification before signup | An extra step before a volunteer can sign up. [Soft verification](#soft-verification) is the middle ground. |

## Later email features

Recorded 2026-12-21. Not designed or scheduled.

- **More email configuration.** v1 has a Reply-To per event. Later: the From name and address per event, and settings for organizations. The closest setting wins: event, then organization, then the default, `volunteers@silas.nyc`. Other channels' settings, such as a Discord webhook, follow the same rule.
- **Templated email from the manage page.** Replace the email list form at the bottom of the page with a templated email form, using the existing filters to build the recipient list.
- **Removing unverified signups.** Organization admins pick from the event's unverified signups, including those with no window chosen, which the manage page doesn't list.
- **Volunteers deleting a signup.** Withdraw and delete the whole signup from the link. Privacy laws in some places may require a way to have personal data deleted. It must cancel the signup's mail that is still due, and scrub the address from its [outbox rows](#sending), which are otherwise kept.
- **Sending for a signed-in user.** Mail about an event can take replies at an admin's own address, often on another domain. From stays on our domain and their address goes in Reply-To. It must be verified, and they must belong to the event's organization.
- **Link revocation.** An admin cuts off a volunteer's link and a new one is issued.
- **Admin email:** password recovery and credential management.
- **Kinds and templates for mail.** v1 sends one message, so outbox rows have no kind. When a second one exists (admin recovery, calendar invites, templated mail from the manage page), add a lookup table of kinds: a foreign key keeps the data clean without a migration for every new value, as an enum would. A kind is separate from the [channel](#other-delivery-channels): what a message is, and where it goes. The renderer is chosen by both. Whether a kind points to a template or campaign table depends on those designs.
- **Privacy takedown requests, from volunteers and admins.** Admin users can be subject to them as much as volunteers, and the email work adds fields that hold people's details. Whatever implements these requests has to scrub them, not just unlink them:
  - the outbox's `recipient`, which holds a Discord user ID on that channel, and `from_name`, `from_address` and `reply_to`, which will name an admin once admin email or sending for a signed-in user exists, and which stay after the signup is deleted;
  - an attempt's `detail`, which can quote an address back from SES;
  - an event's `reply_to`, when it's a person's address;
  - admins' own email addresses, once they have any.

  v1 doesn't handle any of this, but doesn't make it harder: none of those columns is a key or unique.
- **Senders and Reply-To as people, not addresses.** v1 has one configured From address and a plain address typed into each event's Reply-To. Revisit that: let an event or organization point at user records, especially admins as senders and reply-tos, so a setting names the person who gets the mail, not an address. The address can then change, and be verified, in one place, and a privacy request has one record to act on. It goes with the two items above on sending for a signed-in user and more email configuration, and it needs admins to have email addresses, which they don't today. A queued message would still keep the From and Reply-To it was created with.
- **Purging sent mail records.** v1 keeps every outbox row. Revisit for long-term performance and cost, and for privacy regulations, as the rows hold volunteers' addresses.
- **Calendar invites** and updates, and volunteers' responses. Discord's scheduled events are [another route to the same thing](#other-delivery-channels).
- **Discord**, in the three shapes under [Other delivery channels](#other-delivery-channels).

## Current-state design document

Recorded 2026-12-21. Deferred until later.

A master design document describing how the application works now. This file records changes and decisions, and [implementation/](implementation/) how features get built, so neither gives one description of the whole.

## Monitoring

Recorded 2026-12-21. A separate initiative, not part of email v1. Not designed or scheduled.

**Today:** nothing tells anyone when something goes wrong. Email v1 won't either: if mail stops going out, it shows only in the logs, the outbox, or a volunteer's complaint.

## Volunteer authentication

**Today:** a volunteer is identified only by the email in the URL. Anyone who knows it can read or replace that volunteer's signup through `get_offer` and `save_offer` in [api/routes.py](../api/routes.py). The signup page's review step before overwriting an existing signup guards against accidents and is not access control.

**Why it waited:** proper email and calendar event support in effect changes the authentication model completely, so work on the current one would have been wasted.

**Design:** [Emailed signup links](#emailed-signup-links).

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

## Archive

Completed one-time procedures.

### Deploying the admin command split (2026-12-21)

Completed 2026-12-21, moving the existing stack to the [admin command split](#admin-commands-reachable-from-the-web-function). Kept for reference; a new stack doesn't need these. The same release applied the migrations for `app_user.token_version` and [enrichment row order](#enrichment-row-order).

- [x] Build and deploy as in [Updating](../README.md#updating), but **don't run its `migrate` command yet.** No parameters change.
- [x] Note the `AdminFunctionName` output. It replaces `ApiFunctionName`, so change any saved command or script that uses the old name.
- [x] **Before running `migrate`,** send `migrate` and `create-user` to the **API** function, as a compromised web function could. Each result should show `FunctionError`, and `out.json` should say `unsupported event`. If either succeeds, stop: the split isn't in effect.

  ```powershell
  $api = aws cloudformation describe-stack-resource --stack-name <StackName> --logical-resource-id ApiFunction --query StackResourceDetail.PhysicalResourceId --output text
  '{"command": "migrate"}' | Set-Content -Encoding ascii migrate.json
  aws lambda invoke --function-name $api --cli-binary-format raw-in-base64-out --payload file://migrate.json out.json; type out.json
  '{"command": "create-user", "name": "split-check", "password": "not-a-real-account-1234"}' | Set-Content -Encoding ascii check.json
  aws lambda invoke --function-name $api --cli-binary-format raw-in-base64-out --payload file://check.json out.json; type out.json; del check.json
  ```

- [x] Check that the web function has no permission to invoke the admin function. Its role can't be borrowed to try it, so ask AWS's policy simulator. The first result should be `implicitDeny`, and the second, which shows the check itself works, `allowed`:

  ```powershell
  $role = aws cloudformation describe-stack-resource --stack-name <StackName> --logical-resource-id WebFunctionRole --query StackResourceDetail.PhysicalResourceId --output text
  $roleArn = aws iam get-role --role-name $role --query Role.Arn --output text
  foreach ($name in "<AdminFunctionName>", $api) {
      $arn = aws lambda get-function-configuration --function-name $name --query FunctionArn --output text
      aws iam simulate-principal-policy --policy-source-arn $roleArn --action-names lambda:InvokeFunction --resource-arns $arn --query "EvaluationResults[0].EvalDecision" --output text
  }
  ```

- [x] Run `migrate` on the **admin** function. It's safe if there is nothing to apply.
- [x] Sign in to the site and open an admin page, to check that the web function can still invoke the API.
- [x] Check the user list for accounts or superusers you don't recognize, since the old setup would have let a compromised web function create them.

`bootstrap-db` and `create-user` don't need to be run again: the database role and users are kept.
