# 07. Event Reply-To

[Plan](README.md) · Design: [Event Reply-To](../../planning.md#event-reply-to)

**Goal:** an organization admin sets the event's Reply-To on the configure page.

## Changes

- [event_config.py](../../../api/event_config.py): include it in `GET .../config`, with the default in use, and add an endpoint to set or clear it. No endpoint updates an event today, so this is new.
- Accept one plain address only: no display name, list or line breaks.
- [web/admin.py](../../../web/admin.py) and [admin_configure.html](../../../web/templates/admin_configure.html): a form like the other configure actions, showing the address in use.
- `Event.to_dict()` feeds the public volunteer form, so don't add the field there.

## Tests

- Set, clear, invalid input, and who may set it.
- It's absent from the public form data.
- A new message uses it; an already queued one keeps its old value.
