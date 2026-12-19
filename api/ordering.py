"""The order of an enrichment type's rows, the same on every page.

Rows are sorted by the fields that have a sort priority (lower first; on a tie
the row_order field, then left to right), then by their other visible values,
then by id. Empty values come last.

The row_order field holds the order admins arrange by dragging. Its numbers are
spread SPACING apart, so a move usually writes only the row being moved: it
takes a number between its new neighbors, never below 1. When there is no free
number it ties with one of them, and the usual tie rules order the two until
rows are dragged apart.

Whatever adds, moves or deletes rows calls lock_type first, so two requests
can't compute numbers from the same rows.
"""
from collections import namedtuple

from sqlalchemy import and_, func, select
from sqlalchemy.orm import aliased

from .errors import ApiError
from .models import (
    CalendarEnrichment,
    ContentType,
    Enrichment,
    EnrichmentType,
    RowOrderEnrichment,
    TextEnrichment,
    db,
)

SPACING = 1_000_000
# The largest the column holds (a 32-bit integer). Numbers start at 1.
MAX_NUMBER = 2**31 - 1
STALE = "the rows changed since this page was loaded; nothing was moved"

# A row, and what it was sorted by ahead of the row_order field: rows with equal
# groups can be dragged among themselves.
Sorted = namedtuple("Sorted", "row group")


def column_order(fields):
    """Fields as the configure page shows them: by name, row_order last."""
    return sorted(
        fields, key=lambda f: (f.content_type is ContentType.ROW_ORDER, f.name.lower(), str(f.id))
    )


def order_field(enrichment_type):
    """The type's row_order field, or None."""
    return next(
        (f for f in enrichment_type.fragment_types if f.content_type is ContentType.ROW_ORDER), None
    )


def reorderable(enrichment_type):
    field = order_field(enrichment_type)
    return field is not None and field.sort_priority > 0


def _sort_keys(field):
    """(model alias to join for this field, the expressions to sort by)."""
    if field.content_type is ContentType.TEXT:
        value = aliased(TextEnrichment)
        return value, [func.lower(value.value)]
    if field.content_type is ContentType.CALENDAR:
        value = aliased(CalendarEnrichment)
        return value, [value.start, value.end]
    value = aliased(RowOrderEnrichment)
    return value, [value.value]


def sorted_rows(enrichment_type):
    """The type's rows, in order, as Sorted tuples."""
    fields = column_order(enrichment_type.fragment_types)
    ranked = sorted(
        (f for f in fields if f.sort_priority > 0),
        # A stable sort, so otherwise equal fields stay left to right.
        key=lambda f: (f.sort_priority, f.content_type is not ContentType.ROW_ORDER),
    )
    fallback = [
        f for f in fields
        if f not in ranked and not f.hidden and f.content_type is not ContentType.ROW_ORDER
    ]

    query = select(Enrichment).filter(Enrichment.enrichment_type_id == enrichment_type.id)
    order, group_columns, ahead = [], [], True
    for field in ranked + fallback:
        value, keys = _sort_keys(field)
        query = query.outerjoin(value, and_(
            value.enrichment_id == Enrichment.id, value.enrichment_fragment_type_id == field.id
        ))
        order += [key.asc().nulls_last() for key in keys]
        if field.content_type is ContentType.ROW_ORDER:
            ahead = False
        elif ahead and field in ranked:
            group_columns += keys

    found = db.session.execute(query.add_columns(*group_columns).order_by(*order, Enrichment.id))
    rows = {}
    for row, *group in found:
        rows.setdefault(row.id, Sorted(row, tuple(group)))  # once each, however it joined
    return list(rows.values())


def lock_type(type_id):
    """Lock an enrichment type until the transaction ends.

    The lock is on the type, so it also covers rows that don't exist yet.
    Anything loaded before it is loaded again when next used. SQLite ignores it.
    """
    db.session.execute(select(EnrichmentType.id).filter_by(id=type_id).with_for_update())
    db.session.expire_all()


def _numbers(field):
    """{row id: its RowOrderEnrichment} for a row_order field."""
    found = db.session.scalars(
        select(RowOrderEnrichment).filter_by(enrichment_fragment_type_id=field.id)
    )
    return {n.enrichment_id: n for n in found}


def _manual_order(enrichment_type, numbers):
    """Every row in the order its numbers give, ties as currently shown."""
    rows = [s.row for s in sorted_rows(enrichment_type)]
    return sorted(rows, key=lambda r: numbers[r.id].value if r.id in numbers else MAX_NUMBER)


def number_rows(field, rows, numbers=None):
    """Number rows SPACING apart, in the order given."""
    if len(rows) * SPACING > MAX_NUMBER:
        raise ApiError("this enrichment has too many rows", 409)
    numbers = numbers or {}
    for position, row in enumerate(rows, start=1):
        if row.id in numbers:
            numbers[row.id].value = position * SPACING
        else:
            db.session.add(RowOrderEnrichment(
                enrichment=row, enrichment_fragment_type=field, value=position * SPACING
            ))


def append(enrichment_type, new_row):
    """Put a new, flushed row at the end of the manual order, if the type has one."""
    field = order_field(enrichment_type)
    if field is None:
        return
    numbers = _numbers(field)
    last = max((n.value for n in numbers.values()), default=0)
    if last + SPACING <= MAX_NUMBER:
        db.session.add(RowOrderEnrichment(
            enrichment=new_row, enrichment_fragment_type=field, value=last + SPACING
        ))
    else:
        rows = [r for r in _manual_order(enrichment_type, numbers) if r.id != new_row.id]
        number_rows(field, [*rows, new_row], numbers)


def move(enrichment_type, row_id, previous_id, next_id):
    """Drag a row between two others; None means there is no row on that side.

    Rows are only dragged among those tied on whatever sorts ahead of the
    row_order field, and previous_id and next_id are what the caller saw as the
    neighbors there: if they aren't next to each other any more, nothing moves.
    """
    if not reorderable(enrichment_type):
        raise ApiError(STALE, 409)
    shown = sorted_rows(enrichment_type)
    moved = next((s for s in shown if s.row.id == row_id), None)
    if moved is None:
        raise ApiError(STALE, 409)
    group = [s.row for s in shown if s.group == moved.group]
    ids = [r.id for r in group if r.id != row_id]
    if any(i is not None and i not in ids for i in (previous_id, next_id)):
        raise ApiError(STALE, 409)
    index = 0 if previous_id is None else ids.index(previous_id) + 1
    if (ids[index] if index < len(ids) else None) != next_id:
        raise ApiError(STALE, 409)
    if group.index(moved.row) == index:
        return  # already there

    field = order_field(enrichment_type)
    numbers = _numbers(field)
    before = numbers[previous_id].value if previous_id else None
    after = numbers[next_id].value if next_id else None
    if before is None:  # there is another row: a lone one is already in place
        number = after - SPACING
    elif after is None:
        number = before + SPACING
    else:
        number = (before + after) // 2
    # Kept in range, even where that ties it with a neighbor. No other row is
    # renumbered to make room.
    numbers[row_id].value = min(max(number, 1), MAX_NUMBER)
