"""The schema for emailed signup links: a signup's verification time and link
version, an event's Reply-To, and the outbox with a row per attempt to send.
Also the migration that adds them. Nothing here is used by a request yet."""
import logging
import uuid
from datetime import datetime, timezone

import pytest
from flask_migrate import downgrade, stamp, upgrade
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.models import (
    Event,
    OutboxAttempt,
    OutboxDisposition,
    OutboxMessage,
    VolunteerOffer,
    db,
)

from .conftest import at

BEFORE_EMAIL = "e7c4a9d1b052"  # the migration before the one that adds all this


@pytest.fixture
def offer(db_ctx, event):
    """A signup whose created_on and updated_on are well in the past, so a write
    that moved updated_on would show."""
    offer = VolunteerOffer(event=event, email="vol@example.com", name="Vol",
                           created_on=at(1), updated_on=at(1))
    db_ctx.add(offer)
    db_ctx.commit()
    return offer


def stored(db_ctx, offer):
    db_ctx.expire_all()
    return db_ctx.get(VolunteerOffer, offer.id)


def message(offer=None, **kwargs):
    return OutboxMessage(recipient="vol@example.com", from_address="volunteers@silas.nyc",
                         volunteer_offer_id=offer.id if offer else None, **kwargs)


# ---------------------------------------------------------------- defaults


def test_new_signups_and_events_start_unverified_at_link_version_zero(db_ctx, offer, event):
    fresh = stored(db_ctx, offer)
    assert (fresh.verified_on, fresh.link_version) == (None, 0)
    assert db_ctx.get(Event, event.id).reply_to is None


# ---------------------------------------------------------------- marking a signup verified


def test_marking_verified_leaves_updated_on_alone(db_ctx, offer):
    assert offer.mark_verified(now=at(9)) is True
    db_ctx.commit()
    fresh = stored(db_ctx, offer)
    assert fresh.verified_on == at(9)
    assert (fresh.created_on, fresh.updated_on) == (at(1), at(1))


def test_marking_again_keeps_the_first_time(db_ctx, offer):
    assert offer.mark_verified(now=at(9)) is True
    assert offer.mark_verified(now=at(10)) is False
    db_ctx.commit()
    assert stored(db_ctx, offer).verified_on == at(9)


def test_marking_defaults_to_now(db_ctx, offer):
    before = datetime.now(timezone.utc)
    offer.mark_verified()
    db_ctx.commit()
    assert stored(db_ctx, offer).verified_on >= before


def test_a_stale_copy_that_marks_second_is_not_first(db_ctx, offer):
    # Two requests at once: this copy was read while the signup was unverified,
    # and the other got there before its UPDATE.
    with Session(db.engine) as other:
        theirs = other.get(VolunteerOffer, offer.id)
        assert theirs.mark_verified(now=at(9)) is True
        other.commit()
    assert offer.verified_on is None  # as read before
    assert offer.mark_verified(now=at(10)) is False
    assert offer.verified_on == at(9)  # and now shows the stored time


def test_the_first_mark_is_logged_quietly_without_the_address(db_ctx, offer, caplog):
    with caplog.at_level(logging.DEBUG, logger="api.models"):
        offer.mark_verified(now=at(9))
    assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
        (logging.INFO, f"signup {offer.id} verified")]
    assert offer.email not in caplog.text


def test_a_repeat_mark_is_logged_as_a_warning_with_the_first_time(db_ctx, offer, caplog):
    offer.mark_verified(now=at(9))
    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="api.models"):
        assert offer.mark_verified(now=at(10)) is False
    [record] = caplog.records
    assert record.levelno == logging.WARNING
    assert str(offer.id) in record.getMessage() and at(9).isoformat() in record.getMessage()
    assert offer.email not in caplog.text


def test_editing_the_signup_still_moves_updated_on(db_ctx, offer):
    offer.mark_verified(now=at(9))
    offer.name = "Renamed"
    db_ctx.commit()
    assert stored(db_ctx, offer).updated_on > at(1)


# ---------------------------------------------------------------- the outbox


def test_a_message_and_its_attempts_round_trip(db_ctx, offer):
    msg = message(offer, from_name="Spring Fair", reply_to="crew@example.com", next_attempt_on=at(2))
    msg.attempts.append(OutboxAttempt(attempted_on=at(2)))
    msg.attempts.append(OutboxAttempt(attempted_on=at(3), reported_on=at(3),
                                      disposition=OutboxDisposition.SENT, detail="0100-abc"))
    db_ctx.add(msg)
    db_ctx.commit()
    db_ctx.expire_all()
    fresh = db_ctx.scalar(select(OutboxMessage))
    assert fresh.created_on is not None and fresh.volunteer_offer_id == offer.id
    assert [(a.disposition, a.detail) for a in fresh.attempts] == [
        (None, None), (OutboxDisposition.SENT, "0100-abc")]


def test_dispositions_are_their_stored_strings():
    assert OutboxDisposition.SENT == "sent"
    assert f"{OutboxDisposition.REFUSED}" == "refused"
    assert [d.value for d in OutboxDisposition] == ["sent", "failed", "refused", "cancelled"]


@pytest.mark.parametrize("disposition", list(OutboxDisposition))
def test_every_disposition_is_accepted_and_reads_back_as_its_string(db_ctx, offer, disposition):
    msg = message(offer)
    msg.attempts.append(OutboxAttempt(reported_on=at(2), disposition=disposition))
    db_ctx.add(msg)
    db_ctx.commit()
    db_ctx.expire_all()
    assert db_ctx.scalar(select(OutboxAttempt.disposition)) == disposition.value


@pytest.mark.parametrize("fields", [
    {"reported_on": at(2), "disposition": "delivered"},  # not one of the dispositions
    {"reported_on": at(2)},                              # a report that says nothing
    {"disposition": OutboxDisposition.SENT},             # an outcome with no report time
], ids=["unknown disposition", "time but no outcome", "outcome but no time"])
def test_an_attempt_reports_an_outcome_or_nothing(db_ctx, offer, fields):
    msg = message(offer)
    msg.attempts.append(OutboxAttempt(**fields))
    db_ctx.add(msg)
    with pytest.raises(IntegrityError, match="(?i)check|ck_outbox_attempt"):
        db_ctx.commit()


def test_a_message_must_refer_to_a_real_signup(db_ctx):
    db_ctx.add(OutboxMessage(recipient="x@example.com", from_address="volunteers@silas.nyc",
                             volunteer_offer_id=uuid.uuid4(), next_attempt_on=at(2)))
    with pytest.raises(IntegrityError, match="(?i)foreign key"):
        db_ctx.commit()


def test_a_message_without_a_signup_can_never_be_due(db_ctx):
    db_ctx.add(message(next_attempt_on=at(2)))
    with pytest.raises(IntegrityError, match="(?i)check|ck_outbox_message"):
        db_ctx.commit()


def test_a_finished_message_keeps_its_record_when_its_signup_goes(db_ctx, offer):
    msg = message(offer, next_attempt_on=None)
    msg.attempts.append(OutboxAttempt(reported_on=at(2), disposition=OutboxDisposition.SENT))
    db_ctx.add(msg)
    db_ctx.commit()

    db_ctx.delete(offer)
    db_ctx.commit()

    db_ctx.expire_all()
    kept = db_ctx.scalar(select(OutboxMessage))
    assert kept.volunteer_offer_id is None
    assert [a.disposition for a in kept.attempts] == [OutboxDisposition.SENT]


def test_a_signup_with_mail_still_due_cannot_be_deleted(db_ctx, offer):
    # The signup would be gone while the message is still due, which the
    # database refuses. Whatever deletes signups cancels their mail first.
    db_ctx.add(message(offer, next_attempt_on=at(2)))
    db_ctx.commit()
    db_ctx.delete(offer)
    with pytest.raises(IntegrityError):
        db_ctx.commit()
    db_ctx.rollback()

    msg = db_ctx.scalar(select(OutboxMessage))
    msg.next_attempt_on = None
    msg.attempts.append(OutboxAttempt(reported_on=at(3), disposition=OutboxDisposition.CANCELLED,
                                      detail="signup deleted"))
    db_ctx.commit()
    db_ctx.delete(db_ctx.get(VolunteerOffer, offer.id))
    db_ctx.commit()


def test_attempts_cannot_outlive_their_message(db_ctx, offer):
    msg = message(offer)
    msg.attempts.append(OutboxAttempt())
    db_ctx.add(msg)
    db_ctx.commit()
    db_ctx.delete(msg)
    with pytest.raises(IntegrityError):
        db_ctx.commit()


# ---------------------------------------------------------------- the migration


def migrate_again(api_app, db_ctx):
    """Back to before this migration, then forward, keeping the data."""
    db_ctx.close()  # no open transaction while the schema changes
    with api_app.app_context():
        stamp(revision="head")  # create_all, used on SQLite, records no revision
        db.session.remove()
        downgrade(revision=BEFORE_EMAIL)
        upgrade()


def test_existing_signups_come_out_verified_and_otherwise_unchanged(api_app, db_ctx, event, offer):
    other = VolunteerOffer(event=event, email="second@example.com", name="Second",
                           created_on=at(2), updated_on=at(3))
    db_ctx.add(other)
    db_ctx.commit()
    started = datetime.now(timezone.utc)

    migrate_again(api_app, db_ctx)

    db_ctx.expire_all()
    first, second = (db_ctx.get(VolunteerOffer, o.id) for o in (offer, other))
    assert first.verified_on >= started and second.verified_on >= started
    assert first.verified_on == second.verified_on  # one time for all of them
    assert (first.created_on, first.updated_on) == (at(1), at(1))
    assert (second.created_on, second.updated_on) == (at(2), at(3))
    assert (first.link_version, second.link_version) == (0, 0)
    assert db_ctx.get(Event, event.id).reply_to is None


def test_the_outbox_tables_are_empty_and_usable_after_migrating(api_app, db_ctx, offer):
    migrate_again(api_app, db_ctx)
    assert db_ctx.scalar(text("SELECT count(*) FROM outbox_message")) == 0
    db_ctx.add(message(db_ctx.get(VolunteerOffer, offer.id)))
    db_ctx.commit()
