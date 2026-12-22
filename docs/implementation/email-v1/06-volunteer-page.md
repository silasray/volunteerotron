# 06. Volunteer page and removal of the by-email endpoints

[Plan](README.md) · Design: [Page states and transitions](../../planning.md#page-states-and-transitions), [Editing after signup](../../planning.md#editing-after-signup)

**Goal:** the page uses links, and nothing reads or writes a signup by email address.

## Changes

- [volunteer.js](../../../web/static/volunteer.js): the six states and their transitions. Remove Load, `lookUp` and `mergeForReview`. Keep the unsaved-change marking and filters.
- [volunteer.html](../../../web/templates/volunteer.html): remove the Load button; add "Email me my link", **Clear form** and the note by the email field.
- Handle `hashchange`, not only page load.
- Lock the email field in Session, Expired and Linked. `whileLocked` re-enables every control it disabled, so the two locks mustn't undo each other.
- Remove `GET` and `PUT .../offers/<email>` and the two web relays, and the tests of them. Point [01](01-test-signup-helper.md)'s helper at the new endpoints.

## Tests

In `browser/`: each row of the transitions table that can be driven, including expiry, a link put into an open tab and a failed load. Test that the old endpoints are gone.

## Done when

You can sign up locally, keep editing, clear the form, open the link from the `.eml` file in `instance/outbox/`, and change the signup.

**After this chunk, don't deploy until [12](12-test-stack-and-release.md).**
