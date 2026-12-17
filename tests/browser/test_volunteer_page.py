"""The public sign-up page (web/static/volunteer.js), end to end.

Windows are shown grouped by day in the volunteer's own time zone; options
come as checkboxes (multi-select types) or a dropdown (single-choice types),
with a filter on types that have text. Load fills the form from a saved
sign-up, Submit saves it, and errors open a dialog without touching what
the volunteer entered. Selections that differ from what's saved are marked
as unsaved additions and removals. Submitting under an email that hasn't been
loaded never overwrites its sign-up: that is merged in to be reviewed first.
The form is locked while a request is in flight.
"""
from datetime import datetime, timezone

import pytest
from selenium.webdriver.common.keys import Keys
from sqlalchemy import select

from api.models import VolunteerOffer, VolunteerWindow

from tests.api.conftest import at

PATH = "/acme/spring-fair/volunteer"


def utc(day, hour, minute=0):
    return datetime(2026, 11, day, hour, minute, tzinfo=timezone.utc)


@pytest.fixture
def window(db_ctx, event):
    def make(start, end):
        w = VolunteerWindow(event=event, start=start, end=end)
        db_ctx.add(w)
        db_ctx.commit()
        return w
    return make


def checked(page, name):
    return sorted(b.get_attribute("value") for b in page.find_all(f'input[name="{name}"]') if b.is_selected())


def box(page, value):
    return page.find(f'input[value="{value}"]')


def offer(db_ctx, email="vol@example.com"):
    db_ctx.expire_all()
    return db_ctx.scalar(select(VolunteerOffer).filter_by(email=email))


# ---------------------------------------------------------------- rendering


def test_windows_grouped_by_local_day(page, event, window):
    # 03:00-05:00 UTC on Nov 2 is still Nov 1 in New York (EST, UTC-5).
    window(utc(2, 3), utc(2, 5))
    window(utc(2, 14), utc(2, 17))
    window(utc(2, 22), utc(3, 2))
    page.open(PATH)
    assert page.texts("#windows h3") == ["Sunday, November 1, 2026", "Monday, November 2, 2026"]
    assert page.texts("#windows label") == [
        "10:00 PM – Nov 2, 12:00 AM",  # ends on another local day: its date is shown
        "9:00 AM – 12:00 PM",
        "5:00 PM – 9:00 PM",
    ]


def test_times_follow_the_volunteers_time_zone(page, event, window):
    window(utc(2, 14), utc(2, 17))
    page.timezone("Asia/Tokyo")  # UTC+9
    page.open(PATH)
    assert page.texts("#windows h3") == ["Monday, November 2, 2026"]
    assert page.texts("#windows label") == ["11:00 PM – Nov 3, 2:00 AM"]


def test_event_without_windows_or_options(page, event):
    page.open(PATH)
    assert page.find("#windows").text == "No volunteer windows are available."
    assert page.texts("#enrichments fieldset") == []


@pytest.fixture
def options(event, make_type, make_option):
    """A multi-select "Roles" type, a single-choice "Shirt" type, and a calendar-only "Slot" type."""
    roles = make_type(event, name="Roles", fields=(("Label", "text", False),))
    shirt = make_type(event, name="Shirt", fields=(("Size", "text", False),), interaction="select")
    slot = make_type(event, name="Slot", fields=(("When", "calendar", False),))
    return {
        "gate": make_option(roles, {"Label": "Gate"}),
        "kitchen": make_option(roles, {"Label": "Kitchen"}),
        "parking": make_option(roles, {"Label": "Parking lot"}),
        "small": make_option(shirt, {"Size": "Small"}),
        "large": make_option(shirt, {"Size": "Large"}),
        "early": make_option(slot, {"When": (at(1, 14), at(1, 15))}),
        "blank": make_option(roles),
    }


def test_options_render_by_interaction(page, options):
    page.open(PATH)
    assert page.texts("#enrichments legend") == ["Roles", "Shirt", "Slot"]
    roles, shirt, slot = page.find_all("#enrichments fieldset")
    # In the order the API gives (by visible values); an option with none says so.
    assert [l.text for l in roles.find_elements("css selector", "label")] == [
        "(no details)", "Gate", "Kitchen", "Parking lot"]
    # Single choice: a dropdown whose blank first choice submits nothing.
    assert [o.text for o in shirt.find_elements("css selector", "option")] == ["", "Large", "Small"]
    # Calendar values in local time, with the date.
    assert slot.find_element("css selector", "label").text == "Nov 1, 9:00 AM – 10:00 AM"
    # Only types with a text field get a filter.
    assert [f.get_attribute("aria-label") for f in page.find_all("input.filter")] == ["Filter Roles", "Filter Shirt"]


# ---------------------------------------------------------------- filters


def test_filter_hides_non_matching_options(page, options):
    page.open(PATH)
    page.fill('input[aria-label="Filter Roles"]', "  PARK ")
    roles = page.find_all("#enrichments fieldset")[0]
    assert [l.text for l in roles.find_elements("css selector", "label") if l.is_displayed()] == ["Parking lot"]
    page.fill('input[aria-label="Filter Roles"]', "zzz")
    assert roles.find_element("css selector", "p.hint").is_displayed()  # "No options match."
    page.find('input[aria-label="Filter Roles"]').clear()
    page.find('input[aria-label="Filter Roles"]').send_keys(" ")
    assert len([l for l in roles.find_elements("css selector", "label") if l.is_displayed()]) == 4


def test_filter_keeps_selected_options_greyed(page, options):
    page.open(PATH)
    box(page, options["gate"].id).click()
    page.fill('input[aria-label="Filter Roles"]', "park")
    gate = box(page, options["gate"].id).find_element("xpath", "..")
    assert gate.is_displayed() and "filtered-out" in gate.get_attribute("class")
    assert checked(page, "enrichment") == [str(options["gate"].id)]  # never dropped


def test_filter_on_a_dropdown(page, options):
    from selenium.webdriver.support.ui import Select

    page.open(PATH)
    shirt = Select(page.find('select[aria-label="Shirt"]'))
    shirt.select_by_visible_text("Small")
    page.fill('input[aria-label="Filter Shirt"]', "large")
    small = page.find(f'option[value="{options["small"].id}"]')
    assert "filtered-out" in small.get_attribute("class")
    assert "filtered-out" in page.find('select[aria-label="Shirt"]').get_attribute("class")
    shirt.select_by_visible_text("Large")
    assert "filtered-out" not in page.find('select[aria-label="Shirt"]').get_attribute("class")


# ---------------------------------------------------------------- submitting and loading


def test_submit_creates_then_updates(page, options, event, window, db_ctx):
    from selenium.webdriver.support.ui import Select

    w = window(utc(2, 14), utc(2, 17))
    page.open(PATH)
    page.fill("#email", "Vol@Example.com")
    page.fill("#name", "  Vol  ")
    box(page, w.id).click()
    box(page, options["kitchen"].id).click()
    Select(page.find('select[aria-label="Shirt"]')).select_by_visible_text("Large")
    page.click("#submit")
    page.wait_for_text("#status", "Thanks! Your sign-up was created.")
    saved = offer(db_ctx)
    assert (saved.email, saved.name) == ("vol@example.com", "Vol")
    assert page.find("#name").get_attribute("value") == "Vol"

    box(page, options["gate"].id).click()
    page.click("#submit")
    page.wait_for_text("#status", "Your sign-up was updated.")
    assert sorted(str(link.enrichment_id) for link in offer(db_ctx).offer_enrichments) == sorted(
        str(options[k].id) for k in ("gate", "kitchen", "large"))


def test_load_fills_the_form(page, options, event, window, api):
    w1, w2 = window(utc(2, 14), utc(2, 17)), window(utc(3, 14), utc(3, 17))
    api.put("/api/acme/spring-fair/offers/vol@example.com", json={
        "name": "Vol", "window_ids": [str(w2.id)],
        "enrichment_ids": [str(options["parking"].id), str(options["small"].id)]})
    page.open(PATH)
    box(page, w1.id).click()  # changed before loading: replaced by what's saved
    page.fill("#name", "Someone else")
    page.fill("#email", "vol@example.com")
    page.click("#load")
    page.wait_for_text("#status", "Loaded your existing sign-up.")
    assert page.find("#name").get_attribute("value") == "Vol"
    assert checked(page, "window") == [str(w2.id)]
    assert checked(page, "enrichment") == [str(options["parking"].id)]
    assert page.find('select[aria-label="Shirt"]').get_attribute("value") == str(options["small"].id)


def test_load_unknown_email_clears_the_form(page, options, event, window):
    w = window(utc(2, 14), utc(2, 17))
    page.open(PATH)
    box(page, w.id).click()
    page.fill("#name", "Previous")
    page.fill("#email", "new@example.com")
    page.click("#load")
    page.wait_for_text("#status", "No sign-up found for that email.")
    assert page.find("#name").get_attribute("value") == ""
    assert checked(page, "window") == []


def test_load_reapplies_the_filter(page, options, api):
    api.put("/api/acme/spring-fair/offers/vol@example.com", json={"enrichment_ids": [str(options["gate"].id)]})
    page.open(PATH)
    page.fill('input[aria-label="Filter Roles"]', "park")
    page.fill("#email", "vol@example.com")
    page.click("#load")
    page.wait_for_text("#status", "Loaded")
    gate = box(page, options["gate"].id).find_element("xpath", "..")
    assert gate.is_displayed() and "filtered-out" in gate.get_attribute("class")


# ---------------------------------------------------------------- unsaved changes


def marked(page):
    """(values marked as additions, values marked as removals), checkboxes only."""
    return tuple(
        {b.get_attribute("value") for b in page.find_all(f"label.{kind} input")}
        for kind in ("unsaved-add", "unsaved-remove")
    )


@pytest.fixture
def saved_signup(page, options, event, window, api):
    """The page with a saved sign-up loaded: one window, Gate and a Small shirt."""
    kept, other = window(utc(2, 14), utc(2, 17)), window(utc(3, 14), utc(3, 17))
    resp = api.put("/api/acme/spring-fair/offers/vol@example.com", json={
        "window_ids": [str(kept.id)],
        "enrichment_ids": [str(options["gate"].id), str(options["small"].id)]})
    assert resp.status_code == 201
    page.open(PATH)
    page.fill("#email", "vol@example.com")
    page.click("#load")
    page.wait_for_text("#status", "Loaded")
    return {"kept": str(kept.id), "other": str(other.id), **{k: str(o.id) for k, o in options.items()}}


def test_new_selections_are_unsaved_until_submitted(page, options, event, window):
    w = window(utc(2, 14), utc(2, 17))
    page.open(PATH)
    assert marked(page) == (set(), set())
    box(page, w.id).click()
    box(page, options["kitchen"].id).click()
    assert marked(page) == ({str(w.id), str(options["kitchen"].id)}, set())
    page.fill("#email", "new@example.com")
    page.click("#submit")
    page.wait_for_text("#status", "created")
    assert marked(page) == (set(), set())


def test_added_and_removed_options_are_marked(page, saved_signup):
    ids = saved_signup
    assert marked(page) == (set(), set())  # as loaded
    for key in ("kept", "other", "gate", "kitchen"):
        box(page, ids[key]).click()
    assert marked(page) == ({ids["other"], ids["kitchen"]}, {ids["kept"], ids["gate"]})
    box(page, ids["gate"]).click()  # changed back: no longer a change
    assert marked(page) == ({ids["other"], ids["kitchen"]}, {ids["kept"]})
    page.click("#submit")
    page.wait_for_text("#status", "updated")
    assert marked(page) == (set(), set())


def test_dropdown_changes_are_marked(page, saved_signup):
    from selenium.webdriver.support.ui import Select

    shirt = Select(page.find('select[aria-label="Shirt"]'))
    assert page.visible_texts(".change-note") == []
    shirt.select_by_visible_text("Large")
    assert "unsaved" in page.find('select[aria-label="Shirt"]').get_attribute("class")
    assert page.texts(".change-note .unsaved-add") == ["Large"]
    assert page.texts(".change-note .unsaved-remove") == ["Small"]
    shirt.select_by_value("")
    assert page.texts(".change-note .unsaved-add") == []
    assert page.texts(".change-note .unsaved-remove") == ["Small"]
    shirt.select_by_visible_text("Small")
    assert page.visible_texts(".change-note") == []
    assert "unsaved" not in page.find('select[aria-label="Shirt"]').get_attribute("class")


def test_saved_means_saved_for_the_email_entered(page, saved_signup):
    ids = saved_signup
    page.fill("#email", "someone.else@example.com")
    assert marked(page) == ({ids["kept"], ids["gate"]}, set())
    page.fill("#email", " VOL@example.com")  # the same email, as the API sees it
    assert marked(page) == (set(), set())


def test_loading_discards_the_marks(page, saved_signup):
    box(page, saved_signup["gate"]).click()
    assert marked(page) == (set(), {saved_signup["gate"]})
    page.click("#load")
    page.wait(lambda: marked(page) == (set(), set()), "marks cleared")


def test_failed_save_keeps_the_marks(page, saved_signup):
    ids = saved_signup
    box(page, ids["gate"]).click()
    box(page, ids["kitchen"]).click()
    page.js("window.fetch = () => Promise.reject(new TypeError('Failed to fetch'))")
    page.click("#submit")
    page.wait(lambda: page.dialog_open("#form-error-dialog"), "error dialog")
    assert marked(page) == ({ids["kitchen"]}, {ids["gate"]})


def test_filter_never_hides_an_unsaved_removal(page, saved_signup):
    gate = box(page, saved_signup["gate"])
    gate.click()
    page.fill('input[aria-label="Filter Roles"]', "park")
    assert gate.find_element("xpath", "..").is_displayed()
    page.click("#submit")
    page.wait_for_text("#status", "updated")
    assert not gate.find_element("xpath", "..").is_displayed()  # saved, so filtered like the rest


# ---------------------------------------------------------------- submitting without loading


def saved_ids(db_ctx, email="vol@example.com"):
    """Every window and option id saved for the email."""
    saved = offer(db_ctx, email)
    return {str(wo.volunteer_window_id) for wo in saved.window_offers if not wo.cancelled} | {
        str(link.enrichment_id) for link in saved.offer_enrichments}


def confirm(page):
    # By keyboard: a second quick click would count as a double-click, which is ignored.
    page.find("#submit").send_keys(Keys.ENTER)


@pytest.fixture
def unloaded_signup(page, options, event, window, api):
    """A saved sign-up (a window, Gate, a Small shirt, a name) and a page that hasn't loaded it."""
    kept, other = window(utc(2, 14), utc(2, 17)), window(utc(3, 14), utc(3, 17))
    resp = api.put("/api/acme/spring-fair/offers/vol@example.com", json={
        "name": "Vol", "window_ids": [str(kept.id)],
        "enrichment_ids": [str(options["gate"].id), str(options["small"].id)]})
    assert resp.status_code == 201
    page.open(PATH)
    ids = {"kept": str(kept.id), "other": str(other.id), **{k: str(o.id) for k, o in options.items()}}
    ids["all_saved"] = {ids["kept"], ids["gate"], ids["small"]}
    return ids


def test_submit_without_load_merges_for_review(page, unloaded_signup, db_ctx):
    ids = unloaded_signup
    page.fill("#email", "Vol@Example.com")
    box(page, ids["other"]).click()
    page.click("#submit")
    page.wait_for_text("#status", "Nothing is saved yet")
    assert "review" in page.find("#status").get_attribute("class")
    assert saved_ids(db_ctx) == ids["all_saved"]
    assert checked(page, "window") == sorted([ids["kept"], ids["other"]])
    assert checked(page, "enrichment") == [ids["gate"]]
    assert page.find('select[aria-label="Shirt"]').get_attribute("value") == ids["small"]
    assert page.find("#name").get_attribute("value") == "Vol"
    assert marked(page) == ({ids["other"]}, set())

    confirm(page)
    page.wait_for_text("#status", "updated")
    assert saved_ids(db_ctx) == ids["all_saved"] | {ids["other"]}
    assert offer(db_ctx).name == "Vol"
    assert marked(page) == (set(), set())
    assert "review" not in page.find("#status").get_attribute("class")


def test_merge_can_be_edited_before_confirming(page, unloaded_signup, db_ctx):
    ids = unloaded_signup
    page.fill("#email", "vol@example.com")
    box(page, ids["other"]).click()
    page.click("#submit")
    page.wait_for_text("#status", "Nothing is saved yet")
    box(page, ids["gate"]).click()
    assert marked(page) == ({ids["other"]}, {ids["gate"]})
    confirm(page)
    page.wait_for_text("#status", "updated")
    assert saved_ids(db_ctx) == {ids["kept"], ids["small"], ids["other"]}


def test_merge_prefers_the_new_dropdown_choice(page, unloaded_signup, db_ctx):
    from selenium.webdriver.support.ui import Select

    ids = unloaded_signup
    page.fill("#email", "vol@example.com")
    Select(page.find('select[aria-label="Shirt"]')).select_by_visible_text("Large")
    page.click("#submit")
    page.wait_for_text("#status", "Nothing is saved yet")
    assert page.texts(".change-note .unsaved-add") == ["Large"]
    assert page.texts(".change-note .unsaved-remove") == ["Small"]
    confirm(page)
    page.wait_for_text("#status", "updated")
    assert saved_ids(db_ctx) == {ids["kept"], ids["gate"], ids["large"]}


def test_merge_points_out_a_name_change(page, unloaded_signup, db_ctx):
    page.fill("#email", "vol@example.com")
    page.fill("#name", "Victoria")
    page.click("#submit")
    page.wait_for_text("#status", 'Your name will change from "Vol" to "Victoria"')
    assert offer(db_ctx).name == "Vol"
    confirm(page)
    page.wait_for_text("#status", "updated")
    assert offer(db_ctx).name == "Victoria"


def test_merge_with_nothing_new_needs_no_second_submit(page, unloaded_signup, db_ctx):
    ids = unloaded_signup
    page.fill("#email", "vol@example.com")
    box(page, ids["kept"]).click()
    page.click("#submit")
    page.wait_for_text("#status", "already up to date")
    assert "review" not in page.find("#status").get_attribute("class")
    assert saved_ids(db_ctx) == ids["all_saved"]
    assert marked(page) == (set(), set())


def test_merge_keeps_filtered_out_options(page, unloaded_signup, db_ctx):
    ids = unloaded_signup
    page.fill("#email", "vol@example.com")
    page.fill('input[aria-label="Filter Roles"]', "park")
    page.fill('input[aria-label="Filter Shirt"]', "large")
    box(page, ids["parking"]).click()
    page.click("#submit")
    page.wait_for_text("#status", "Nothing is saved yet")
    assert box(page, ids["gate"]).find_element("xpath", "..").is_displayed()
    confirm(page)
    page.wait_for_text("#status", "updated")
    assert saved_ids(db_ctx) == ids["all_saved"] | {ids["parking"]}


def test_switching_to_another_saved_email_merges_into_it(page, unloaded_signup, db_ctx, api):
    ids = unloaded_signup
    api.put("/api/acme/spring-fair/offers/second@example.com",
            json={"name": "Second", "window_ids": [ids["other"]]})
    page.fill("#email", "vol@example.com")
    page.click("#load")
    page.wait_for_text("#status", "Loaded")
    page.fill("#email", "second@example.com")
    page.click("#submit")
    page.wait_for_text("#status", "Nothing is saved yet")
    assert saved_ids(db_ctx, "second@example.com") == {ids["other"]}
    # The first email's name was loaded, not typed, so it isn't carried over.
    assert page.find("#name").get_attribute("value") == "Second"


def test_failed_lookup_saves_nothing(page, unloaded_signup, db_ctx):
    ids = unloaded_signup
    # Only the lookup fails: a save would get through.
    page.js("""const real = window.fetch;
        window.fetch = (url, options) => options && options.method === "PUT"
          ? real(url, options)
          : Promise.resolve(new Response('{"error": "lookup failed"}', {status: 502}));""")
    page.fill("#email", "vol@example.com")
    box(page, ids["other"]).click()
    page.click("#submit")
    page.wait(lambda: page.dialog_open("#form-error-dialog"), "error dialog")
    assert saved_ids(db_ctx) == ids["all_saved"]
    assert checked(page, "window") == [ids["other"]]


def test_saved_choices_missing_from_a_stale_page_are_kept(page, options, event, window, api, db_ctx):
    shown = window(utc(2, 14), utc(2, 17))
    page.open(PATH)
    added_later = window(utc(4, 14), utc(4, 17))
    api.put("/api/acme/spring-fair/offers/vol@example.com", json={"window_ids": [str(added_later.id)]})
    page.fill("#email", "vol@example.com")
    box(page, shown.id).click()
    page.click("#submit")
    page.wait_for_text("#status", "Nothing is saved yet")
    confirm(page)
    page.wait_for_text("#status", "updated")
    assert saved_ids(db_ctx) == {str(shown.id), str(added_later.id)}


def test_double_click_does_not_confirm_a_merge(page, unloaded_signup, db_ctx):
    ids = unloaded_signup
    page.fill("#email", "vol@example.com")
    box(page, ids["other"]).click()
    page.click("#submit")
    page.wait_for_text("#status", "Nothing is saved yet")
    # The second half of a double-click, arriving after a fast lookup.
    sent = page.js("""let sent = false;
        const button = document.getElementById("submit");
        button.form.addEventListener("submit", () => { sent = true; }, {capture: true, once: true});
        button.dispatchEvent(new MouseEvent("click", {detail: 2, bubbles: true, cancelable: true}));
        return sent;""")
    assert not sent
    assert saved_ids(db_ctx) == ids["all_saved"]


def test_holding_enter_does_not_confirm_a_merge(page, unloaded_signup):
    assert page.js("""const key = new KeyboardEvent("keydown",
          {key: "Enter", repeat: true, bubbles: true, cancelable: true});
        document.getElementById("name").dispatchEvent(key);
        return key.defaultPrevented;""")


# ---------------------------------------------------------------- locking during requests


def hold_requests(page):
    """Make each request wait until release(page)."""
    page.js("""const real = window.fetch;
        window.held = [];
        window.fetch = (...args) => new Promise((go) => window.held.push(go)).then(() => real(...args));""")


def release(page):
    page.wait(lambda: page.js("return window.held.length"), "a request")
    page.js("window.held.shift()()")


def enabled_controls(page):
    return page.js("""return Array.from(
        document.querySelectorAll("#volunteer-form input, #volunteer-form select, #volunteer-form button"))
        .filter((control) => !control.disabled).length""")


def test_form_is_locked_through_lookup_and_save(page, options, event, window, db_ctx):
    w = window(utc(2, 14), utc(2, 17))
    page.open(PATH)
    usable = enabled_controls(page)
    page.fill("#email", "new@example.com")
    box(page, w.id).click()
    hold_requests(page)
    page.click("#submit")
    assert enabled_controls(page) == 0  # during the lookup
    release(page)
    page.wait(lambda: page.js("return window.held.length"), "the save")
    assert enabled_controls(page) == 0  # and during the save
    release(page)
    page.wait_for_text("#status", "created")
    assert enabled_controls(page) == usable
    assert saved_ids(db_ctx, "new@example.com") == {str(w.id)}


def test_form_is_locked_while_loading(page, unloaded_signup):
    usable = enabled_controls(page)
    page.fill("#email", "vol@example.com")
    hold_requests(page)
    page.click("#load")
    assert enabled_controls(page) == 0
    release(page)
    page.wait_for_text("#status", "Loaded")
    assert enabled_controls(page) == usable


def test_form_is_locked_while_updating(page, saved_signup, db_ctx):
    ids = saved_signup
    box(page, ids["kitchen"]).click()
    hold_requests(page)
    page.click("#submit")
    assert not box(page, ids["other"]).is_enabled()
    release(page)
    page.wait_for_text("#status", "updated")
    assert box(page, ids["other"]).is_enabled()
    assert ids["kitchen"] in saved_ids(db_ctx)


def test_failed_request_unlocks_the_form(page, options, event):
    page.open(PATH)
    usable = enabled_controls(page)
    page.fill("#email", "vol@example.com")
    page.js("window.fetch = () => Promise.reject(new TypeError('Failed to fetch'))")
    page.click("#submit")
    page.wait(lambda: page.dialog_open("#form-error-dialog"), "error dialog")
    assert enabled_controls(page) == usable


def test_focus_returns_after_the_lock(page, options, event):
    page.open(PATH)
    page.fill("#email", "new@example.com")
    page.fill("#name", "New").send_keys(Keys.ENTER)
    page.wait_for_text("#status", "created")
    assert page.js("return document.activeElement.id") == "name"


# ---------------------------------------------------------------- errors


@pytest.mark.parametrize("email", ["", "not-an-email"])
def test_invalid_email_opens_the_error_dialog(page, event, email):
    page.open(PATH)
    if email:
        page.fill("#email", email)
    page.click("#submit")
    assert page.dialog_open("#form-error-dialog")
    assert page.find("#form-error-message").text == "Enter a valid email address."
    page.click("#form-error-ok")
    assert not page.dialog_open("#form-error-dialog")
    # Focus goes back to the field to fix, on the dialog's (asynchronous) close event.
    page.wait(lambda: page.js("return document.activeElement.id") == "email", "focus on the email field")


def test_server_error_keeps_the_entries(page, options, event, window, db_ctx):
    w = window(utc(2, 14), utc(2, 17))
    page.open(PATH)
    page.fill("#email", "vol@example.com")
    box(page, w.id).click()
    # The window is deleted by staff while the volunteer is filling the form in.
    db_ctx.delete(db_ctx.get(VolunteerWindow, w.id))
    db_ctx.commit()
    page.click("#submit")
    page.wait(lambda: page.dialog_open("#form-error-dialog"), "error dialog")
    assert page.find("#form-error-message").text.startswith("Windows not in this event")
    assert "error" in page.find("#status").get_attribute("class")
    assert checked(page, "window") == [str(w.id)]
    assert offer(db_ctx) is None


def test_unreachable_server(page, event):
    page.open(PATH)
    page.js("window.fetch = () => Promise.reject(new TypeError('Failed to fetch'))")
    page.fill("#email", "vol@example.com")
    page.click("#submit")
    page.wait(lambda: page.dialog_open("#form-error-dialog"), "error dialog")
    assert page.find("#form-error-message").text == "Could not reach the server."
    assert not page.find("#submit").get_attribute("disabled")  # buttons re-enabled
