import enum
import logging
import re
import uuid
from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event, select, update
from sqlalchemy.orm import Session, object_session, validates
from sqlalchemy.types import DateTime, TypeDecorator
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()
log = logging.getLogger(__name__)


class UTCDateTime(TypeDecorator):
    """Timezone-aware datetime, stored as UTC.

    SQLite discards tzinfo, so values are normalized to UTC on write and
    tagged as UTC on read. Naive datetimes are rejected.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime not allowed; attach a timezone")
        return value.astimezone(timezone.utc)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


def _utcnow():
    return datetime.now(timezone.utc)


def _same_as_created_on(context):
    return context.get_current_parameters()["created_on"]


class TimestampMixin:
    """created_on is set on insert; updated_on on insert and on every update of the row."""

    created_on = db.Column(UTCDateTime, nullable=False, default=_utcnow)
    updated_on = db.Column(
        UTCDateTime, nullable=False, default=_same_as_created_on, onupdate=_utcnow
    )

    def touch(self):
        """Mark the row updated when only related rows changed."""
        self.updated_on = _utcnow()

    def timestamps_dict(self):
        return {
            "created_on": self.created_on.isoformat(),
            "updated_on": self.updated_on.isoformat(),
        }


# Organization and event names appear verbatim in URLs (/<org>/<event>/...),
# so they're limited to characters that never need percent-encoding in a path
# segment: RFC 3986 "unreserved". Pretty names are free text.
URL_NAME_RE = re.compile(r"[A-Za-z0-9._~-]+")
URL_NAME_RULE = "letters, digits, '-', '_', '.' and '~' only (no spaces)"


def url_name_problem(name):
    """Why a name can't be used in URLs, or None if it's fine."""
    if not isinstance(name, str) or not URL_NAME_RE.fullmatch(name):
        return f"name may contain {URL_NAME_RULE}"
    if name in (".", ".."):
        # Browsers resolve these as path navigation.
        return "name can't be '.' or '..'"
    if len(name) > 255:
        return "name must be at most 255 characters"
    return None


def _validate_url_name(value):
    if problem := url_name_problem(value):
        raise ValueError(problem)
    return value


class Organization(db.Model):
    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    name = db.Column(db.String(255), unique=True, nullable=False)  # see url_name_problem
    pretty_name = db.Column(db.String(255), nullable=False)

    events = db.relationship("Event", back_populates="organization")
    memberships = db.relationship("UserOrganization", back_populates="organization")

    @validates("name")
    def _check_name(self, key, value):
        return _validate_url_name(value)

    def to_dict(self):
        return {"id": str(self.id), "name": self.name, "pretty_name": self.pretty_name}


class User(db.Model):
    # "user" is reserved in Postgres; avoid needing to quote it in raw SQL.
    __tablename__ = "app_user"

    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    name = db.Column(db.String(255), unique=True, nullable=False)
    # Holds a salted scrypt hash (~160 chars), never the plain password. Hashing
    # happens only here in the API; use set_password()/check_password().
    password = db.Column(db.String(255), nullable=False)
    is_superuser = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    # Written into each API token; a token is only accepted while it matches.
    # Logging out increments it, revoking every token issued before.
    token_version = db.Column(db.Integer, nullable=False, default=0, server_default="0")

    memberships = db.relationship("UserOrganization", back_populates="user")

    PASSWORD_HASH_METHOD = "scrypt"
    PASSWORD_MIN_LENGTH = 12
    # scrypt work grows with input size, so cap it to keep requests cheap.
    PASSWORD_MAX_LENGTH = 1024

    @classmethod
    def password_problem(cls, plain):
        """Why a new password is unacceptable, or None if it's fine.

        Applied wherever passwords are set (the API and the create-user command).
        Not stripped: spaces count.
        """
        if not isinstance(plain, str) or len(plain) < cls.PASSWORD_MIN_LENGTH:
            return f"password must be at least {cls.PASSWORD_MIN_LENGTH} characters"
        if len(plain) > cls.PASSWORD_MAX_LENGTH:
            return f"password must be at most {cls.PASSWORD_MAX_LENGTH} characters"
        return None

    @validates("password")
    def _require_hash(self, key, value):
        # Guard against a plain password being assigned directly.
        if not isinstance(value, str) or not value.startswith(self.PASSWORD_HASH_METHOD + ":"):
            raise ValueError("password must be set with set_password(), not assigned directly")
        return value

    def set_password(self, plain):
        self.password = generate_password_hash(plain, method=self.PASSWORD_HASH_METHOD)

    def check_password(self, plain):
        return check_password_hash(self.password, plain)

    def to_dict(self):
        # The password hash is deliberately left out.
        return {"id": str(self.id), "name": self.name, "is_superuser": self.is_superuser}


class UserOrganization(db.Model):
    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    user_id = db.Column(db.Uuid, db.ForeignKey("app_user.id"), nullable=False, index=True)
    organization_id = db.Column(
        db.Uuid, db.ForeignKey("organization.id"), nullable=False, index=True
    )
    is_admin = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())

    user = db.relationship("User", back_populates="memberships")
    organization = db.relationship("Organization", back_populates="memberships")

    __table_args__ = (
        db.UniqueConstraint("user_id", "organization_id", name="uq_user_organization_user_org"),
    )

    def to_dict(self):
        return {
            "id": str(self.id),
            "user_id": str(self.user_id),
            "organization_id": str(self.organization_id),
            "is_admin": self.is_admin,
        }


class Event(db.Model):
    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    name = db.Column(db.String(255), nullable=False)  # see url_name_problem
    pretty_name = db.Column(db.String(255), nullable=False)
    organization_id = db.Column(
        db.Uuid, db.ForeignKey("organization.id"), nullable=False, index=True
    )
    # Where volunteers' replies to the event's email go. None means the default
    # sender address. Not checked here; the configure page validates it.
    reply_to = db.Column(db.String(255), nullable=True)

    __table_args__ = (
        db.UniqueConstraint("organization_id", "name", name="uq_event_organization_name"),
    )

    organization = db.relationship("Organization", back_populates="events")
    windows = db.relationship("VolunteerWindow", back_populates="event")
    offers = db.relationship("VolunteerOffer", back_populates="event")
    enrichment_types = db.relationship("EnrichmentType", back_populates="event")

    @validates("name")
    def _check_name(self, key, value):
        return _validate_url_name(value)

    def to_dict(self):
        return {
            "id": str(self.id),
            "name": self.name,
            "pretty_name": self.pretty_name,
            "organization_id": str(self.organization_id),
        }


class VolunteerWindow(db.Model):
    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    event_id = db.Column(db.Uuid, db.ForeignKey("event.id"), nullable=False, index=True)
    start = db.Column(UTCDateTime, nullable=False)
    end = db.Column(UTCDateTime, nullable=False)

    event = db.relationship("Event", back_populates="windows")
    window_offers = db.relationship("VolunteerWindowOffer", back_populates="volunteer_window")

    __table_args__ = (
        db.CheckConstraint('start <= "end"', name="ck_volunteer_window_start_before_end"),
    )

    def to_dict(self):
        return {
            "id": str(self.id),
            "event_id": str(self.event_id),
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
        }


class VolunteerOffer(TimestampMixin, db.Model):
    # updated_on tracks changes to volunteer-provided data only. Admin actions on
    # an offer are recorded in their own table and must not touch() it.
    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    # email (with event) is the volunteer's identity. name is optional and not
    # unique; it only exists for friendlier messaging. Blank is stored as "".
    email = db.Column(db.String(255), nullable=False)
    name = db.Column(db.String(255), nullable=False, default="", server_default="")
    event_id = db.Column(db.Uuid, db.ForeignKey("event.id"), nullable=False, index=True)
    # Part of the signup's emailed link. Bumping it would end every link issued
    # for the signup; nothing does yet.
    link_version = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    # When the signup was first loaded with its emailed link, so the address
    # received it. None until then. Set only through mark_verified.
    verified_on = db.Column(UTCDateTime, nullable=True)

    event = db.relationship("Event", back_populates="offers")
    window_offers = db.relationship("VolunteerWindowOffer", back_populates="volunteer_offer")
    offer_enrichments = db.relationship(
        "VolunteerOfferEnrichment", back_populates="volunteer_offer"
    )

    __table_args__ = (
        db.UniqueConstraint("event_id", "email", name="uq_volunteer_offer_event_email"),
    )

    def mark_verified(self, now=None):
        """Record that the address received the emailed link. True if this call
        was the first to; a later call changes nothing, so the first time stays.

        One conditional UPDATE, so two requests at once can't both be first, and
        so updated_on, which tracks only what the volunteer provides, isn't
        moved by its onupdate. Runs in the caller's transaction.

        Both outcomes are logged, by signup id only. The first is at INFO, which
        a deployed function's default log level drops. A repeat is at WARNING:
        the volunteer may just have opened their link again, but a burst of them
        is what someone hammering a link would look like, so it must be visible.
        """
        session = object_session(self)
        result = session.execute(
            update(VolunteerOffer)
            .where(VolunteerOffer.id == self.id, VolunteerOffer.verified_on.is_(None))
            .values(verified_on=now or _utcnow(), updated_on=VolunteerOffer.updated_on)
            .execution_options(synchronize_session=False)
        )
        session.refresh(self, ["verified_on"])
        first = result.rowcount == 1
        if first:
            log.info("signup %s verified", self.id)
        else:
            log.warning("signup %s was already verified, first at %s", self.id,
                        self.verified_on.isoformat())
        return first

    def to_dict(self):
        return {
            "id": str(self.id),
            "email": self.email,
            "name": self.name,
            "event_id": str(self.event_id),
            **self.timestamps_dict(),
        }


class VolunteerWindowOffer(db.Model):
    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    volunteer_offer_id = db.Column(
        db.Uuid, db.ForeignKey("volunteer_offer.id"), nullable=False, index=True
    )
    volunteer_window_id = db.Column(
        db.Uuid, db.ForeignKey("volunteer_window.id"), nullable=False, index=True
    )
    # iCalendar UID (RFC 5545) for this offer's calendar event. Must stay
    # stable for the event's lifetime so updates/cancels match the original.
    uid = db.Column(
        db.String(255), unique=True, nullable=False, default=lambda: str(uuid.uuid4())
    )
    # iCalendar SEQUENCE: bump on every significant change to the event so
    # clients accept the update. Gaps are allowed; it only has to increase.
    sequence = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    # Unchecking a window cancels rather than deletes, so the UID survives for
    # an iCalendar CANCEL and is reused if the volunteer re-selects the window.
    cancelled = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())

    volunteer_offer = db.relationship("VolunteerOffer", back_populates="window_offers")
    volunteer_window = db.relationship("VolunteerWindow", back_populates="window_offers")
    response = db.relationship(
        "VolunteerOfferResponse", back_populates="volunteer_window_offer", uselist=False
    )

    __table_args__ = (
        db.UniqueConstraint(
            "volunteer_offer_id",
            "volunteer_window_id",
            name="uq_volunteer_window_offer_offer_window",
        ),
    )

    def to_dict(self):
        return {
            "id": str(self.id),
            "volunteer_offer_id": str(self.volunteer_offer_id),
            "volunteer_window_id": str(self.volunteer_window_id),
            "uid": self.uid,
            "sequence": self.sequence,
            "cancelled": self.cancelled,
        }


class VolunteerOfferResponse(TimestampMixin, db.Model):
    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    volunteer_window_offer_id = db.Column(
        db.Uuid, db.ForeignKey("volunteer_window_offer.id"), nullable=False, unique=True
    )
    accepted = db.Column(db.Boolean, nullable=False)

    volunteer_window_offer = db.relationship("VolunteerWindowOffer", back_populates="response")

    def to_dict(self):
        return {
            "id": str(self.id),
            "volunteer_window_offer_id": str(self.volunteer_window_offer_id),
            "accepted": self.accepted,
            **self.timestamps_dict(),
        }


def _enum_column(enum_cls, name):
    """Store the enum's values (not member names), enforced by a CHECK on SQLite."""
    return db.Enum(
        enum_cls,
        name=name,
        values_callable=lambda cls: [m.value for m in cls],
        create_constraint=True,
    )


class VolunteerInteraction(enum.Enum):
    MULTISELECT = "multiselect"
    SELECT = "select"


class ContentType(enum.Enum):
    TEXT = "text"
    CALENDAR = "calendar"
    ROW_ORDER = "row_order"  # the rows' manual order; see ordering.py


class EnrichmentType(db.Model):
    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    name = db.Column(db.String(255), nullable=False)
    event_id = db.Column(db.Uuid, db.ForeignKey("event.id"), nullable=False, index=True)
    volunteer_interaction = db.Column(
        _enum_column(VolunteerInteraction, "volunteer_interaction"), nullable=False
    )

    event = db.relationship("Event", back_populates="enrichment_types")
    fragment_types = db.relationship("EnrichmentFragmentType", back_populates="enrichment_type")
    enrichments = db.relationship("Enrichment", back_populates="enrichment_type")

    def to_dict(self):
        return {
            "id": str(self.id),
            "name": self.name,
            "event_id": str(self.event_id),
            "volunteer_interaction": self.volunteer_interaction.value,
        }


class EnrichmentFragmentType(db.Model):
    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    name = db.Column(db.String(255), nullable=False)
    hidden = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    enrichment_type_id = db.Column(
        db.Uuid, db.ForeignKey("enrichment_type.id"), nullable=False, index=True
    )
    content_type = db.Column(_enum_column(ContentType, "content_type"), nullable=False)
    # Which fields rows are sorted by: lower first, 0 not at all (see ordering.py).
    sort_priority = db.Column(db.Integer, nullable=False, default=0, server_default="0")

    enrichment_type = db.relationship("EnrichmentType", back_populates="fragment_types")

    def to_dict(self):
        return {
            "id": str(self.id),
            "name": self.name,
            "hidden": self.hidden,
            "enrichment_type_id": str(self.enrichment_type_id),
            "content_type": self.content_type.value,
            "sort_priority": self.sort_priority,
        }


class Enrichment(db.Model):
    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    enrichment_type_id = db.Column(
        db.Uuid, db.ForeignKey("enrichment_type.id"), nullable=False, index=True
    )

    enrichment_type = db.relationship("EnrichmentType", back_populates="enrichments")
    text_fragments = db.relationship("TextEnrichment", back_populates="enrichment")
    calendar_fragments = db.relationship("CalendarEnrichment", back_populates="enrichment")
    row_order_fragments = db.relationship("RowOrderEnrichment", back_populates="enrichment")
    offer_enrichments = db.relationship("VolunteerOfferEnrichment", back_populates="enrichment")

    def to_dict(self):
        return {"id": str(self.id), "enrichment_type_id": str(self.enrichment_type_id)}


class TextEnrichment(db.Model):
    CONTENT_TYPE = ContentType.TEXT  # the field content type this class stores

    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    enrichment_id = db.Column(
        db.Uuid, db.ForeignKey("enrichment.id"), nullable=False, index=True
    )
    enrichment_fragment_type_id = db.Column(
        db.Uuid, db.ForeignKey("enrichment_fragment_type.id"), nullable=False, index=True
    )
    value = db.Column(db.String(255), nullable=False)

    enrichment = db.relationship("Enrichment", back_populates="text_fragments")
    enrichment_fragment_type = db.relationship("EnrichmentFragmentType")

    def to_dict(self):
        return {
            "id": str(self.id),
            "enrichment_id": str(self.enrichment_id),
            "enrichment_fragment_type_id": str(self.enrichment_fragment_type_id),
            "value": self.value,
        }


class CalendarEnrichment(db.Model):
    CONTENT_TYPE = ContentType.CALENDAR  # the field content type this class stores

    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    enrichment_id = db.Column(
        db.Uuid, db.ForeignKey("enrichment.id"), nullable=False, index=True
    )
    enrichment_fragment_type_id = db.Column(
        db.Uuid, db.ForeignKey("enrichment_fragment_type.id"), nullable=False, index=True
    )
    start = db.Column(UTCDateTime, nullable=False)
    end = db.Column(UTCDateTime, nullable=False)

    enrichment = db.relationship("Enrichment", back_populates="calendar_fragments")
    enrichment_fragment_type = db.relationship("EnrichmentFragmentType")

    __table_args__ = (
        db.CheckConstraint('start <= "end"', name="ck_calendar_enrichment_start_before_end"),
    )

    def to_dict(self):
        return {
            "id": str(self.id),
            "enrichment_id": str(self.enrichment_id),
            "enrichment_fragment_type_id": str(self.enrichment_fragment_type_id),
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
        }


class RowOrderEnrichment(db.Model):
    CONTENT_TYPE = ContentType.ROW_ORDER  # the field content type this class stores

    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    enrichment_id = db.Column(
        db.Uuid, db.ForeignKey("enrichment.id"), nullable=False, index=True
    )
    enrichment_fragment_type_id = db.Column(
        db.Uuid, db.ForeignKey("enrichment_fragment_type.id"), nullable=False, index=True
    )
    value = db.Column(db.Integer, nullable=False)  # set by ordering.py, never typed

    enrichment = db.relationship("Enrichment", back_populates="row_order_fragments")
    enrichment_fragment_type = db.relationship("EnrichmentFragmentType")

    def to_dict(self):
        return {
            "id": str(self.id),
            "enrichment_id": str(self.enrichment_id),
            "enrichment_fragment_type_id": str(self.enrichment_fragment_type_id),
            "value": self.value,
        }


class VolunteerOfferEnrichment(TimestampMixin, db.Model):
    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    volunteer_offer_id = db.Column(
        db.Uuid, db.ForeignKey("volunteer_offer.id"), nullable=False, index=True
    )
    enrichment_id = db.Column(
        db.Uuid, db.ForeignKey("enrichment.id"), nullable=False, index=True
    )

    volunteer_offer = db.relationship("VolunteerOffer", back_populates="offer_enrichments")
    enrichment = db.relationship("Enrichment", back_populates="offer_enrichments")

    __table_args__ = (
        db.UniqueConstraint(
            "volunteer_offer_id",
            "enrichment_id",
            name="uq_volunteer_offer_enrichment_offer_enrichment",
        ),
    )

    def to_dict(self):
        return {
            "id": str(self.id),
            "volunteer_offer_id": str(self.volunteer_offer_id),
            "enrichment_id": str(self.enrichment_id),
            **self.timestamps_dict(),
        }


class OutboxDisposition(enum.StrEnum):
    """How an attempt to send ended, as recorded by the mailer's report. A claim
    that was never reported has none. Members are their stored strings."""

    SENT = "sent"            # handed to the transport
    FAILED = "failed"        # failed in a way that may work later; retried
    REFUSED = "refused"      # the app declined to send it (a recipient not allowed); not retried
    CANCELLED = "cancelled"  # its signup or event went away before it was sent


class OutboxMessage(db.Model):
    """An email waiting to be sent, or already handled. Holds no link or token:
    the link is made from the signup when the message is rendered.

    next_attempt_on is when the message is next due. None means nothing more
    will happen to it: it was sent, refused, cancelled or given up. Which one is
    in its last attempt.
    """

    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    recipient = db.Column(db.String(255), nullable=False)
    from_name = db.Column(db.String(255), nullable=True)
    from_address = db.Column(db.String(255), nullable=False)
    reply_to = db.Column(db.String(255), nullable=True)
    # The signup is removed with SET NULL, not deleted along with it, so the
    # record of what was sent survives. The row then keeps the recipient's
    # address; a privacy deletion must scrub it.
    volunteer_offer_id = db.Column(
        db.Uuid, db.ForeignKey("volunteer_offer.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_on = db.Column(UTCDateTime, nullable=False, default=_utcnow)
    next_attempt_on = db.Column(UTCDateTime, nullable=True, index=True)

    attempts = db.relationship(
        "OutboxAttempt", back_populates="outbox_message", order_by="OutboxAttempt.attempted_on"
    )

    __table_args__ = (
        # Without a signup there is nothing to render a link from.
        db.CheckConstraint(
            "volunteer_offer_id IS NOT NULL OR next_attempt_on IS NULL",
            name="ck_outbox_message_signup_while_due",
        ),
    )


class OutboxAttempt(db.Model):
    """One claim of an OutboxMessage for sending, and how it ended.

    disposition and reported_on stay None until the mailer reports, so a claim
    that never reported (the mailer died or timed out) is visible as such.
    detail is the SES message id for a sent attempt, and the reason otherwise.
    """

    id = db.Column(db.Uuid, primary_key=True, default=uuid.uuid4)
    outbox_message_id = db.Column(
        db.Uuid, db.ForeignKey("outbox_message.id"), nullable=False, index=True
    )
    attempted_on = db.Column(UTCDateTime, nullable=False, default=_utcnow)
    reported_on = db.Column(UTCDateTime, nullable=True)
    disposition = db.Column(db.String(32), nullable=True)  # an OutboxDisposition
    detail = db.Column(db.Text, nullable=True)

    outbox_message = db.relationship("OutboxMessage", back_populates="attempts")

    __table_args__ = (
        db.CheckConstraint(
            "disposition IN (" + ", ".join(f"'{d.value}'" for d in OutboxDisposition) + ")",
            name="ck_outbox_attempt_disposition",
        ),
        db.CheckConstraint(
            "(reported_on IS NULL) = (disposition IS NULL)",
            name="ck_outbox_attempt_reported_with_disposition",
        ),
    )


class RateLimit(db.Model):
    """Shared rate-limit counters (see api/ratelimit_storage.py).

    Kept in the database so every Lambda instance sees the same counts.
    """

    # sha256 of the limiter's key, so arbitrarily long keys (e.g. a huge
    # submitted login name) can't overflow the primary key index.
    key_hash = db.Column(db.String(64), primary_key=True)
    hits = db.Column(db.Integer, nullable=False)
    # Unix time when the current window ends.
    expires_at = db.Column(db.Float, nullable=False, index=True)


_FRAGMENT_CLASSES = (TextEnrichment, CalendarEnrichment, RowOrderEnrichment)


def _check_fragment(session, fragment):
    """A fragment's type must match its class and belong to its enrichment's type."""
    label = f"{type(fragment).__name__} {fragment.id}"
    fragment_type = session.get(EnrichmentFragmentType, fragment.enrichment_fragment_type_id)
    enrichment = session.get(Enrichment, fragment.enrichment_id)
    if fragment_type is None or enrichment is None:
        raise ValueError(f"{label} references a missing enrichment or fragment type")
    if fragment_type.content_type is not fragment.CONTENT_TYPE:
        raise ValueError(
            f"{label} uses fragment type {fragment_type.id} with content type "
            f"{fragment_type.content_type.value!r}, expected {fragment.CONTENT_TYPE.value!r}"
        )
    if fragment_type.enrichment_type_id != enrichment.enrichment_type_id:
        raise ValueError(
            f"{label} uses fragment type {fragment_type.id} from enrichment type "
            f"{fragment_type.enrichment_type_id}, but its enrichment {enrichment.id} "
            f"is of enrichment type {enrichment.enrichment_type_id}"
        )


@event.listens_for(Session, "after_flush")
def _validate_enrichment_fragments(session, flush_context):
    """Reject fragment/type mismatches before the transaction can commit.

    Runs after the flush so foreign keys are populated however they were set
    (relationship or raw id). Raising here rolls the flush back. Changes to a
    fragment type or an enrichment re-check every fragment that depends on it.
    """
    fragments = set()
    with session.no_autoflush:
        for obj in (*session.new, *session.dirty):
            if isinstance(obj, _FRAGMENT_CLASSES):
                fragments.add(obj)
            elif isinstance(obj, EnrichmentFragmentType):
                for cls in _FRAGMENT_CLASSES:
                    fragments.update(
                        session.scalars(select(cls).filter_by(enrichment_fragment_type_id=obj.id))
                    )
            elif isinstance(obj, Enrichment):
                for cls in _FRAGMENT_CLASSES:
                    fragments.update(session.scalars(select(cls).filter_by(enrichment_id=obj.id)))

        for fragment in fragments - set(session.deleted):
            _check_fragment(session, fragment)
