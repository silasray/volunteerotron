"""The configure page (web/static/admin_configure.js), end to end.

Times are shown and typed in the browser's time zone (New York here) as
"YYYY-MM-DD HH:MM" and sent as UTC. Deleting something volunteers chose opens
a dialog offering to move their choices or delete them too. Values are saved
in the background, so problems are listed and highlighted without losing edits.
Edits that haven't been submitted are marked as unsaved, as on the signup page,
and are carried over when an action reloads the page.
"""
from datetime import datetime, timedelta, timezone

import pytest
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import Select
from sqlalchemy import select

from api.models import (
    CalendarEnrichment,
    Enrichment,
    EnrichmentFragmentType,
    EnrichmentType,
    RowOrderEnrichment,
    TextEnrichment,
    VolunteerWindow,
    VolunteerWindowOffer,
)
from tests.api.conftest import at, field
from tests.signups import save_signup

CONFIGURE = "/admin/acme/spring-fair/configure"


@pytest.fixture
def admin(page, event, make_user, add_member):
    add_member(make_user("alice"), event.organization, is_admin=True)
    page.sign_in("alice")
    return page


def windows(db_ctx):
    db_ctx.expire_all()
    return [(w.start, w.end) for w in db_ctx.scalars(select(VolunteerWindow).order_by(VolunteerWindow.start))]


def sign_up(api, email, window_ids=(), option_ids=()):
    assert save_signup(api, email, {
        "window_ids": [str(i) for i in window_ids], "enrichment_ids": [str(i) for i in option_ids]}
    ).status_code in (200, 201)


def message_dialog(page):
    page.wait(lambda: page.dialog_open("#values-error-dialog"), "the message dialog")
    return page.find("#values-error-summary").text, page.texts("#values-error-list li")


def error_dialog(page):
    page.wait(lambda: page.dialog_open("#form-error-dialog"), "the error dialog")
    return page.find("#form-error-message").text


# ---------------------------------------------------------------- windows


def test_windows_listed_in_local_time_by_day(admin, event, make_window, db_ctx):
    db_ctx.add_all([VolunteerWindow(event=event, start=at(2, 3), end=at(2, 5)),     # Nov 1, 10pm NY
                    VolunteerWindow(event=event, start=at(2, 14), end=at(2, 17))])
    db_ctx.commit()
    admin.open(CONFIGURE)
    assert admin.texts(".window-list > li.day-heading") == ["Sunday, November 1, 2026", "Monday, November 2, 2026"]
    assert admin.texts(".window-time") == ["10:00 PM – Nov 2, 12:00 AM", "9:00 AM – 12:00 PM"]


def test_add_window_converts_local_times_to_utc(admin, db_ctx):
    admin.open(CONFIGURE)
    admin.fill("#window-start", "2026-11-01 09:00")
    admin.fill("#window-end", "2026-11-01T12:30")
    admin.click("#windows .add-button")
    admin.wait_for_text(".notice", "Added the window.")
    assert windows(db_ctx) == [(at(1, 14), at(1, 17).replace(minute=30))]


@pytest.mark.parametrize("text", ["tomorrow 9am", "2026-02-31 09:00", "2026-11-01 25:00", "2026-11-01"])
def test_add_window_refuses_unreadable_times(admin, db_ctx, text):
    admin.open(CONFIGURE)
    admin.fill("#window-start", text)
    admin.fill("#window-end", "2026-11-01 12:00")
    admin.click("#windows .add-button")
    message = admin.js("return document.getElementById('window-start').validationMessage")
    assert message == "Use YYYY-MM-DD HH:MM, e.g. 2026-10-04 09:00"
    assert windows(db_ctx) == []


def test_date_picker(admin):
    admin.open(CONFIGURE)
    admin.fill("#window-start", "2026-11-20 08:15")
    admin.click('.pick-when[data-for="window-start"]')
    assert admin.dialog_open("#when-dialog")
    assert admin.find("#cal-month").text == "November 2026"
    assert admin.find('.cal-day[aria-pressed="true"]').text == "20"
    assert admin.find("#cal-time").get_attribute("value") == "08:15"
    assert admin.texts("#cal-weekdays th") == ["S", "M", "T", "W", "T", "F", "S"]
    admin.click("#cal-next")
    assert admin.find("#cal-month").text == "December 2026"
    admin.find('.cal-day[aria-label="Thursday, December 3, 2026"]').click()
    admin.js("document.getElementById('cal-time').value = '13:30'")
    admin.click("#when-ok")
    assert not admin.dialog_open("#when-dialog")
    assert admin.find("#window-start").get_attribute("value") == "2026-12-03 13:30"
    assert admin.find("#window-start-iso").get_attribute("value") == "2026-12-03T18:30:00.000Z"
    assert admin.js("return document.activeElement.id") == "window-start"


def test_date_picker_cancel(admin):
    admin.open(CONFIGURE)
    admin.fill("#window-start", "2026-11-20 08:15")
    admin.click('.pick-when[data-for="window-start"]')
    admin.click("#cal-prev")
    admin.find(".cal-day").click()
    admin.click("#when-cancel")
    assert admin.find("#window-start").get_attribute("value") == "2026-11-20 08:15"


# ---------------------------------------------------------------- the delete dialog


def test_window_without_offers_deletes_directly(admin, event, make_window, db_ctx):
    make_window(event)
    admin.open(CONFIGURE)
    admin.click(".window-row button.danger")
    admin.wait_for_text(".notice", "Deleted the window.")
    assert windows(db_ctx) == []


@pytest.fixture
def two_windows(event, make_window, api):
    first, second = make_window(event, day=1), make_window(event, day=2)
    sign_up(api, "a@example.com", [first.id])
    return first, second


def test_delete_dialog_offers_the_other_windows(admin, two_windows):
    admin.open(CONFIGURE)
    admin.find_all(".window-row button.danger")[0].click()
    assert admin.dialog_open("#delete-dialog")
    assert admin.find("#delete-dialog-title").text == "Delete this window?"
    assert admin.find("#delete-dialog-message").text == "1 volunteer has already offered their time in this window."
    assert admin.find("#delete-dialog-target-label").text == "Move their offers to"
    assert [o.text for o in Select(admin.find("#delete-dialog-target")).options] == [
        "Monday, November 2, 2026, 4:00 AM – 7:00 AM"]
    assert admin.find("#delete-dialog-cascade").text == "Delete window and their offers"
    admin.click("#delete-dialog-cancel")
    assert not admin.dialog_open("#delete-dialog")


def test_delete_dialog_move(admin, two_windows, db_ctx):
    first, second = two_windows
    admin.open(CONFIGURE)
    admin.find_all(".window-row button.danger")[0].click()
    admin.click("#delete-dialog-move")
    admin.wait_for_text(".notice", "Deleted the window and moved 1 offer(s).")
    db_ctx.expire_all()
    assert [wo.volunteer_window_id for wo in db_ctx.scalars(select(VolunteerWindowOffer))] == [second.id]


def test_delete_dialog_cascade(admin, two_windows, db_ctx):
    admin.open(CONFIGURE)
    admin.find_all(".window-row button.danger")[0].click()
    admin.click("#delete-dialog-cascade")
    admin.wait_for_text(".notice", "Deleted the window.")
    db_ctx.expire_all()
    assert db_ctx.scalars(select(VolunteerWindowOffer)).all() == []


def test_delete_dialog_with_nowhere_to_move(admin, event, make_window, api):
    only = make_window(event)
    sign_up(api, "a@example.com", [only.id])
    admin.open(CONFIGURE)
    admin.click(".window-row button.danger")
    assert [o.text for o in Select(admin.find("#delete-dialog-target")).options] == ["(nothing else to move them to)"]
    assert not admin.find("#delete-dialog-move").is_enabled()


# ---------------------------------------------------------------- enrichments


@pytest.fixture
def slots(event, make_type, make_option, api):
    """"Slots" with a Label (text) and When (calendar) field and two rows; a volunteer chose the first."""
    etype = make_type(event, name="Slots", fields=(("Label", "text", False), ("When", "calendar", False)))
    early = make_option(etype, {"Label": "Early", "When": (at(1, 13), at(1, 14))})
    late = make_option(etype, {"Label": "Late"})
    sign_up(api, "a@example.com", option_ids=[early.id])
    return etype, early, late


def block(page, etype):
    return page.find(f"#type-{etype.id}")


def row_number(row, *rows):
    """The row's number as the page shows it, given the rows in their order."""
    return [r.id for r in rows].index(row.id) + 1


def delete_row_button(page, row):
    return page.find(f'button[form="delete-row-{row.id}"]')


def is_open(page, etype):
    return block(page, etype).find_element("css selector", ".etype-body").is_displayed()


def test_types_expand_and_stay_expanded(admin, slots):
    etype, _, _ = slots
    admin.open(CONFIGURE)
    assert not is_open(admin, etype)
    block(admin, etype).find_element("css selector", ".twisty").click()
    assert is_open(admin, etype)
    assert block(admin, etype).find_element("css selector", ".reload-type").is_displayed()
    admin.open(CONFIGURE)  # remembered for the browser session
    assert is_open(admin, etype)
    block(admin, etype).find_element("css selector", ".twisty").click()
    admin.open(CONFIGURE)
    assert not is_open(admin, etype)


def test_calendar_cells_show_local_times(admin, slots):
    etype, early, _ = slots
    admin.open(f"{CONFIGURE}?open={etype.id}")
    when = field(etype, "When")
    assert admin.find(f"#c-{early.id}-{when.id}-start-text").get_attribute("value") == "2026-11-01 08:00"
    assert admin.find(f"#c-{early.id}-{when.id}-end-text").get_attribute("value") == "2026-11-01 09:00"


def test_add_type_opens_it(admin, db_ctx):
    admin.open(CONFIGURE)
    admin.fill("#new-type-name", "Shirts")
    Select(admin.find("#new-type-interaction")).select_by_visible_text("select")
    admin.click(".add-type .add-button")
    admin.wait_for_text(".notice", "Added Shirts.")
    db_ctx.expire_all()
    etype = db_ctx.scalar(select(EnrichmentType))
    assert is_open(admin, etype)


def test_add_field_dialog(admin, slots, db_ctx):
    etype, _, _ = slots
    admin.open(f"{CONFIGURE}?open={etype.id}")
    block(admin, etype).find_element("css selector", ".open-add-field").click()
    assert admin.find("#add-field-title").text == "Add field to Slots"
    assert admin.js("return document.activeElement.id") == "add-field-name"
    admin.fill("#add-field-name", "Notes")
    admin.find("#add-field-name").submit()
    admin.wait_for_text(".notice", "Added the field Notes.")
    db_ctx.expire_all()
    assert "Notes" in db_ctx.scalars(select(EnrichmentFragmentType.name)).all()


def test_interaction_change_refused_shows_why(admin, slots, api):
    etype, early, late = slots
    sign_up(api, "b@example.com", option_ids=[early.id, late.id])
    admin.open(CONFIGURE)
    Select(admin.find(f'#type-{etype.id} select[name="volunteer_interaction"]')).select_by_visible_text("select")
    block(admin, etype).find_element("css selector", ".inline-form button").click()
    assert error_dialog(admin).startswith("1 volunteer(s) chose more than one option of this type")


def test_hide_a_field(admin, slots, db_ctx):
    etype, _, _ = slots
    admin.open(f"{CONFIGURE}?open={etype.id}")
    block(admin, etype).find_element("css selector", "button.toggle").click()
    admin.wait_for_text(".notice", "Label is now hidden from volunteers.")
    assert block(admin, etype).find_element("css selector", "button.toggle").text == "Hidden"


@pytest.mark.parametrize("kind, css, title, message, reassign", [
    ("row", None, "Delete this row?", "1 volunteer has already chosen this option.", ["Late"]),
    ("type", ".etype-header button.danger", "Delete Slots?",
     "1 volunteer choice uses this enrichment. Deleting it removes them, along with all its fields and rows.", None),
    ("field", "th button.col-delete", "Delete the Label column?",
     "2 rows have values in this column. Deleting it removes those values; volunteers' choices aren't affected.", None),
])
def test_delete_dialog_for_enrichments(admin, slots, kind, css, title, message, reassign):
    etype, early, _ = slots
    admin.open(f"{CONFIGURE}?open={etype.id}")
    if css is None:
        delete_row_button(admin, early).click()
    else:
        block(admin, etype).find_elements("css selector", css)[0].click()
    assert admin.find("#delete-dialog-title").text == title
    assert admin.find("#delete-dialog-message").text == message
    reassign_area = admin.find("#delete-dialog-reassign")
    if reassign is None:
        assert not reassign_area.is_displayed()
    else:
        assert [o.text for o in Select(admin.find("#delete-dialog-target")).options] == reassign


def test_row_reassign_labels_include_times(admin, slots, make_option):
    etype, early, late = slots
    make_option(etype, {"When": (at(2, 13), at(2, 15))})
    admin.open(f"{CONFIGURE}?open={etype.id}")
    delete_row_button(admin, early).click()
    assert sorted(o.text for o in Select(admin.find("#delete-dialog-target")).options) == [
        "Late", "Nov 2, 8:00 AM – 10:00 AM"]


# ---------------------------------------------------------------- saving values


def cell(page, row, fld, part=None):
    if part is None:
        return page.find(f'input[name="t|{row.id}|{fld.id}"]')
    return page.find(f"#c-{row.id}-{fld.id}-{part}-text")


def update_values(page, etype):
    block(page, etype).find_element("css selector", ".etype-actions .primary").click()


def test_values_save_and_reload(admin, slots, db_ctx):
    etype, early, late = slots
    label, when = field(etype, "Label"), field(etype, "When")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    cell(admin, late, label).clear()
    cell(admin, late, label).send_keys("Evening")
    admin.fill(f"#c-{late.id}-{when.id}-start-text", "2026-11-01 18:00")
    admin.fill(f"#c-{late.id}-{when.id}-end-text", "2026-11-01 20:00")
    update_values(admin, etype)
    admin.wait_for_text(".notice", "Saved the values.")
    assert admin.path == f"{CONFIGURE}?open={etype.id}#type-{etype.id}"
    assert is_open(admin, etype)
    db_ctx.expire_all()
    assert db_ctx.scalar(select(TextEnrichment.value).filter_by(enrichment_id=late.id)) == "Evening"
    saved = db_ctx.scalar(select(CalendarEnrichment).filter_by(enrichment_id=late.id))
    assert (saved.start, saved.end) == (at(1, 23), at(2, 1))


def test_unreadable_time_is_caught_before_sending(admin, slots, db_ctx):
    etype, early, late = slots
    when = field(etype, "When")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    admin.fill(f"#c-{late.id}-{when.id}-start-text", "soon")
    update_values(admin, etype)
    summary, items = message_dialog(admin)
    assert summary == "Some values need fixing before they can be saved."
    n = row_number(late, early, late)
    assert items == [f"Row {n}, When: start isn't a date and time (use YYYY-MM-DD HH:MM)"]
    bad = cell(admin, late, when, "start")
    assert bad.get_attribute("aria-invalid") == "true"
    admin.click("#values-error-ok")
    # Focus moves on the dialog's (asynchronous) close event.
    admin.wait(lambda: admin.js("return document.activeElement.id") == bad.get_attribute("id"), "focus on the bad cell")


def test_server_problems_are_listed_and_edits_kept(admin, slots, db_ctx):
    etype, early, late = slots
    label, when = field(etype, "Label"), field(etype, "When")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    cell(admin, early, label).clear()
    cell(admin, early, label).send_keys("Dawn")
    admin.fill(f"#c-{late.id}-{when.id}-start-text", "2026-11-01 20:00")
    admin.fill(f"#c-{late.id}-{when.id}-end-text", "2026-11-01 18:00")
    update_values(admin, etype)
    summary, items = message_dialog(admin)
    assert summary == "1 value needs fixing; nothing was saved"
    assert items == [f"Row {row_number(late, early, late)}, When: start must not be after end"]
    assert cell(admin, late, when, "start").get_attribute("aria-invalid") == "true"
    assert cell(admin, early, label).get_attribute("value") == "Dawn"  # still there
    db_ctx.expire_all()
    assert db_ctx.scalar(select(TextEnrichment.value).filter_by(enrichment_id=early.id)) == "Early"


def test_values_save_with_the_server_unreachable(admin, slots):
    etype, _, _ = slots
    admin.open(f"{CONFIGURE}?open={etype.id}")
    admin.js("window.fetch = () => Promise.reject(new TypeError('Failed to fetch'))")
    update_values(admin, etype)
    summary, _ = message_dialog(admin)
    assert summary.startswith("The values couldn't be saved: the server didn't respond as expected.")


# ---------------------------------------------------------------- reload details


def test_reload_details_discards_edits_and_shows_the_latest(admin, slots, db_ctx):
    etype, early, late = slots
    label = field(etype, "Label")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    cell(admin, early, label).clear()
    cell(admin, early, label).send_keys("Unsaved")
    # Someone else changes the row meanwhile.
    db_ctx.scalar(select(TextEnrichment).filter_by(enrichment_id=late.id)).value = "Changed elsewhere"
    db_ctx.commit()
    block(admin, etype).find_element("css selector", ".reload-type").click()
    admin.wait(lambda: cell(admin, late, label).get_attribute("value") == "Changed elsewhere", "fresh values")
    assert cell(admin, early, label).get_attribute("value") == "Early"
    assert is_open(admin, etype)
    # The new block works like the old one: its delete dialog knows the new label.
    delete_row_button(admin, early).click()
    assert [o.text for o in Select(admin.find("#delete-dialog-target")).options] == ["Changed elsewhere"]


def test_reload_details_of_a_deleted_type(admin, slots, api, event, make_user, add_member, auth):
    etype, _, _ = slots
    admin.open(f"{CONFIGURE}?open={etype.id}")
    other = make_user("other")
    add_member(other, event.organization, is_admin=True)
    assert api.delete(f"/api/admin/event-config/acme/spring-fair/enrichment-types/{etype.id}",
                      json={"cascade": True}, headers=auth(other)).status_code == 200
    block(admin, etype).find_element("css selector", ".reload-type").click()
    summary, _ = message_dialog(admin)
    assert summary == "It was deleted since this page was loaded."
    assert admin.find_all(f"#type-{etype.id}") == []


# ---------------------------------------------------------------- unsaved changes


def changes(page, control):
    """(is the control marked, the lines of the note under it)"""
    return tuple(page.js("""
        const control = arguments[0];
        const note = document.getElementById(control.getAttribute('aria-describedby'));
        const shown = note && note.getClientRects().length;
        return [control.classList.contains('unsaved'), shown ? Array.from(note.children, (line) =>
            getComputedStyle(line, '::before').content.slice(1, -1) + ' ' + line.textContent) : []];
    """, control))


UNCHANGED = (False, [])


def added(text):
    return f"+ Will add {text}"


def removed(text):
    return f"\u2212 Will remove {text}"


def retype(element, text):
    element.clear()
    element.send_keys(text)


def interaction(page, etype):
    return page.find(f'#type-{etype.id} select[name="volunteer_interaction"]')


def unsaved_summary(page, etype):
    return page.visible_texts(f"#type-{etype.id} .unsaved-summary")


def test_nothing_is_marked_until_edited(admin, slots):
    etype, _, _ = slots
    admin.open(f"{CONFIGURE}?open={etype.id}")
    assert admin.find_all(".change-note")  # bound, so this can't pass vacuously
    assert admin.find_all(".unsaved:not([hidden])") == []
    assert admin.visible_texts(".change-note") == []


@pytest.mark.parametrize("which, typed, expected", [
    ("early", "Dawn", (True, [removed("Early"), added("Dawn")])),
    ("early", "", (True, [removed("Early")])),
    ("early", "early", (True, [removed("Early"), added("early")])),
    ("empty", "Noon", (True, [added("Noon")])),
    ("early", "  Early ", UNCHANGED),  # the server trims
    ("empty", "   ", UNCHANGED),
])
def test_text_edit_is_marked(admin, slots, make_option, which, typed, expected):
    etype, early, _ = slots
    row = early if which == "early" else make_option(etype, {})
    admin.open(f"{CONFIGURE}?open={etype.id}")
    control = cell(admin, row, field(etype, "Label"))
    control.send_keys("x")
    assert changes(admin, control)[0]
    retype(control, typed)
    assert changes(admin, control) == expected


@pytest.mark.parametrize("which, typed, expected", [
    ("early", "2026-11-01 07:30", (True, [removed("2026-11-01 08:00"), added("2026-11-01 07:30")])),
    ("early", "", (True, [removed("2026-11-01 08:00")])),
    ("early", "soon", (True, [removed("2026-11-01 08:00"), added("soon")])),
    ("early", "2026-11-01 08:00:30", (True, [removed("2026-11-01 08:00"), added("2026-11-01 08:00:30")])),
    ("late", "2026-11-02 10:00", (True, [added("2026-11-02 10:00")])),
    ("early", "2026-11-01 8:00", UNCHANGED),  # the same time, typed differently
    ("early", "2026-11-01T08:00", UNCHANGED),
])
def test_time_edit_is_marked(admin, slots, which, typed, expected):
    etype, early, late = slots
    row, when = (early if which == "early" else late), field(etype, "When")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    control = cell(admin, row, when, "start")
    control.send_keys("x")
    assert changes(admin, control)[0]
    retype(control, typed)
    assert changes(admin, control) == expected
    assert changes(admin, cell(admin, row, when, "end")) == UNCHANGED


def test_picked_time_is_marked(admin, slots):
    etype, early, _ = slots
    when = field(etype, "When")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    button = f'.pick-when[data-for="c-{early.id}-{when.id}-end-text"]'
    admin.click(button)
    admin.js("document.getElementById('cal-time').value = '10:45'")
    admin.click("#when-ok")
    control = cell(admin, early, when, "end")
    assert changes(admin, control) == (True, [removed("2026-11-01 09:00"), added("2026-11-01 10:45")])
    admin.click(button)
    admin.js("document.getElementById('cal-time').value = '09:00'")
    admin.click("#when-ok")
    assert changes(admin, control) == UNCHANGED


def test_interaction_edit_is_marked(admin, slots):
    etype, _, _ = slots
    admin.open(CONFIGURE)  # collapsed: the select is in the header
    select_box = interaction(admin, etype)
    Select(select_box).select_by_visible_text("select")
    assert changes(admin, select_box) == (True, [removed("multiselect"), added("select")])
    assert unsaved_summary(admin, etype) == []  # it shows for itself
    Select(select_box).select_by_visible_text("multiselect")
    assert changes(admin, select_box) == UNCHANGED


def test_collapsed_type_says_it_has_unsaved_values(admin, slots):
    etype, early, _ = slots
    admin.open(f"{CONFIGURE}?open={etype.id}")
    twisty = block(admin, etype).find_element("css selector", ".twisty")
    control = cell(admin, early, field(etype, "Label"))
    retype(control, "Dawn")
    assert unsaved_summary(admin, etype) == []  # the cell shows it
    twisty.click()
    assert unsaved_summary(admin, etype) == ["Unsaved changes"]
    twisty.click()
    retype(control, "Early")
    twisty.click()
    assert unsaved_summary(admin, etype) == []


def test_unsaved_marks_look_like_the_signup_page(admin, slots):
    etype, early, _ = slots
    admin.open(f"{CONFIGURE}?open={etype.id}")
    control = cell(admin, early, field(etype, "Label"))
    look = "const s = getComputedStyle(arguments[0]); return [s.backgroundColor, s.boxShadow]"
    before = admin.js(look, control)
    retype(control, "Dawn")
    background, bar = admin.js(look, control)
    assert background != before[0]
    assert "inset" in bar
    assert admin.js("return Array.from(document.querySelectorAll('.change-note:not([hidden]) > span'),"
                    " (line) => getComputedStyle(line).textDecorationLine)") == ["line-through", "none"]


def test_unsaved_note_does_not_widen_its_column(admin, slots):
    etype, early, _ = slots
    admin.open(f"{CONFIGURE}?open={etype.id}")
    control = cell(admin, early, field(etype, "Label"))
    width = "return arguments[0].closest('td').getBoundingClientRect().width"
    before = admin.js(width, control)
    retype(control, "A much longer label than the one that was saved before " * 2)
    assert changes(admin, control)[0]
    assert admin.js(width, control) == pytest.approx(before, abs=1)


def test_failed_save_keeps_the_marks(admin, slots):
    etype, early, late = slots
    label, when = field(etype, "Label"), field(etype, "When")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    retype(cell(admin, early, label), "Dawn")
    retype(cell(admin, late, when, "start"), "2026-11-01 20:00")  # no end
    update_values(admin, etype)
    message_dialog(admin)
    assert changes(admin, cell(admin, early, label))[0]
    assert changes(admin, cell(admin, late, when, "start"))[0]


def test_refused_interaction_keeps_the_mark(admin, slots, api):
    etype, early, late = slots
    sign_up(api, "b@example.com", option_ids=[early.id, late.id])
    admin.open(CONFIGURE)
    Select(interaction(admin, etype)).select_by_visible_text("select")
    block(admin, etype).find_element("css selector", ".inline-form button").click()
    error_dialog(admin)
    assert changes(admin, interaction(admin, etype))[0]


def test_saving_clears_the_marks(admin, slots):
    etype, early, _ = slots
    label = field(etype, "Label")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    retype(cell(admin, early, label), "Dawn")
    assert changes(admin, cell(admin, early, label))[0]
    update_values(admin, etype)
    admin.wait_for_text(".notice", "Saved the values.")
    assert changes(admin, cell(admin, early, label)) == UNCHANGED


def test_reload_details_clears_the_marks_and_keeps_marking(admin, slots):
    etype, early, _ = slots
    label = field(etype, "Label")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    old = cell(admin, early, label)
    retype(old, "Dawn")
    assert changes(admin, old)[0]
    block(admin, etype).find_element("css selector", ".reload-type").click()
    admin.wait(lambda: not admin.js("return document.activeElement.disabled") and
               admin.js("return document.activeElement.classList.contains('reload-type')") and
               cell(admin, early, label).get_attribute("value") == "Early", "the fresh block")
    assert changes(admin, cell(admin, early, label)) == UNCHANGED
    retype(cell(admin, early, label), "Noon")
    assert changes(admin, cell(admin, early, label)) == (True, [removed("Early"), added("Noon")])


def test_marks_match_the_fields_after_going_back(admin, slots):
    etype, early, _ = slots
    label = field(etype, "Label")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    retype(cell(admin, early, label), "Dawn")
    assert changes(admin, cell(admin, early, label))[0]
    admin.open("/admin")
    admin.driver.back()
    admin.wait(lambda: admin.find_all(".values-table"), "the configure page again")
    # Whether the browser puts the edit back is up to it; the mark has to agree.
    control = cell(admin, early, label)
    admin.wait(lambda: changes(admin, control)[0] == (control.get_attribute("value") != "Early"), "marks in step")


def test_new_item_forms_are_not_marked(admin, slots):
    admin.open(CONFIGURE)
    assert admin.find_all(".change-note")  # bound, so this can't pass vacuously
    admin.fill("#new-type-name", "Shirts")
    Select(admin.find("#new-type-interaction")).select_by_visible_text("select")
    admin.fill("#window-start", "2026-11-20 08:15")
    admin.click('.pick-when[data-for="window-start"]')
    admin.click("#when-ok")
    assert admin.find_all(".unsaved:not([hidden])") == []


# ---------------------------------------------------------------- edits outlive immediate actions


SLOW_FETCH = """
    const real = window.fetch;
    window.fetch = (...args) => new Promise((done) => setTimeout(done, arguments[0])).then(() => real(...args));
"""
FAILING_FETCH = """
    window.fetch = () => new Promise((_, fail) =>
        setTimeout(() => fail(new TypeError('Failed to fetch')), arguments[0]));
"""


def reloading(page, act):
    """Do act() and wait for the page that it loads."""
    page.js("window.leaving = true")
    act()

    def loaded():
        try:
            return page.js("return !window.leaving && document.readyState === 'complete'")
        except WebDriverException:  # between the two pages
            return False

    page.wait(loaded, "the page to load again")


def press(page, etype, css):
    block(page, etype).find_element("css selector", css).click()


def add_row(page, etype):
    press(page, etype, ".etype-actions button:not(.primary)")


@pytest.fixture
def other(slots, event, make_type, make_option):
    etype = make_type(event, name="Zed", fields=(("Title", "text", False),))
    return etype, make_option(etype, {"Title": "z"})


@pytest.fixture
def edited(admin, slots, other, event, make_window):
    """Both types open, with each kind of edit made to Slots."""
    etype, early, _ = slots
    make_window(event)
    admin.open(f"{CONFIGURE}?open={etype.id}&open={other[0].id}")
    retype(cell(admin, early, field(etype, "Label")), "Dawn")
    retype(cell(admin, early, field(etype, "When"), "start"), "2026-11-01 07:00")
    Select(interaction(admin, etype)).select_by_visible_text("select")
    return etype, early


def add_window(page):
    page.fill("#window-start", "2026-11-03 09:00")
    page.fill("#window-end", "2026-11-03 10:00")
    page.click("#windows .add-button")


def add_type(page):
    page.fill("#new-type-name", "Shirts")
    page.click(".add-type .add-button")


def add_field(page, etype):
    press(page, etype, ".open-add-field")
    page.fill("#add-field-name", "Notes")
    page.find("#add-field-name").submit()


def delete_column(page, etype):
    press(page, etype, "th button.col-delete")
    page.click("#delete-dialog-cascade")


ACTIONS = {
    "add row, same type": lambda page, mine, zed, late: add_row(page, mine),
    "add row, other type": lambda page, mine, zed, late: add_row(page, zed),
    "hide field": lambda page, mine, zed, late: press(page, mine, "button.toggle"),
    "add field": lambda page, mine, zed, late: add_field(page, mine),
    "delete row": lambda page, mine, zed, late: delete_row_button(page, late).click(),
    "delete column": lambda page, mine, zed, late: delete_column(page, zed),
    "delete type": lambda page, mine, zed, late: press(page, zed, ".etype-header button.danger"),
    "add window": lambda page, mine, zed, late: add_window(page),
    "delete window": lambda page, mine, zed, late: page.click(".window-row button.danger"),
    "add type": lambda page, mine, zed, late: add_type(page),
    "update values, other type": lambda page, mine, zed, late: update_values(page, zed),
    "update interaction, other type": lambda page, mine, zed, late: press(page, zed, ".inline-form button"),
    "organization picker": lambda page, mine, zed, late: page.js(
        "document.querySelector('.org-picker select').dispatchEvent(new Event('change'))"),
}


@pytest.mark.parametrize("action", ACTIONS)
def test_edits_outlive_an_immediate_action(admin, slots, other, edited, action):
    etype, early = edited
    late = slots[2]
    reloading(admin, lambda: ACTIONS[action](admin, etype, other[0], late))
    assert changes(admin, cell(admin, early, field(etype, "Label"))) == (True, [removed("Early"), added("Dawn")])
    assert changes(admin, cell(admin, early, field(etype, "When"), "start")) == (
        True, [removed("2026-11-01 08:00"), added("2026-11-01 07:00")])
    assert changes(admin, interaction(admin, etype)) == (True, [removed("multiselect"), added("select")])
    assert not admin.dialog_open("#values-error-dialog")


def test_carried_edits_save(admin, edited, db_ctx):
    etype, early = edited
    reloading(admin, lambda: add_row(admin, etype))
    reloading(admin, lambda: update_values(admin, etype))
    db_ctx.expire_all()
    assert db_ctx.scalar(select(TextEnrichment.value).filter_by(enrichment_id=early.id)) == "Dawn"
    assert db_ctx.scalar(select(CalendarEnrichment.start).filter_by(enrichment_id=early.id)) == at(1, 12)
    assert changes(admin, cell(admin, early, field(etype, "Label"))) == UNCHANGED
    assert changes(admin, interaction(admin, etype))[0]  # has its own Update


def test_interaction_update_keeps_value_edits(admin, edited):
    etype, early = edited
    reloading(admin, lambda: press(admin, etype, ".inline-form button"))
    assert changes(admin, interaction(admin, etype)) == UNCHANGED
    assert changes(admin, cell(admin, early, field(etype, "Label")))[0]


def test_filling_in_row_after_row(admin, slots, db_ctx):
    etype, early, late = slots
    label = field(etype, "Label")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    retype(cell(admin, early, label), "One")
    reloading(admin, lambda: add_row(admin, etype))
    retype(cell(admin, late, label), "Two")
    reloading(admin, lambda: add_row(admin, etype))
    reloading(admin, lambda: update_values(admin, etype))
    db_ctx.expire_all()
    assert sorted(db_ctx.scalars(select(TextEnrichment.value))) == ["One", "Two"]


def test_carried_edit_in_a_collapsed_type_is_announced(admin, edited):
    etype, _ = edited
    press(admin, etype, ".twisty")
    reloading(admin, lambda: admin.click(".window-row button.danger"))
    assert not is_open(admin, etype)
    assert unsaved_summary(admin, etype) == ["Unsaved changes"]


def test_unreadable_time_is_carried(admin, slots):
    etype, early, _ = slots
    when = field(etype, "When")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    retype(cell(admin, early, when, "start"), "soon")
    retype(cell(admin, early, when, "end"), "")
    reloading(admin, lambda: add_row(admin, etype))
    assert changes(admin, cell(admin, early, when, "start")) == (True, [removed("2026-11-01 08:00"), added("soon")])
    assert changes(admin, cell(admin, early, when, "end")) == (True, [removed("2026-11-01 09:00")])


def test_typing_while_an_action_runs_is_carried(admin, slots):
    etype, early, _ = slots
    label = field(etype, "Label")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    admin.js(SLOW_FETCH, 700)

    def act():
        add_row(admin, etype)
        retype(cell(admin, early, label), "Typed meanwhile")

    reloading(admin, act)
    assert cell(admin, early, label).get_attribute("value") == "Typed meanwhile"


@pytest.mark.parametrize("sent, then", [("select", "multiselect"), ("multiselect", "select")])
def test_interaction_changed_again_while_updating(admin, slots, sent, then):
    etype, _, _ = slots
    admin.open(CONFIGURE)
    Select(interaction(admin, etype)).select_by_visible_text(sent)
    admin.js(SLOW_FETCH, 700)

    def act():
        press(admin, etype, ".inline-form button")
        Select(interaction(admin, etype)).select_by_visible_text(then)

    reloading(admin, act)
    assert changes(admin, interaction(admin, etype)) == (True, [removed(sent), added(then)])
    assert not admin.dialog_open("#values-error-dialog")


def test_deleting_an_edited_row_drops_its_edit_quietly(admin, slots):
    etype, early, late = slots
    label = field(etype, "Label")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    retype(cell(admin, early, label), "Dawn")
    retype(cell(admin, late, label), "Dusk")
    reloading(admin, lambda: delete_row_button(admin, late).click())
    assert changes(admin, cell(admin, early, label))[0]
    assert not admin.dialog_open("#values-error-dialog")


def test_edit_gives_way_to_a_change_made_elsewhere(admin, slots, db_ctx):
    etype, early, late = slots
    label = field(etype, "Label")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    retype(cell(admin, early, label), "Mine")
    retype(cell(admin, late, label), "Dusk")
    db_ctx.scalar(select(TextEnrichment).filter_by(enrichment_id=early.id)).value = "Theirs"
    db_ctx.commit()
    reloading(admin, lambda: add_row(admin, etype))
    summary, items = message_dialog(admin)
    assert summary.startswith("These were changed or deleted by someone else")
    assert len(items) == 1
    assert items[0].startswith("Slots \u203a Early")
    assert items[0].endswith("Label: you entered \u201cMine\u201d; it's now \u201cTheirs\u201d")
    assert not admin.find("#values-error-hint").is_displayed()
    assert cell(admin, early, label).get_attribute("value") == "Theirs"
    assert changes(admin, cell(admin, early, label)) == UNCHANGED
    assert changes(admin, cell(admin, late, label))[0]  # the rest are still carried


def test_time_edit_gives_way_to_a_change_made_elsewhere(admin, slots, db_ctx):
    etype, early, _ = slots
    when = field(etype, "When")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    retype(cell(admin, early, when, "start"), "2026-11-01 07:00")
    db_ctx.scalar(select(CalendarEnrichment).filter_by(enrichment_id=early.id)).start = at(1, 11)
    db_ctx.commit()
    reloading(admin, lambda: add_row(admin, etype))
    _, items = message_dialog(admin)
    assert items[0].endswith(
        "When start: you entered \u201c2026-11-01 07:00\u201d; it's now \u201c2026-11-01 06:00\u201d")
    assert cell(admin, early, when, "start").get_attribute("value") == "2026-11-01 06:00"


def test_same_change_made_elsewhere_is_no_conflict(admin, slots, db_ctx):
    etype, early, _ = slots
    label = field(etype, "Label")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    retype(cell(admin, early, label), "Dawn")
    db_ctx.scalar(select(TextEnrichment).filter_by(enrichment_id=early.id)).value = "Dawn"
    db_ctx.commit()
    reloading(admin, lambda: add_row(admin, etype))
    assert changes(admin, cell(admin, early, label)) == UNCHANGED
    assert not admin.dialog_open("#values-error-dialog")


def test_edit_to_something_deleted_elsewhere_is_reported(admin, slots, api, event, make_user, add_member, auth):
    etype, early, late = slots
    admin.open(f"{CONFIGURE}?open={etype.id}")
    retype(cell(admin, late, field(etype, "Label")), "Dusk")
    someone = make_user("other")
    add_member(someone, event.organization, is_admin=True)
    assert api.delete(f"/api/admin/event-config/acme/spring-fair/enrichments/{late.id}",
                      json={}, headers=auth(someone)).status_code == 200
    reloading(admin, lambda: add_row(admin, etype))
    assert message_dialog(admin)[1] == [
        "Slots \u203a Late \u203a Label: you entered \u201cDusk\u201d; it was deleted"]


def test_failed_delete_keeps_edits_for_the_next_visit(admin, slots, api, event, make_user, add_member, auth):
    etype, early, late = slots
    label = field(etype, "Label")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    retype(cell(admin, early, label), "Dawn")
    someone = make_user("other")
    add_member(someone, event.organization, is_admin=True)
    assert api.delete(f"/api/admin/event-config/acme/spring-fair/enrichments/{late.id}",
                      json={}, headers=auth(someone)).status_code == 200
    reloading(admin, lambda: delete_row_button(admin, late).click())  # an error page
    admin.open(f"{CONFIGURE}?open={etype.id}")
    assert changes(admin, cell(admin, early, label))[0]


@pytest.mark.parametrize("button", [".etype-actions .primary", ".inline-form button"])
def test_session_ending_during_a_save_keeps_the_edits(admin, edited, button):
    etype, early = edited
    # What the server answers when the API rejects the token part way through: nothing was saved.
    admin.js("window.fetch = () => Promise.resolve(new Response(JSON.stringify({ok: true, reload: '/admin'})))")
    reloading(admin, lambda: press(admin, etype, button))
    admin.open(f"{CONFIGURE}?open={etype.id}")
    assert changes(admin, cell(admin, early, field(etype, "Label")))[0]
    assert changes(admin, interaction(admin, etype))[0]


def test_creating_an_event_keeps_the_edits_for_coming_back(admin, edited):
    etype, early = edited

    def create():
        admin.click("#new-event-open")
        admin.fill("#new-event-name", "autumn-fair")
        admin.fill("#new-event-pretty-name", "Autumn Fair")
        admin.find("#new-event-name").submit()

    reloading(admin, create)
    admin.open(f"{CONFIGURE}?open={etype.id}")
    assert changes(admin, cell(admin, early, field(etype, "Label")))[0]


def test_new_item_drafts_are_carried(admin, slots):
    etype, _, _ = slots
    admin.open(f"{CONFIGURE}?open={etype.id}")
    admin.fill("#window-start", "2026-11-03 09:00")
    admin.fill("#new-type-name", "Shirts")
    Select(admin.find("#new-type-interaction")).select_by_visible_text("select")
    reloading(admin, lambda: add_row(admin, etype))
    assert admin.find("#window-start").get_attribute("value") == "2026-11-03 09:00"
    assert admin.find("#window-start-iso").get_attribute("value") == "2026-11-03T14:00:00.000Z"
    assert admin.find("#new-type-name").get_attribute("value") == "Shirts"
    assert admin.find("#new-type-interaction").get_attribute("value") == "select"
    assert admin.find_all(".unsaved:not([hidden])") == []


def test_submitted_drafts_are_not_carried(admin):
    admin.open(CONFIGURE)
    admin.fill("#new-type-name", "Shirts")
    reloading(admin, lambda: add_window(admin))
    assert admin.find("#window-start").get_attribute("value") == ""
    assert admin.find("#new-type-name").get_attribute("value") == "Shirts"
    Select(admin.find("#new-type-interaction")).select_by_visible_text("select")
    reloading(admin, lambda: admin.click(".add-type .add-button"))
    assert admin.find("#new-type-name").get_attribute("value") == ""
    assert admin.find("#new-type-interaction").get_attribute("value") == "multiselect"


def test_discarded_edits_stay_discarded(admin, slots):
    etype, early, late = slots
    label = field(etype, "Label")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    retype(cell(admin, late, label), "Dusk")
    retype(cell(admin, late, label), "Late")  # put back
    old = cell(admin, early, label)
    retype(old, "Dawn")
    press(admin, etype, ".reload-type")
    admin.wait(lambda: cell(admin, early, label).get_attribute("value") == "Early", "the fresh block")
    reloading(admin, lambda: add_row(admin, etype))
    assert changes(admin, cell(admin, early, label)) == UNCHANGED
    assert changes(admin, cell(admin, late, label)) == UNCHANGED


def test_edits_are_carried_only_by_actions_and_only_once(admin, slots):
    etype, early, _ = slots
    label = field(etype, "Label")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    retype(cell(admin, early, label), "Dawn")
    admin.driver.refresh()  # the user's own reload isn't an action
    assert changes(admin, cell(admin, early, label)) == UNCHANGED
    retype(cell(admin, early, label), "Dawn")
    reloading(admin, lambda: add_row(admin, etype))
    assert changes(admin, cell(admin, early, label))[0]
    admin.driver.refresh()
    assert changes(admin, cell(admin, early, label)) == UNCHANGED


def test_carried_edits_are_only_for_the_same_user(admin, edited, event, make_user, add_member):
    etype, early = edited
    admin.js("window.fetch = () => Promise.resolve(new Response(JSON.stringify({ok: true, reload: '/admin'})))")
    reloading(admin, lambda: update_values(admin, etype))
    add_member(make_user("bob"), event.organization, is_admin=True)
    reloading(admin, lambda: admin.click(".logout button"))
    admin.sign_in("bob")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    assert changes(admin, cell(admin, early, field(etype, "Label"))) == UNCHANGED


def test_actions_work_without_session_storage(admin, slots):
    etype, _, _ = slots
    admin.open(f"{CONFIGURE}?open={etype.id}")
    admin.js("Storage.prototype.setItem = () => { throw new Error('full') }")
    reloading(admin, lambda: add_row(admin, etype))
    admin.wait_for_text(".notice", "Added a row.")


# ---------------------------------------------------------------- locked while saving


def test_fields_are_locked_while_saving(admin, slots, other):
    etype, early, _ = slots
    zed, row = other
    admin.open(f"{CONFIGURE}?open={etype.id}&open={zed.id}")
    admin.js(SLOW_FETCH, 1200)

    def save():
        update_values(admin, etype)
        assert admin.js("""return Array.from(arguments[0].querySelectorAll(
            '.etype-body input:not([type=hidden]), .etype-body button, .reload-type'))
            .filter((e) => !e.disabled).map((e) => e.outerHTML)""", block(admin, etype)) == []
        assert block(admin, etype).find_element("css selector", ".twisty").is_enabled()
        retype(cell(admin, row, field(zed, "Title")), "Typed meanwhile")  # other types aren't

    reloading(admin, save)
    assert cell(admin, row, field(zed, "Title")).get_attribute("value") == "Typed meanwhile"
    assert cell(admin, early, field(etype, "Label")).is_enabled()


def test_failed_save_unlocks_and_restores_focus(admin, slots):
    etype, early, _ = slots
    admin.open(f"{CONFIGURE}?open={etype.id}")
    admin.js(FAILING_FETCH, 600)
    control = cell(admin, early, field(etype, "Label"))
    retype(control, "Dawn")
    control.send_keys("\ue007")  # Enter
    assert not control.is_enabled()
    message_dialog(admin)
    assert control.is_enabled()
    admin.click("#values-error-ok")
    admin.wait(lambda: admin.js("return document.activeElement === arguments[0]", control), "focus back in the cell")
    assert changes(admin, control)[0]


def test_locked_fields_are_still_sent(admin, slots, db_ctx):
    etype, early, _ = slots
    admin.open(f"{CONFIGURE}?open={etype.id}")
    admin.js(SLOW_FETCH, 600)
    control = cell(admin, early, field(etype, "Label"))
    retype(control, "Dawn")

    def save():
        update_values(admin, etype)
        assert not control.is_enabled()

    reloading(admin, save)
    db_ctx.expire_all()
    assert db_ctx.scalar(select(TextEnrichment.value).filter_by(enrichment_id=early.id)) == "Dawn"


def test_fields_are_locked_while_reloading_details(admin, slots, event, make_type):
    etype, early, _ = slots
    empty = make_type(event, name="Nothing yet")
    admin.open(f"{CONFIGURE}?open={etype.id}&open={empty.id}")
    admin.js(FAILING_FETCH, 600)
    press(admin, etype, ".reload-type")
    assert not cell(admin, early, field(etype, "Label")).is_enabled()
    message_dialog(admin)
    assert cell(admin, early, field(etype, "Label")).is_enabled()
    admin.click("#values-error-ok")
    press(admin, empty, ".reload-type")
    message_dialog(admin)
    # Unlocking doesn't enable what was disabled to begin with: there are no rows to update.
    assert not block(admin, empty).find_element("css selector", ".etype-actions .primary").is_enabled()


# ---------------------------------------------------------------- untouched times


EXACT_TIMES = {
    "seconds": datetime(2026, 11, 3, 14, 0, 45, tzinfo=timezone.utc),
    "microseconds": datetime(2026, 11, 3, 14, 0, 0, 123456, tzinfo=timezone.utc),
    "repeated hour": datetime(2026, 11, 1, 6, 30, tzinfo=timezone.utc),  # the second 1:30 AM in New York
}


@pytest.mark.parametrize("edit", ["label", "end", "typed back", "picked again"])
@pytest.mark.parametrize("kind", EXACT_TIMES)
def test_untouched_time_is_saved_exactly(admin, event, make_type, make_option, db_ctx, kind, edit):
    start = EXACT_TIMES[kind]
    etype = make_type(event, name="Times", fields=(("Label", "text", False), ("When", "calendar", False)))
    row = make_option(etype, {"Label": "a", "When": (start, start + timedelta(hours=3))})
    when = field(etype, "When")
    admin.open(f"{CONFIGURE}?open={etype.id}")
    control = cell(admin, row, when, "start")
    if edit == "label":
        cell(admin, row, field(etype, "Label")).send_keys("b")
    elif edit == "end":
        retype(cell(admin, row, when, "end"), "2026-11-04 18:00")
    elif edit == "typed back":
        shown = control.get_attribute("value")
        retype(control, "2026-12-01 10:00")
        retype(control, shown)
    else:
        admin.click(f'.pick-when[data-for="c-{row.id}-{when.id}-start-text"]')
        admin.click("#when-ok")
    assert changes(admin, control) == UNCHANGED
    reloading(admin, lambda: update_values(admin, etype))
    db_ctx.expire_all()
    saved = db_ctx.scalar(select(CalendarEnrichment).filter_by(enrichment_id=row.id))
    assert saved.start == start
    if edit == "end":
        assert saved.end == at(4, 23)
    else:
        assert saved.end == start + timedelta(hours=3)


def test_typing_the_exact_saved_time_is_no_change(admin, event, make_type, make_option):
    start = EXACT_TIMES["seconds"]
    etype = make_type(event, name="Times", fields=(("When", "calendar", False),))
    row = make_option(etype, {"When": (start, start + timedelta(hours=3))})
    admin.open(f"{CONFIGURE}?open={etype.id}")
    control = cell(admin, row, field(etype, "When"), "start")
    retype(control, "2026-11-03 09:00:45")
    assert changes(admin, control) == UNCHANGED


def test_edited_time_still_replaces_seconds(admin, event, make_type, make_option, db_ctx):
    start = EXACT_TIMES["seconds"]
    etype = make_type(event, name="Times", fields=(("When", "calendar", False),))
    row = make_option(etype, {"When": (start, start + timedelta(hours=3))})
    admin.open(f"{CONFIGURE}?open={etype.id}")
    retype(cell(admin, row, field(etype, "When"), "start"), "2026-11-03 09:01")
    reloading(admin, lambda: update_values(admin, etype))
    db_ctx.expire_all()
    assert db_ctx.scalar(select(CalendarEnrichment.start).filter_by(enrichment_id=row.id)) == at(3, 14).replace(minute=1)


def test_untouched_time_survives_a_change_of_time_zone(admin, slots, db_ctx):
    etype, early, _ = slots
    admin.open(f"{CONFIGURE}?open={etype.id}")
    admin.timezone("America/Los_Angeles")  # with the page already showing New York times
    cell(admin, early, field(etype, "Label")).send_keys("!")
    reloading(admin, lambda: update_values(admin, etype))
    db_ctx.expire_all()
    saved = db_ctx.scalar(select(CalendarEnrichment).filter_by(enrichment_id=early.id))
    assert (saved.start, saved.end) == (at(1, 13), at(1, 14))


# ---------------------------------------------------------------- reordering rows


@pytest.fixture
def three(event, make_type, make_option):
    etype = make_type(event, name="Roles", fields=(("Label", "text", False), ("Order", "row_order", True)))
    return etype, [make_option(etype, {"Label": name}) for name in "abc"]


def shown(page, etype):
    """The row labels as typed in the table, top to bottom."""
    return [i.get_attribute("value") for i in
            block(page, etype).find_elements("css selector", 'tbody input[name^="t|"]')]


def numbers(page, etype):
    return [int(e.text) for e in block(page, etype).find_elements("css selector", ".row-order-value")]


def saved(db_ctx, etype):
    """Labels in the manual order."""
    db_ctx.expire_all()
    return db_ctx.scalars(
        select(TextEnrichment.value)
        .join(RowOrderEnrichment, TextEnrichment.enrichment_id == RowOrderEnrichment.enrichment_id)
        .join(Enrichment, Enrichment.id == TextEnrichment.enrichment_id)
        .filter(Enrichment.enrichment_type_id == etype.id)
        .order_by(RowOrderEnrichment.value)).all()


def handle(page, row):
    return page.find(f'tr[data-row-id="{row.id}"] .drag-handle')


def drag(page, row, onto, below=False):
    """Drag a row's handle to just above (or below) the middle of another row."""
    start, end = handle(page, row), handle(page, onto)
    offset = end.rect["y"] - start.rect["y"] + (5 if below else -5)
    ActionChains(page.driver).click_and_hold(start).move_by_offset(0, offset).release().perform()


@pytest.mark.parametrize("moved, onto, below, expected", [
    (2, 0, False, ["c", "a", "b"]),
    (0, 2, True, ["b", "c", "a"]),
    (0, 1, True, ["b", "a", "c"]),
])
def test_drag_reorders_and_saves(admin, three, db_ctx, moved, onto, below, expected):
    etype, rows = three
    admin.open(f"{CONFIGURE}?open={etype.id}")
    drag(admin, rows[moved], rows[onto], below)
    assert shown(admin, etype) == expected
    admin.wait(lambda: saved(db_ctx, etype) == expected, "the move to be saved")
    # The numbers shown are brought up to date.
    admin.wait(lambda: numbers(admin, etype) == sorted(numbers(admin, etype)), "numbers in order")


def test_arrow_keys_reorder_and_keep_focus_and_edits(admin, three, db_ctx):
    etype, rows = three
    admin.open(f"{CONFIGURE}?open={etype.id}")
    admin.js("window.samePage = true")
    retype(cell(admin, rows[0], field(etype, "Label")), "edited")
    for count, expected in ((1, ["a", "c", "b"]), (2, ["c", "a", "b"])):
        # Focus stays on the handle, ready for the next press.
        admin.wait(lambda: handle(admin, rows[2]).is_enabled(), "the last move to finish")
        handle(admin, rows[2]).send_keys(Keys.ARROW_UP)
        admin.wait(lambda: saved(db_ctx, etype) == expected, f"move {count}")
        admin.wait(lambda: admin.js("return document.activeElement === arguments[0]", handle(admin, rows[2])),
                   "focus back on the handle")
    assert shown(admin, etype) == ["c", "edited", "b"]
    assert changes(admin, cell(admin, rows[0], field(etype, "Label"))) == (True, [removed("a"), added("edited")])
    assert admin.js("return window.samePage")  # not loaded again


def test_stale_move_shows_what_is_saved_and_keeps_edits(admin, three, db_ctx):
    etype, rows = three
    admin.open(f"{CONFIGURE}?open={etype.id}")
    retype(cell(admin, rows[0], field(etype, "Label")), "edited")
    # Someone else puts "c" first.
    db_ctx.scalar(select(RowOrderEnrichment).filter_by(enrichment_id=rows[2].id)).value = 1
    db_ctx.commit()
    reloading(admin, lambda: drag(admin, rows[1], rows[0]))
    admin.wait_for_text(".error-notice", "nothing was moved")
    assert shown(admin, etype) == ["c", "edited", "b"]
    assert saved(db_ctx, etype) == ["c", "a", "b"]


def test_rows_drag_only_within_their_group(admin, event, make_type, make_option, db_ctx):
    etype = make_type(event, name="Days", fields=(("Day", "text", False), ("Order", "row_order", True)))
    rows = [make_option(etype, {"Day": d}) for d in ("mon", "mon", "tue")]
    field(etype, "Day").sort_priority, field(etype, "Order").sort_priority = 1, 2
    db_ctx.commit()
    admin.open(f"{CONFIGURE}?open={etype.id}")
    drag(admin, rows[2], rows[0])  # out of its group: stays put
    assert shown(admin, etype) == ["mon", "mon", "tue"]
    handle(admin, rows[2]).send_keys(Keys.ARROW_UP)
    assert shown(admin, etype) == ["mon", "mon", "tue"]


def add_order_buttons(page, etype):
    return block(page, etype).find_elements("css selector", ".open-add-order")


def priority(page, etype, name):
    return block(page, etype).find_element("css selector", f'input[aria-label="Sort priority of {name}"]')


def stored_field(db_ctx, etype, name):
    db_ctx.expire_all()
    return db_ctx.scalar(select(EnrichmentFragmentType).filter_by(enrichment_type_id=etype.id, name=name))


def test_row_order_is_deleted_and_added_back(admin, three, db_ctx):
    etype, rows = three
    admin.open(f"{CONFIGURE}?open={etype.id}")
    assert not add_order_buttons(admin, etype)  # it already has one

    press(admin, etype, "th button.col-delete[aria-label='Delete column Order']")
    assert "discards your manual order" in admin.find("#delete-dialog-message").text
    reloading(admin, lambda: admin.click("#delete-dialog-cascade"))
    assert stored_field(db_ctx, etype, "Order") is None
    assert not block(admin, etype).find_elements("css selector", ".drag-handle")

    add_order_buttons(admin, etype)[0].click()
    assert not admin.find("#add-field-kind").is_displayed()
    admin.fill("#add-field-name", "By hand")
    reloading(admin, lambda: admin.find("#add-field-name").submit())
    assert stored_field(db_ctx, etype, "By hand").sort_priority == 1
    assert not add_order_buttons(admin, etype)
    assert shown(admin, etype) == ["a", "b", "c"]


def test_cancelling_the_order_delete_warning_keeps_it(admin, three, db_ctx):
    etype, _ = three
    admin.open(f"{CONFIGURE}?open={etype.id}")
    press(admin, etype, "th button.col-delete[aria-label='Delete column Order']")
    assert admin.find("#delete-dialog-title").text == "Remove drag-and-drop order?"
    assert admin.find("#delete-dialog-cascade").text == "Remove it"
    admin.click("#delete-dialog-cancel")
    admin.wait(lambda: not admin.dialog_open("#delete-dialog"), "the dialog to close")
    assert stored_field(db_ctx, etype, "Order") is not None
    assert numbers(admin, etype) == [1_000_000, 2_000_000, 3_000_000]


def test_move_with_no_response_puts_the_rows_back(admin, three, db_ctx):
    etype, rows = three
    admin.open(f"{CONFIGURE}?open={etype.id}")
    admin.js("window.samePage = true")
    retype(cell(admin, rows[0], field(etype, "Label")), "edited")
    admin.js("window.fetch = () => Promise.reject(new TypeError('Failed to fetch'))")
    drag(admin, rows[2], rows[0])
    summary, _ = message_dialog(admin)
    assert summary.startswith("The server didn't respond as expected, so the move may not have been saved.")
    assert shown(admin, etype) == ["edited", "b", "c"]
    assert admin.js("return window.samePage")  # not reloaded, so the edit is safe
    assert handle(admin, rows[2]).is_enabled()
    assert saved(db_ctx, etype) == ["a", "b", "c"]


def test_row_order_is_not_offered_as_a_content_type(admin, three):
    etype, _ = three
    admin.open(f"{CONFIGURE}?open={etype.id}")
    press(admin, etype, ".open-add-field")
    assert [o.text for o in Select(admin.find("#add-field-kind")).options] == ["text", "calendar"]


def test_priority_saves_on_enter_and_keeps_edits(admin, three, db_ctx):
    etype, rows = three
    admin.open(f"{CONFIGURE}?open={etype.id}")
    retype(cell(admin, rows[0], field(etype, "Label")), "edited")
    priority(admin, etype, "Label").clear()
    reloading(admin, lambda: priority(admin, etype, "Label").send_keys("2", Keys.ENTER))
    assert stored_field(db_ctx, etype, "Label").sort_priority == 2
    assert changes(admin, cell(admin, rows[0], field(etype, "Label"))) == (True, [removed("a"), added("edited")])


def test_bad_priority_is_shown_and_left_as_typed(admin, three, db_ctx):
    etype, _ = three
    admin.open(f"{CONFIGURE}?open={etype.id}")
    admin.js("window.samePage = true")
    priority(admin, etype, "Label").clear()
    priority(admin, etype, "Label").send_keys("-1", Keys.ENTER)
    assert block(admin, etype).find_element("css selector", "th .priority-error").is_displayed()
    assert priority(admin, etype, "Label").get_attribute("value") == "-1"
    assert admin.js("return window.samePage")
    assert stored_field(db_ctx, etype, "Label").sort_priority == 0


def test_changing_the_order_priority_asks_first(admin, three, db_ctx):
    etype, _ = three
    admin.open(f"{CONFIGURE}?open={etype.id}")

    def type_five():
        priority(admin, etype, "Order").clear()
        priority(admin, etype, "Order").send_keys("5", Keys.ENTER)
        assert admin.dialog_open("#priority-dialog")

    type_five()
    admin.click("#priority-dialog-cancel")
    admin.wait(lambda: priority(admin, etype, "Order").get_attribute("value") == "1", "the saved value back")
    assert stored_field(db_ctx, etype, "Order").sort_priority == 1
    type_five()
    reloading(admin, lambda: admin.click("#priority-dialog-ok"))
    assert stored_field(db_ctx, etype, "Order").sort_priority == 5
