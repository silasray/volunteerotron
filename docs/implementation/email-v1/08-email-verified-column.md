# 08. Email verified column

[Plan](README.md) · Design: [Soft verification](../../planning.md#soft-verification)

**Goal:** the manage page shows, filters and sorts by verification time.

## Changes

- [enrichment_providers.py](../../../api/enrichment_providers.py): add the `timestamp` kind, and a provider for "Email verified" on every event.
- [admin_manage.js](../../../web/static/admin_manage.js):
  - a `timestamp` kind that reformats values in the browser's zone ("–" when unverified);
  - its filter: "On or after" or "Before" plus a date, where unverified counts as earlier than every date. A filter is one control today, so the saved filter state changes shape;
  - sorting verified rows to the top or bottom.
- [admin_manage.html](../../../web/templates/admin_manage.html): reword the Sort panel's empty message.

This chunk can be tested before anything sets the time in real use, by setting it in test data.

## Tests

- The provider's values, ISO 8601 or null.
- In `browser/`: display, both comparisons including unverified signups, ordering, and the view surviving a reload.
