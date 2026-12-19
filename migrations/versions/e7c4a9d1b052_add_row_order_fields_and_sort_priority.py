"""add row_order fields and sort priority

Adds the row_order content type, its value table and a sort priority for every
field. Each existing enrichment type gets a hidden row_order field named
"Order" with priority 1, whose numbers follow the order the signup page showed
until now, so volunteers see no change: by visible values, taken in field name
order, with rows that have none first and ties broken by id.

Revision ID: e7c4a9d1b052
Revises: c3e1f4a7b920
Create Date: 2026-12-19 12:00:00.000000

"""
import uuid
from contextlib import contextmanager
from datetime import timezone

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e7c4a9d1b052'
down_revision = 'c3e1f4a7b920'
branch_labels = None
depends_on = None

SPACING = 1_000_000
OLD_TYPES = ("text", "calendar")
NEW_TYPES = (*OLD_TYPES, "row_order")

# Only the columns read or written here, as they are at this revision.
enrichment_type = sa.table("enrichment_type", sa.column("id", sa.Uuid))
enrichment = sa.table(
    "enrichment", sa.column("id", sa.Uuid), sa.column("enrichment_type_id", sa.Uuid)
)
field = sa.table(
    "enrichment_fragment_type", sa.column("id", sa.Uuid), sa.column("name", sa.String),
    sa.column("hidden", sa.Boolean), sa.column("enrichment_type_id", sa.Uuid),
    sa.column("content_type", sa.Enum(*NEW_TYPES, name="content_type")),
    sa.column("sort_priority", sa.Integer),
)
text_value = sa.table(
    "text_enrichment", sa.column("enrichment_id", sa.Uuid),
    sa.column("enrichment_fragment_type_id", sa.Uuid), sa.column("value", sa.String),
)
calendar_value = sa.table(
    "calendar_enrichment", sa.column("enrichment_id", sa.Uuid),
    sa.column("enrichment_fragment_type_id", sa.Uuid),
    sa.column("start", sa.DateTime(timezone=True)),
)
order_value = sa.table(
    "row_order_enrichment", sa.column("id", sa.Uuid), sa.column("enrichment_id", sa.Uuid),
    sa.column("enrichment_fragment_type_id", sa.Uuid), sa.column("value", sa.Integer),
)


def _postgres():
    return op.get_bind().dialect.name == "postgresql"


@contextmanager
def _sqlite_table_rebuild():
    """Rebuilding a table other tables refer to needs foreign keys off, which
    SQLite only allows changing outside a transaction."""
    with op.get_context().autocommit_block():
        op.execute("PRAGMA foreign_keys=OFF")
    try:
        yield
    finally:
        with op.get_context().autocommit_block():
            op.execute("PRAGMA foreign_keys=ON")


def _set_sqlite_types(batch, old, new):
    # The enum is a CHECK constraint named after it.
    batch.drop_constraint("content_type", type_="check")
    batch.alter_column(
        "content_type",
        existing_nullable=False,
        existing_type=sa.Enum(*old, name="content_type", create_constraint=False),
        type_=sa.Enum(*new, name="content_type", create_constraint=True),
    )


def _utc_text(when):
    # SQLite returns times without the zone they were stored in (UTC).
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.astimezone(timezone.utc).isoformat()


def _add_row_order_fields():
    bind = op.get_bind()
    values = {}  # enrichment id: [(field name, value as signup compared it)]
    for table, column, as_text in (
        (text_value, text_value.c.value, str),
        (calendar_value, calendar_value.c.start, _utc_text),
    ):
        query = (
            sa.select(table.c.enrichment_id, field.c.name, column)
            .join_from(table, field, table.c.enrichment_fragment_type_id == field.c.id)
            .where(field.c.hidden.is_(False))
        )
        for enrichment_id, name, value in bind.execute(query):
            values.setdefault(enrichment_id, []).append((name, as_text(value)))

    def signup_order(row_id):
        return [value for _, value in sorted(values.get(row_id, []))], str(row_id)

    rows = {}
    for row_id, type_id in bind.execute(
        sa.select(enrichment.c.id, enrichment.c.enrichment_type_id)
    ):
        rows.setdefault(type_id, []).append(row_id)

    for type_id in bind.execute(sa.select(enrichment_type.c.id)).scalars().all():
        field_id = uuid.uuid4()
        bind.execute(field.insert().values(
            id=field_id, name="Order", hidden=True, enrichment_type_id=type_id,
            content_type="row_order", sort_priority=1,
        ))
        for number, row_id in enumerate(sorted(rows.get(type_id, []), key=signup_order), start=1):
            bind.execute(order_value.insert().values(
                id=uuid.uuid4(), enrichment_id=row_id, enrichment_fragment_type_id=field_id,
                value=number * SPACING,
            ))


def upgrade():
    priority = sa.Column("sort_priority", sa.Integer(), nullable=False, server_default="0")
    if _postgres():
        # A new enum value can't be used until it has been committed.
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE content_type ADD VALUE IF NOT EXISTS 'row_order'")
        op.add_column("enrichment_fragment_type", priority)
    else:
        with _sqlite_table_rebuild():
            with op.batch_alter_table("enrichment_fragment_type", recreate="always") as batch:
                _set_sqlite_types(batch, OLD_TYPES, NEW_TYPES)
                batch.add_column(priority)

    op.create_table(
        "row_order_enrichment",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("enrichment_id", sa.Uuid(), nullable=False),
        sa.Column("enrichment_fragment_type_id", sa.Uuid(), nullable=False),
        sa.Column("value", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["enrichment_fragment_type_id"], ["enrichment_fragment_type.id"]),
        sa.ForeignKeyConstraint(["enrichment_id"], ["enrichment.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("enrichment_fragment_type_id", "enrichment_id"):
        op.create_index(op.f(f"ix_row_order_enrichment_{column}"), "row_order_enrichment", [column])

    _add_row_order_fields()


def downgrade():
    op.drop_table("row_order_enrichment")
    op.execute(field.delete().where(field.c.content_type == "row_order"))

    if _postgres():
        op.drop_column("enrichment_fragment_type", "sort_priority")
        # Postgres can't drop a value from an enum, so make the old type again.
        op.execute("ALTER TYPE content_type RENAME TO content_type_old")
        op.execute("CREATE TYPE content_type AS ENUM ('text', 'calendar')")
        op.execute(
            "ALTER TABLE enrichment_fragment_type ALTER COLUMN content_type "
            "TYPE content_type USING content_type::text::content_type"
        )
        op.execute("DROP TYPE content_type_old")
    else:
        with _sqlite_table_rebuild():
            with op.batch_alter_table("enrichment_fragment_type", recreate="always") as batch:
                _set_sqlite_types(batch, NEW_TYPES, OLD_TYPES)
                batch.drop_column("sort_priority")
