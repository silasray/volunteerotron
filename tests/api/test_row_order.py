"""The order of an enrichment type's rows (api/ordering.py): sort priorities,
the row_order field's manual order, and the migration that introduced them."""
from itertools import permutations
import uuid

import pytest
from flask_migrate import downgrade, stamp, upgrade
from sqlalchemy import select

from api import ordering
from api.models import EnrichmentFragmentType, RowOrderEnrichment, db

from .conftest import at, field

CONFIG = "/api/admin/event-config/acme/spring-fair"
BEFORE_ROW_ORDER = "c3e1f4a7b920"  # the migration before the one that adds it
S = ordering.SPACING
TEXT = (("Label", "text", False),)
MANUAL = (("Label", "text", False), ("Order", "row_order", True))


@pytest.fixture
def headers(event, make_user, add_member, auth):
    user = make_user("admin")
    add_member(user, event.organization, is_admin=True)
    return auth(user)


@pytest.fixture
def etype(event, make_type):
    return make_type(event, fields=MANUAL)


@pytest.fixture
def rows(etype, make_option):
    return [make_option(etype, {"Label": name}) for name in "cab"]


@pytest.fixture
def config_type(api, headers):
    def get(etype):
        resp = api.get(f"{CONFIG}/config", headers=headers)
        return next(t for t in resp.json["enrichment_types"] if t["id"] == str(etype.id))
    return get


@pytest.fixture
def shown(api, config_type):
    """Row ids as ordered on the configure page, checked against signup."""
    def get(etype):
        order = [e["id"] for e in config_type(etype)["enrichments"]]
        form = api.get("/api/acme/spring-fair/volunteer-form").json
        signup = [t for t in form["enrichment_types"] if t["id"] == str(etype.id)]
        if signup:
            assert [e["id"] for e in signup[0]["enrichments"]] == order
        return order
    return get


@pytest.fixture
def prioritize(api, headers):
    def send(etype, name, priority):
        resp = api.patch(f"{CONFIG}/fields/{field(etype, name).id}", headers=headers,
                         json={"sort_priority": priority})
        assert resp.status_code == 200, resp.json
    return send


@pytest.fixture
def move(api, headers):
    def send(row, previous=None, following=None):
        return api.patch(f"{CONFIG}/enrichments/{row.id}", headers=headers, json={
            "previous_id": previous and str(previous.id), "next_id": following and str(following.id)})
    return send


@pytest.fixture
def add_row(api, headers):
    def send(etype):
        resp = api.post(f"{CONFIG}/enrichment-types/{etype.id}/enrichments", headers=headers)
        assert resp.status_code == 201
        return resp.json["id"]
    return send


@pytest.fixture
def add_order_field(api, headers):
    def send(etype, name="Order"):
        return api.post(f"{CONFIG}/enrichment-types/{etype.id}/fields", headers=headers,
                        json={"name": name, "content_type": "row_order"})
    return send


def ids(*rows):
    return [str(r.id) for r in rows]


def numbers(db_ctx, *rows):
    row_ids = [r.id for r in rows]  # read first: a deleted row can't be reloaded
    db_ctx.expire_all()
    return [db_ctx.scalar(select(RowOrderEnrichment.value).filter_by(enrichment_id=i))
            for i in row_ids]


def set_numbers(db_ctx, rows, values):
    for row, value in zip(rows, values):
        db_ctx.scalar(select(RowOrderEnrichment).filter_by(enrichment_id=row.id)).value = value
    db_ctx.commit()


# ---------------------------------------------------------------- sorting


def test_text_sorts_ignoring_case(event, make_type, make_option, shown, prioritize):
    etype = make_type(event)
    zebra, apple, mango = [make_option(etype, {"Label": v}) for v in ("Zebra", "apple", "Mango")]
    blank = make_option(etype)
    prioritize(etype, "Label", 1)
    assert shown(etype) == ids(apple, mango, zebra, blank)


def test_calendar_sorts_by_start_then_end(event, make_type, make_option, shown, prioritize):
    etype = make_type(event, fields=(("When", "calendar", False),))
    later = make_option(etype, {"When": (at(5), at(5, 12))})
    blank = make_option(etype)
    long = make_option(etype, {"When": (at(2), at(2, 14))})
    short = make_option(etype, {"When": (at(2), at(2, 10))})
    wanted = ids(short, long, later, blank)
    assert shown(etype) == wanted  # with no priority, by its visible values
    prioritize(etype, "When", 1)
    assert shown(etype) == wanted


def test_lower_priorities_sort_first_and_ties_go_left_to_right(event, make_type, make_option,
                                                               shown, prioritize):
    etype = make_type(event, fields=(("B", "text", False), ("A", "text", False)))
    one = make_option(etype, {"A": "1", "B": "2"})
    two = make_option(etype, {"A": "2", "B": "1"})
    assert shown(etype) == ids(one, two)
    prioritize(etype, "B", 1)
    assert shown(etype) == ids(two, one)
    prioritize(etype, "A", 1)  # equal: "A" is left of "B"
    assert shown(etype) == ids(one, two)
    prioritize(etype, "A", 2)
    assert shown(etype) == ids(two, one)


def test_manual_order_wins_a_tie(etype, rows, shown, prioritize):
    prioritize(etype, "Label", 1)
    assert shown(etype) == ids(*rows)


def test_a_hidden_field_can_sort_without_being_sent(api, event, make_type, make_option, shown,
                                                    prioritize):
    etype = make_type(event, fields=(("Label", "text", False), ("Rank", "text", True)))
    a = make_option(etype, {"Label": "a", "Rank": "secret-2"})
    b = make_option(etype, {"Label": "b", "Rank": "secret-1"})
    assert shown(etype) == ids(a, b)  # not by a hidden value without a priority
    prioritize(etype, "Rank", 1)
    assert shown(etype) == ids(b, a)
    assert "secret" not in api.get("/api/acme/spring-fair/volunteer-form").text


@pytest.mark.parametrize("priority", [-1, 1.5, "1", None, True, 2**31])
def test_bad_priority_is_refused(api, headers, etype, priority, db_ctx):
    resp = api.patch(f"{CONFIG}/fields/{field(etype, 'Label').id}", headers=headers,
                     json={"sort_priority": priority})
    assert resp.status_code == 400
    db_ctx.expire_all()
    assert field(etype, "Label").sort_priority == 0


# ---------------------------------------------------------------- the row_order field


def test_a_new_enrichment_type_has_one(api, headers, event, db_ctx):
    resp = api.post(f"{CONFIG}/enrichment-types", headers=headers,
                    json={"name": "Roles", "volunteer_interaction": "multiselect"})
    assert resp.status_code == 201
    made = db_ctx.scalars(select(EnrichmentFragmentType)).one()
    assert (made.name, made.content_type.value, made.hidden, made.sort_priority) == (
        "Order", "row_order", True, 1)


def test_only_one_per_type(etype, add_order_field):
    resp = add_order_field(etype, "Another")
    assert resp.status_code == 409
    assert resp.json == {"error": "this enrichment type already has a row_order field"}


def test_adding_it_numbers_rows_as_shown(event, make_type, make_option, add_order_field, shown,
                                         db_ctx, config_type):
    etype = make_type(event)
    c, a, b = [make_option(etype, {"Label": v}) for v in "cab"]
    assert add_order_field(etype, "Mine").status_code == 201
    assert shown(etype) == ids(a, b, c)
    assert numbers(db_ctx, a, b, c) == [S, 2 * S, 3 * S]
    found = config_type(etype)
    assert [f["name"] for f in found["fields"]] == ["Label", "Mine"]  # last, whatever its name
    assert found["reorderable"] is True


def test_removing_and_adding_it_again_moves_nothing(api, headers, etype, rows, shown, move,
                                                    add_order_field):
    move(rows[2], None, rows[0])
    order_id = field(etype, "Order").id
    resp = api.delete(f"{CONFIG}/fields/{order_id}", headers=headers, json={})
    assert resp.status_code == 409  # confirmed like any field with values
    assert api.delete(f"{CONFIG}/fields/{order_id}", headers=headers,
                      json={"cascade": True}).status_code == 200
    by_value = ids(rows[1], rows[2], rows[0])
    assert shown(etype) == by_value
    assert add_order_field(etype).status_code == 201
    assert shown(etype) == by_value


def test_its_values_cannot_be_typed(api, headers, etype, rows, db_ctx):
    resp = api.put(f"{CONFIG}/enrichment-types/{etype.id}/values", headers=headers,
                   json={"values": {str(rows[0].id): {str(field(etype, "Order").id): "5"}}})
    assert resp.status_code == 400
    assert numbers(db_ctx, rows[0]) == [S]


def test_deleting_a_row_deletes_its_number(api, headers, rows, db_ctx):
    assert api.delete(f"{CONFIG}/enrichments/{rows[0].id}", headers=headers,
                      json={}).status_code == 200
    assert numbers(db_ctx, *rows) == [None, 2 * S, 3 * S]


def test_shown_to_volunteers_like_any_field(api, headers, etype, rows):
    def fragments():
        form = api.get("/api/acme/spring-fair/volunteer-form").json
        return [f["value"] for f in form["enrichment_types"][0]["enrichments"][0]["fragments"]]

    assert fragments() == ["c"]
    api.patch(f"{CONFIG}/fields/{field(etype, 'Order').id}", headers=headers, json={"hidden": False})
    assert fragments() == ["c", S]


# ---------------------------------------------------------------- adding and moving


def test_added_rows_go_last(etype, add_row, shown, db_ctx):
    added = [add_row(etype) for _ in range(3)]
    assert shown(etype) == added
    db_ctx.expire_all()
    assert sorted(db_ctx.scalars(select(RowOrderEnrichment.value))) == [S, 2 * S, 3 * S]


def test_add_after_the_last_possible_number_renumbers(etype, rows, add_row, shown, db_ctx):
    set_numbers(db_ctx, rows, [1, 2, ordering.MAX_NUMBER])
    new = add_row(etype)
    assert shown(etype) == ids(*rows) + [new]
    assert numbers(db_ctx, *rows) == [S, 2 * S, 3 * S]


@pytest.mark.parametrize("moved, previous, following, expected", [
    (2, None, 0, [2, 0, 1]),  # to the top
    (0, 2, None, [1, 2, 0]),  # to the bottom
    (2, 0, 1, [0, 2, 1]),     # between
])
def test_move(etype, rows, move, shown, db_ctx, moved, previous, following, expected):
    before = numbers(db_ctx, *rows)
    resp = move(rows[moved], None if previous is None else rows[previous],
                None if following is None else rows[following])
    assert resp.status_code == 200, resp.json
    after = numbers(db_ctx, *rows)
    assert resp.json == {"values": dict(zip(ids(*rows), after))}
    assert shown(etype) == ids(*(rows[i] for i in expected))
    assert [i for i in range(3) if after[i] != before[i]] == [moved]  # one row written


def test_a_move_to_the_top_stops_at_1_then_ties(etype, rows, move, shown, db_ctx):
    c, a, b = rows  # by label
    assert move(b, None, c).status_code == 200
    assert numbers(db_ctx, b, c, a) == [1, S, 2 * S]
    # Nothing is free above 1: the two tie, and their labels decide.
    assert move(a, None, b).status_code == 200
    assert numbers(db_ctx, a, b, c) == [1, 1, S]
    assert shown(etype) == ids(a, b, c)


def test_dragging_rows_away_frees_a_number_above_1(etype, rows, move, shown, db_ctx):
    c, a, b = rows
    set_numbers(db_ctx, rows, [1, 1, 3 * S])  # c and a tied
    assert move(a, b, None).status_code == 200
    assert numbers(db_ctx, c, b, a) == [1, 3 * S, 4 * S]
    assert move(c, b, a).status_code == 200
    assert move(a, None, b).status_code == 200
    assert numbers(db_ctx, a, b) == [2 * S, 3 * S]


@pytest.mark.parametrize("values", [[10, 11, 30], [10, 10, 30]])
def test_move_with_no_free_number_ties(etype, rows, move, shown, db_ctx, values):
    set_numbers(db_ctx, rows, values)
    a, b, c = [next(r for r in rows if str(r.id) == i) for i in shown(etype)]
    assert move(c, a, b).status_code == 200
    # Only the moved row is written.
    assert numbers(db_ctx, a, b, c) == [values[0], values[1], 10]


@pytest.mark.parametrize("wanted", list(permutations(range(3))))
def test_dragging_each_row_to_the_bottom_untangles_any_ties(etype, rows, move, shown, db_ctx, wanted):
    set_numbers(db_ctx, rows, [1, 1, 1])
    by_id = {str(r.id): r for r in rows}
    for index in wanted:
        row = rows[index]
        others = [by_id[i] for i in shown(etype) if i != str(row.id)]
        assert move(row, others[-1], None).status_code == 200
    assert shown(etype) == ids(*(rows[i] for i in wanted))
    assert len(set(numbers(db_ctx, *rows))) == 3


def test_move_past_the_last_possible_number_ties(etype, rows, move, db_ctx):
    last = 2**31 - 1
    set_numbers(db_ctx, rows, [10, 20, last])
    c, a, b = rows
    assert move(c, b, None).status_code == 200
    assert numbers(db_ctx, c, a, b) == [last, 20, last]


def test_rows_move_only_within_their_group(event, make_type, make_option, move, shown, prioritize,
                                           db_ctx):
    etype = make_type(event, fields=(("Day", "text", False), ("Order", "row_order", True)))
    tue1, mon1, tue2, mon2 = [make_option(etype, {"Day": d}) for d in ("tue", "mon", "Tue", "Mon")]
    prioritize(etype, "Day", 1)
    prioritize(etype, "Order", 2)
    assert shown(etype) == ids(mon1, mon2, tue1, tue2)
    assert move(tue2, None, tue1).status_code == 200  # top of its group
    assert shown(etype) == ids(mon1, mon2, tue2, tue1)
    assert move(mon1, mon2, None).status_code == 200  # bottom of its group
    assert shown(etype) == ids(mon2, mon1, tue2, tue1)
    assert move(mon1, tue2, None).status_code == 409  # into another group

    set_numbers(db_ctx, [tue1, mon1, tue2], [5, 6, 7])  # renumbering keeps the groups' order
    set_numbers(db_ctx, [mon2], [4])
    assert move(mon1, None, mon2).status_code == 200
    assert shown(etype)[:2] == ids(mon1, mon2)


@pytest.mark.parametrize("previous, following", [
    (None, 1),     # no longer the top
    (0, None),     # no longer the bottom
    (1, 0),        # the wrong way round
    (None, None),  # no longer the only row
])
def test_stale_move_is_refused(etype, rows, move, shown, previous, following):
    resp = move(rows[2], None if previous is None else rows[previous],
                None if following is None else rows[following])
    assert resp.status_code == 409
    assert resp.json == {"error": ordering.STALE}
    assert shown(etype) == ids(*rows)


def test_move_naming_a_deleted_row_is_refused(api, headers, rows, move):
    a, b, c = rows
    assert api.delete(f"{CONFIG}/enrichments/{a.id}", headers=headers, json={}).status_code == 200
    assert move(c, None, a).status_code == 409
    assert move(a, None, b).status_code == 409


@pytest.mark.parametrize("priority", [0, None], ids=["priority 0", "no field"])
def test_nothing_to_drag_without_an_order_in_use(event, make_type, make_option, move, prioritize,
                                                 config_type, priority):
    etype = make_type(event, fields=MANUAL if priority == 0 else TEXT)
    a, b = make_option(etype, {"Label": "a"}), make_option(etype, {"Label": "b"})
    if priority == 0:
        prioritize(etype, "Order", 0)
    assert config_type(etype)["reorderable"] is False
    assert move(b, None, a).status_code == 409


def test_priority_0_keeps_numbering_new_rows(etype, rows, add_row, shown, prioritize, db_ctx):
    prioritize(etype, "Order", 0)
    new = add_row(etype)
    assert shown(etype) == ids(rows[1], rows[2], rows[0]) + [new]  # by value, blank last
    prioritize(etype, "Order", 1)
    assert shown(etype) == ids(*rows) + [new]


@pytest.mark.parametrize("body", [
    {}, {"previous_id": None}, {"previous_id": "x", "next_id": None},
    {"previous_id": None, "next_id": 5},
])
def test_bad_move_request(api, headers, rows, body):
    assert api.patch(f"{CONFIG}/enrichments/{rows[0].id}", headers=headers,
                     json=body).status_code == 400


def test_move_of_a_row_that_never_existed(api, headers):
    resp = api.patch(f"{CONFIG}/enrichments/{uuid.uuid4()}", headers=headers,
                     json={"previous_id": None, "next_id": None})
    assert resp.status_code == 409


# ---------------------------------------------------------------- the migration


def migrate_again(api_app, db_ctx):
    """Back to before row_order, then forward, keeping the data."""
    db_ctx.close()  # no open transaction while the schema changes
    with api_app.app_context():
        stamp(revision="head")  # create_all, used on SQLite, records no revision
        db.session.remove()
        downgrade(revision=BEFORE_ROW_ORDER)
        upgrade()


def test_migration_keeps_the_order_signup_showed(api_app, event, make_type, make_option, db_ctx,
                                                 shown):
    # Field names sort as compared: "Name" before "When", whatever order they were added in.
    etype = make_type(event, fields=(("When", "calendar", False), ("Name", "text", False),
                                     ("Code", "text", True)))
    late = make_option(etype, {"Name": "gate", "When": (at(5), at(5, 12)), "Code": "1"})
    early = make_option(etype, {"Name": "gate", "When": (at(2), at(2, 12)), "Code": "9"})
    upper = make_option(etype, {"Name": "Zed", "Code": "5"})  # capitals came first
    blank = make_option(etype, {"Code": "7"})
    wanted = ids(blank, upper, early, late)

    migrate_again(api_app, db_ctx)

    assert shown(etype) == wanted
    assert numbers(db_ctx, blank, upper, early, late) == [S, 2 * S, 3 * S, 4 * S]
    added = db_ctx.scalar(select(EnrichmentFragmentType).filter_by(name="Order"))
    assert (added.content_type.value, added.hidden, added.sort_priority) == ("row_order", True, 1)


def test_migration_keeps_calendar_options_in_start_order(api_app, event, make_type, make_option,
                                                         db_ctx, shown):
    etype = make_type(event, fields=(("When", "calendar", False),))
    later = make_option(etype, {"When": (at(5), at(5, 12))})
    sooner = make_option(etype, {"When": (at(2), at(2, 12))})
    blank = make_option(etype)
    wanted = ids(blank, sooner, later)

    migrate_again(api_app, db_ctx)

    assert shown(etype) == wanted
