"""add email v1 tables and columns

Emailed signup links: a link version and a verification time on signups, a
Reply-To address on events, and the outbox, with a row per attempt to send.
Every signup that exists now counts as verified, as of this migration, so none
is mistaken for spam. Their updated_on is left alone: it tracks only what the
volunteer provides.

Revision ID: 5f6510c93933
Revises: e7c4a9d1b052
Create Date: 2026-12-31 13:27:35.882151

"""
from contextlib import contextmanager
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa

import api.models  # custom column types, e.g. api.models.UTCDateTime


# revision identifiers, used by Alembic.
revision = '5f6510c93933'
down_revision = 'e7c4a9d1b052'
branch_labels = None
depends_on = None

# Only the columns written here, as they are at this revision. A plain table
# has no onupdate, so updated_on stays as it is.
volunteer_offer = sa.table("volunteer_offer", sa.column("verified_on", api.models.UTCDateTime()))


@contextmanager
def _sqlite_table_rebuild():
    """SQLite drops a column by rebuilding its table, which other tables refer to,
    so foreign keys must be off; SQLite only allows changing that outside a
    transaction. Nothing to do on Postgres."""
    if op.get_bind().dialect.name != "sqlite":
        yield
        return
    with op.get_context().autocommit_block():
        op.execute("PRAGMA foreign_keys=OFF")
    try:
        yield
    finally:
        with op.get_context().autocommit_block():
            op.execute("PRAGMA foreign_keys=ON")


def upgrade():
    op.create_table('outbox_message',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('recipient', sa.String(length=255), nullable=False),
    sa.Column('from_name', sa.String(length=255), nullable=True),
    sa.Column('from_address', sa.String(length=255), nullable=False),
    sa.Column('reply_to', sa.String(length=255), nullable=True),
    sa.Column('volunteer_offer_id', sa.Uuid(), nullable=True),
    sa.Column('created_on', api.models.UTCDateTime(timezone=True), nullable=False),
    sa.Column('next_attempt_on', api.models.UTCDateTime(timezone=True), nullable=True),
    sa.CheckConstraint('volunteer_offer_id IS NOT NULL OR next_attempt_on IS NULL', name='ck_outbox_message_signup_while_due'),
    sa.ForeignKeyConstraint(['volunteer_offer_id'], ['volunteer_offer.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('outbox_message', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_outbox_message_next_attempt_on'), ['next_attempt_on'], unique=False)
        batch_op.create_index(batch_op.f('ix_outbox_message_volunteer_offer_id'), ['volunteer_offer_id'], unique=False)

    op.create_table('outbox_attempt',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('outbox_message_id', sa.Uuid(), nullable=False),
    sa.Column('attempted_on', api.models.UTCDateTime(timezone=True), nullable=False),
    sa.Column('reported_on', api.models.UTCDateTime(timezone=True), nullable=True),
    sa.Column('disposition', sa.String(length=32), nullable=True),
    sa.Column('detail', sa.Text(), nullable=True),
    sa.CheckConstraint("disposition IN ('sent', 'failed', 'refused', 'cancelled')", name='ck_outbox_attempt_disposition'),
    sa.CheckConstraint('(reported_on IS NULL) = (disposition IS NULL)', name='ck_outbox_attempt_reported_with_disposition'),
    sa.ForeignKeyConstraint(['outbox_message_id'], ['outbox_message.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('outbox_attempt', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_outbox_attempt_outbox_message_id'), ['outbox_message_id'], unique=False)

    with op.batch_alter_table('event', schema=None) as batch_op:
        batch_op.add_column(sa.Column('reply_to', sa.String(length=255), nullable=True))

    with op.batch_alter_table('volunteer_offer', schema=None) as batch_op:
        batch_op.add_column(sa.Column('link_version', sa.Integer(), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('verified_on', api.models.UTCDateTime(timezone=True), nullable=True))

    op.execute(volunteer_offer.update().values(verified_on=datetime.now(timezone.utc)))


def downgrade():
    with _sqlite_table_rebuild():
        with op.batch_alter_table('volunteer_offer', schema=None) as batch_op:
            batch_op.drop_column('verified_on')
            batch_op.drop_column('link_version')

        with op.batch_alter_table('event', schema=None) as batch_op:
            batch_op.drop_column('reply_to')

    with op.batch_alter_table('outbox_attempt', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_outbox_attempt_outbox_message_id'))

    op.drop_table('outbox_attempt')
    with op.batch_alter_table('outbox_message', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_outbox_message_volunteer_offer_id'))
        batch_op.drop_index(batch_op.f('ix_outbox_message_next_attempt_on'))

    op.drop_table('outbox_message')
