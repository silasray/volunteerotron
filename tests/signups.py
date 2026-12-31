"""The one place tests save and read a volunteer's signup, when that's only setup or a check.

Tests of the signup endpoints themselves call them directly. Everything else
goes through these two functions, so a change to how signups are saved or
loaded is a change here.

Both return the response untouched; the caller asserts on it. With the default,
`client` is the API test client (paths include /api). With web=True it's the
web app's test client, and the request goes through the web relay.
"""

EVENT = "acme/spring-fair"


def save_signup(client, email, body=None, *, event=EVENT, web=False):
    """Save (create or replace) the signup for email. body is sent as given."""
    body = body or {}
    if web:
        return client.put(f"/{event}/volunteer/offer", json={"email": email, **body})
    return client.put(f"/api/{event}/offers/{email}", json=body)


def read_signup(client, email, *, event=EVENT, web=False):
    """Load the signup for email."""
    if web:
        return client.get(f"/{event}/volunteer/offer", query_string={"email": email})
    return client.get(f"/api/{event}/offers/{email}")
