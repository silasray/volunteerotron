"""The one place tests save and read a volunteer's signup, when that's only setup or a check.

Tests of the signup endpoints themselves call them directly. Everything else
goes through these two functions, so a change to how signups are saved or
loaded is a change here.

Both return the response, so a test can go on to check its body. `expect` is
required, so every call says what status it should get: a status code, a
collection of them, or None to leave the check to the caller. With the
default client, `client` is the API test client (paths include /api). With
web=True it's the web app's test client, and the request goes through the
web relay.
"""

EVENT = "acme/spring-fair"


def _ids(objects):
    """Ids as strings, from model objects or ids."""
    return [str(getattr(o, "id", o)) for o in objects]


def _check(resp, expect):
    if expect is None:
        return
    codes = (expect,) if isinstance(expect, int) else tuple(expect)
    assert resp.status_code in codes, (
        f"expected {' or '.join(map(str, codes))}, got {resp.status_code}: {resp.get_data(as_text=True)}")


def save_signup(client, email, body=None, *, expect, name=None, windows=None, options=None,
                event=EVENT, web=False):
    """Save (create or replace) the signup for email.

    body is sent as given. name, windows and options (model objects or ids) are
    added to it, and left out of the request when None. An empty list is sent.
    """
    body = dict(body or {})
    if name is not None:
        body["name"] = name
    if windows is not None:
        body["window_ids"] = _ids(windows)
    if options is not None:
        body["enrichment_ids"] = _ids(options)
    if web:
        resp = client.put(f"/{event}/volunteer/offer", json={"email": email, **body})
    else:
        resp = client.put(f"/api/{event}/offers/{email}", json=body)
    _check(resp, expect)
    return resp


def read_signup(client, email, *, expect, event=EVENT, web=False):
    """Load the signup for email."""
    if web:
        resp = client.get(f"/{event}/volunteer/offer", query_string={"email": email})
    else:
        resp = client.get(f"/api/{event}/offers/{email}")
    _check(resp, expect)
    return resp
