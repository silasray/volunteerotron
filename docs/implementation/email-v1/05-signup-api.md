# 05. Signup API and web relays

[Plan](README.md) · Design: [API](../../planning.md#api), [Volunteer flows](../../planning.md#volunteer-flows)

**Goal:** the new endpoints, beside the old ones, so the current page keeps working.

## Changes

In [routes.py](../../../api/routes.py):

| Endpoint | Behavior |
|---|---|
| `POST .../offers` | Create a signup, queue its link, return it with a session token. 409 if the address is already signed up, saving and sending nothing. |
| `GET .../offer` | Read the signup the token names. A link token marks it verified. |
| `PUT .../offer` | Save it. The address can't change. Sends nothing. |
| `POST .../link-requests` | Queue the link if the signup exists. The same answer either way. |

- Move the selection checks and saving out of `save_offer`, so old and new endpoints share them.
- Outside Lambda, run the delivery loop after committing.
- [Rate limit](../../planning.md#rate-limits) both `POST`s with the existing limiter, each limit shared between them. Make the values settings, like the login limits, and add them to `_APP_ENV`.
- Logs never include tokens or links.

In the web tier: relay the three signup endpoints in [web/routes.py](../../../web/routes.py). [api_client.call](../../../web/api_client.py) needs a way to pass the token header.

## Watch for

**Simultaneous new signups for one address must give 409, not 500.** Today `save_offer` reads `offer.offer_enrichments` before committing, which flushes the insert outside the `try` around `commit()`. This is the cause described in [Concurrent signup saves](../../planning.md#concurrent-signup-saves). Fixing it in the shared code should fix that item too; if so, update its status and remove the expected-failure marker.

## Tests

- Each volunteer flow, and which actions queue mail.
- Link request responses are identical with and without a signup.
- Verification: set by a link token, not by a session token, `updated_on` unchanged.
- Bad, expired and wrong-event tokens.
- Rate limits: the two `POST`s share a count, one event's doesn't affect another's, the site-wide limit spans events, and saving is never limited.
- `web/` relays with `fake_api`; `postgres/` simultaneous signups.
