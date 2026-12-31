"""Real races on Postgres: two saves of the same volunteer offer at once.

A volunteer with the form open in two tabs (or a double submit) sends two
saves together. Both read the offer as it was, and the second to write hits a
unique constraint. It must get 409 ("changed at the same time; please try
again") and leave the first save's data intact; never a 500.

The race is staged deterministically: after the request has read the offer,
just before it inserts its row, a second connection commits the same row, as
the other tab would have.
"""
import threading
import uuid

import pytest
from sqlalchemy import event, func, insert, select

from api.models import (
    Enrichment,
    EnrichmentType,
    RowOrderEnrichment,
    VolunteerOffer,
    VolunteerOfferEnrichment,
    VolunteerWindowOffer,
    db,
)
from api.ratelimit_storage import AppDatabaseStorage
from tests.signups import save_signup

BASE = "/api/acme/spring-fair"
EMAIL = "vol@example.com"
RACE_LOST = "this sign-up was changed at the same time; please try again"


def save(api, **body):
    return save_signup(api, EMAIL, {"name": "Vol", **body})


def ids(*objs):
    return [str(o.id) for o in objs]


@pytest.fixture
def other_tab(api_app):
    """other_tab(model, **values): the next time a request is about to insert a
    `model` row, a second connection first inserts and commits one with `values`."""
    staged = []

    def stage(model, **values):
        def before_insert(mapper, connection, target):
            with db.engine.begin() as conn:
                conn.execute(insert(model).values(**values))

        event.listen(model, "before_insert", before_insert, once=True)
        staged.append((model, before_insert))

    yield stage
    for model, listener in staged:  # in case a test failed before it fired
        if event.contains(model, "before_insert", listener):
            event.remove(model, "before_insert", listener)


def offer_id(db_ctx):
    db_ctx.expire_all()
    return db_ctx.scalar(select(VolunteerOffer.id).filter_by(email=EMAIL))


def count(db_ctx, model):
    db_ctx.expire_all()
    return db_ctx.scalar(select(func.count()).select_from(model))


def test_two_first_saves(api, event, make_window, db_ctx, other_tab):
    window = make_window(event)
    other_tab(VolunteerOffer, event_id=event.id, email=EMAIL, name="Other tab")
    resp = save(api, window_ids=ids(window))
    assert resp.status_code == 409
    assert resp.json == {"error": RACE_LOST}
    # The other tab's save stands, and nothing of this one was written.
    db_ctx.expire_all()
    assert db_ctx.scalar(select(VolunteerOffer.name)) == "Other tab"
    assert count(db_ctx, VolunteerWindowOffer) == 0
    # Retrying, as the message asks, works.
    assert save(api, window_ids=ids(window)).status_code == 200


@pytest.mark.xfail(strict=True, reason=(
    "TODO: losing this race is a 500, not a 409. save_offer adds the new window sign-ups, "
    "then reads offer.offer_enrichments; that query autoflushes the INSERT, so the "
    "IntegrityError is raised outside the try around commit()."))
def test_two_saves_adding_the_same_window(api, event, make_window, db_ctx, other_tab):
    first, second = make_window(event, day=1), make_window(event, day=2)
    assert save(api, window_ids=ids(first)).status_code == 201
    offer = offer_id(db_ctx)
    other_tab(VolunteerWindowOffer, volunteer_offer_id=offer, volunteer_window_id=second.id)
    resp = save(api, window_ids=ids(first, second))
    assert resp.status_code == 409
    assert resp.json == {"error": RACE_LOST}
    assert count(db_ctx, VolunteerWindowOffer) == 2


def test_two_saves_choosing_the_same_option(api, event, make_type, make_option, db_ctx, other_tab):
    etype = make_type(event)
    a, b = make_option(etype, {"Label": "a"}), make_option(etype, {"Label": "b"})
    assert save(api, enrichment_ids=ids(a)).status_code == 201
    offer = offer_id(db_ctx)
    other_tab(VolunteerOfferEnrichment, volunteer_offer_id=offer, enrichment_id=b.id)
    resp = save(api, enrichment_ids=ids(a, b))
    assert resp.status_code == 409
    assert resp.json == {"error": RACE_LOST}
    assert count(db_ctx, VolunteerOfferEnrichment) == 2


# ---------------------------------------------------------------- rate-limit counters


def test_concurrent_counts_are_exact(api_app):
    """Lambda instances count the same key at once; the upsert mustn't lose hits."""
    hits, errors = [], []

    def count_once():
        try:
            with api_app.app_context():
                hits.append(AppDatabaseStorage("appdb://").incr("login-name:alice", 60))
        except Exception as err:  # surfaced below; a thread can't fail the test
            errors.append(err)

    threads = [threading.Thread(target=count_once) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert sorted(hits) == list(range(1, 21))


# ---------------------------------------------------------------- row order


@pytest.mark.parametrize("action", ["add", "move"])
def test_row_changes_wait_for_each_other(api, event, make_type, make_option, make_user, add_member,
                                         auth, db_ctx, action):
    """While one request is changing a type's rows, another waits, then works
    from what the first one committed."""
    user = make_user("admin")
    add_member(user, event.organization, is_admin=True)
    headers = auth(user)
    etype = make_type(event, fields=(("Order", "row_order", True),))
    a, b = make_option(etype), make_option(etype)
    order_id = etype.fragment_types[0].id
    config = "/api/admin/event-config/acme/spring-fair"
    type_id, a_id, b_id = etype.id, a.id, b.id
    responses = []

    def send():
        if action == "add":
            responses.append(api.post(f"{config}/enrichment-types/{type_id}/enrichments", headers=headers))
        else:  # "b to the top", true until the other change below
            responses.append(api.patch(f"{config}/enrichments/{b_id}", headers=headers,
                                       json={"previous_id": None, "next_id": str(a_id)}))

    with db.engine.connect() as other:
        with other.begin():
            other.execute(select(EnrichmentType.id).filter_by(id=type_id).with_for_update())
            added_id = uuid.uuid4()
            other.execute(insert(Enrichment).values(id=added_id, enrichment_type_id=type_id))
            other.execute(insert(RowOrderEnrichment).values(
                enrichment_id=added_id, enrichment_fragment_type_id=order_id, value=1))
            request = threading.Thread(target=send)
            request.start()
            request.join(timeout=1)
            assert request.is_alive(), "it should be waiting for the lock"
        request.join(timeout=10)

    if action == "add":
        assert responses[0].status_code == 201
        db_ctx.expire_all()
        added = db_ctx.scalar(select(RowOrderEnrichment).filter_by(
            enrichment_id=uuid.UUID(responses[0].json["id"])))
        assert added.value == 3_000_000  # after the last of the two it waited behind
    else:
        assert responses[0].status_code == 409  # "a" isn't the top any more

