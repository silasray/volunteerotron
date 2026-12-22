# 01. Shared signup helper for tests

[Plan](README.md) · Design: [API](../../planning.md#api)

**Goal:** tests create and read signups through one helper, so that removing the by-email endpoints in [06](06-volunteer-page.md) changes one place instead of about 20 files. No application code changes.

## Changes

- Add a helper, in or beside [world.py](../../../tests/world.py), that saves a signup for an address and one that reads it back.
- Use it wherever a test calls `.../offers/<email>` or `.../volunteer/offer` only to set up or check data. This includes tests under `api/`, `browser/`, `integration/` and `postgres/`.
- Leave tests of the endpoints themselves alone, such as [test_volunteer_offers.py](../../../tests/api/test_volunteer_offers.py) and [test_volunteer_relay.py](../../../tests/web/test_volunteer_relay.py). 05 and 06 rewrite them.

## Done when

- The suite passes with the same number of tests as before.
- A search for `offers/` under `tests/` finds only the helper and the endpoint tests.
