(function () {
  "use strict";

  const data = JSON.parse(document.getElementById("form-data").textContent);
  const form = document.getElementById("volunteer-form");
  const offerUrl = form.dataset.offerUrl;
  const emailInput = document.getElementById("email");
  const nameInput = document.getElementById("name");
  const statusEl = document.getElementById("status");
  const submitButton = document.getElementById("submit");
  const shownIds = new Set(
    data.windows.concat(...data.enrichment_types.map((type) => type.enrichments)).map((item) => item.id)
  );

  // Times arrive in UTC; show and group them in the volunteer's own time zone.
  const dayFmt = new Intl.DateTimeFormat(undefined, {
    weekday: "long", year: "numeric", month: "long", day: "numeric",
  });
  const timeFmt = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
  const dateTimeFmt = new Intl.DateTimeFormat(undefined, {
    month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
  });

  // What the server last confirmed, by a Load or a Submit, and for which email.
  // Selections that differ are marked as unsaved. Under any other email nothing
  // is known to be saved, so every selection there counts as an addition, and
  // Submit looks for an existing sign-up before it saves (see submit).
  let saved = { email: "", name: "", windowIds: [], enrichmentIds: [], ids: new Set() };
  const changeMarkers = [];
  const normalizeEmail = (email) => email.trim().toLowerCase(); // as the API does

  function setSaved(email, { name, window_ids, enrichment_ids }) {
    saved = {
      email: normalizeEmail(email), name: name, windowIds: window_ids, enrichmentIds: enrichment_ids,
      ids: new Set(window_ids.concat(enrichment_ids)),
    };
  }

  function isKnown(email) {
    return normalizeEmail(email) === saved.email;
  }

  function isSaved(id) {
    return saved.ids.has(id) && isKnown(emailInput.value);
  }

  function markChanges() {
    changeMarkers.forEach((mark) => mark());
  }

  function dayKey(date) {
    return [date.getFullYear(), date.getMonth(), date.getDate()].join("-");
  }

  function formatRange(startIso, endIso, withDate) {
    const start = new Date(startIso);
    const end = new Date(endIso);
    const startText = (withDate ? dateTimeFmt : timeFmt).format(start);
    const endText = (dayKey(start) === dayKey(end) ? timeFmt : dateTimeFmt).format(end);
    return startText + " – " + endText;
  }

  function el(tag, props, children) {
    const node = document.createElement(tag);
    Object.assign(node, props || {});
    (children || []).forEach((child) => node.append(child));
    return node;
  }

  function checkbox(name, value, text) {
    const input = el("input", { type: "checkbox", name: name, value: value });
    changeMarkers.push(() => {
      const wasSaved = isSaved(value);
      label.classList.toggle("unsaved-add", input.checked && !wasSaved);
      label.classList.toggle("unsaved-remove", !input.checked && wasSaved);
    });
    const label = el("label", { className: "choice" },
      [input, " ", el("span", { className: "choice-text", textContent: text })]);
    return label;
  }

  function renderWindows() {
    const container = document.getElementById("windows");
    if (data.windows.length === 0) {
      container.append(el("p", { textContent: "No volunteer windows are available." }));
      return;
    }
    let currentKey = null;
    let list = null;
    data.windows.forEach((w) => {
      const start = new Date(w.start);
      if (dayKey(start) !== currentKey) {
        currentKey = dayKey(start);
        list = el("div", { className: "choices" });
        container.append(el("h3", { textContent: dayFmt.format(start) }), list);
      }
      list.append(checkbox("window", w.id, formatRange(w.start, w.end, false)));
    });
  }

  function enrichmentLabel(enrichment) {
    const parts = enrichment.fragments.map((f) =>
      f.kind === "calendar" ? formatRange(f.start, f.end, true) : f.value
    );
    return parts.length ? parts.join(" · ") : "(no details)";
  }

  // Text a filter matches against: the option's visible text fragment values.
  function searchText(enrichment) {
    return enrichment.fragments
      .filter((f) => f.kind === "text")
      .map((f) => f.value)
      .join("\n")
      .toLocaleLowerCase();
  }

  // Filters only change what is shown; selections are never dropped. An option
  // that doesn't match stays visible but greyed out while it is selected, or is
  // an unsaved removal. Otherwise deselecting it leaves it greyed until the
  // filter is next re-applied.
  const filters = [];

  function addFilter(fieldset, type, items, select) {
    const input = el("input", { type: "search", placeholder: "Filter", className: "filter" });
    input.setAttribute("aria-label", "Filter " + type.name);
    const noMatch = el("p", { className: "hint", textContent: "No options match.", hidden: true });
    fieldset.insertBefore(input, fieldset.children[1]);
    fieldset.append(noMatch);

    // The closed dropdown shows its current choice, so grey it too when that choice is.
    const syncSelect = () => {
      if (select) {
        const chosen = select.options[select.selectedIndex];
        select.classList.toggle("filtered-out", chosen.classList.contains("filtered-out"));
      }
    };

    const refresh = () => {
      const query = input.value.trim().toLocaleLowerCase();
      let shown = 0;
      items.forEach(({ node, id, text, isSelected, isOption }) => {
        const matches = !query || text.includes(query);
        const greyed = !matches && (isSelected() || isSaved(id));
        node.hidden = !matches && !greyed;
        node.classList.toggle("filtered-out", greyed);
        if (isOption) node.disabled = node.hidden;
        if (matches) shown += 1;
      });
      noMatch.hidden = shown > 0;
      syncSelect();
    };
    input.addEventListener("input", refresh);
    if (select) select.addEventListener("change", syncSelect);
    filters.push(refresh);
  }

  // A dropdown shows only its new value, so list what changes underneath it.
  function addChangeNote(fieldset, select, index) {
    const note = el("p", { className: "change-note", id: "change-note-" + index, hidden: true });
    select.setAttribute("aria-describedby", note.id);
    fieldset.append(note);
    changeMarkers.push(() => {
      const lines = [];
      const line = (kind, option) =>
        lines.push(el("span", { className: kind, textContent: option.textContent }));
      Array.from(select.options).forEach((option) => {
        if (!option.value) return; // the blank choice
        const wasSaved = isSaved(option.value);
        if (option.selected && !wasSaved) line("unsaved-add", option);
        if (!option.selected && wasSaved) line("unsaved-remove", option);
      });
      note.replaceChildren(...lines);
      note.hidden = lines.length === 0;
      select.classList.toggle("unsaved", lines.length > 0);
    });
  }

  function renderEnrichments() {
    const container = document.getElementById("enrichments");
    data.enrichment_types.forEach((type, index) => {
      const fieldset = el("fieldset", {}, [el("legend", { textContent: type.name })]);
      const items = [];
      let select = null;
      if (type.enrichments.length === 0) {
        fieldset.append(el("p", { textContent: "No options available." }));
      } else if (type.volunteer_interaction === "select") {
        // A blank choice submits nothing for this type.
        select = el("select", { name: "enrichment-select" });
        select.setAttribute("aria-label", type.name);
        select.append(el("option", { value: "", textContent: "" }));
        type.enrichments.forEach((en) => {
          const option = el("option", { value: en.id, textContent: enrichmentLabel(en) });
          select.append(option);
          items.push({
            node: option, id: en.id, text: searchText(en), isOption: true, isSelected: () => option.selected,
          });
        });
        fieldset.append(select);
        addChangeNote(fieldset, select, index);
      } else {
        const choices = el("div", { className: "choices" });
        type.enrichments.forEach((en) => {
          const label = checkbox("enrichment", en.id, enrichmentLabel(en));
          const box = label.querySelector("input");
          choices.append(label);
          items.push({
            node: label, id: en.id, text: searchText(en), isOption: false, isSelected: () => box.checked,
          });
        });
        fieldset.append(choices);
      }
      const hasTextField = type.fragment_types.some((ft) => ft.content_type === "text");
      if (hasTextField && items.length > 0) addFilter(fieldset, type, items, select);
      container.append(fieldset);
    });
  }

  function applySelections(windowIds, enrichmentIds) {
    const windows = new Set(windowIds);
    const enrichments = new Set(enrichmentIds);
    form.querySelectorAll('input[name="window"]').forEach((box) => {
      box.checked = windows.has(box.value);
    });
    form.querySelectorAll('input[name="enrichment"]').forEach((box) => {
      box.checked = enrichments.has(box.value);
    });
    form.querySelectorAll('select[name="enrichment-select"]').forEach((select) => {
      const saved = Array.from(select.options).find((o) => enrichments.has(o.value));
      select.selectedIndex = saved ? saved.index : 0;
    });
    refreshSelectionDisplay();
  }

  function refreshSelectionDisplay() {
    markChanges();
    filters.forEach((refresh) => refresh());
  }

  function collectSelections() {
    const checked = (name) =>
      Array.from(form.querySelectorAll('input[name="' + name + '"]:checked'), (b) => b.value);
    const selects = Array.from(
      form.querySelectorAll('select[name="enrichment-select"]'), (s) => s.value
    ).filter(Boolean);
    // A save replaces the whole sign-up, so saved choices this page can't show
    // (added to the event since it was opened) have to be sent back too.
    const unseen = (ids) => ids.filter((id) => !shownIds.has(id) && isSaved(id));
    return {
      window_ids: checked("window").concat(unseen(saved.windowIds)),
      enrichment_ids: checked("enrichment").concat(selects, unseen(saved.enrichmentIds)),
    };
  }

  // Errors also open a dialog; nothing the volunteer entered is touched.
  const errorDialog = document.getElementById("form-error-dialog");
  let errorFocus = null;
  document.getElementById("form-error-ok").addEventListener("click", () => errorDialog.close());
  errorDialog.addEventListener("close", () => {
    if (errorFocus) errorFocus.focus();
    errorFocus = null;
  });

  function setStatus(message, isError, focusAfter) {
    statusEl.textContent = message;
    statusEl.classList.toggle("error", Boolean(isError));
    statusEl.classList.remove("review");
    if (isError) {
      document.getElementById("form-error-message").textContent = message.charAt(0).toUpperCase() + message.slice(1);
      errorFocus = focusAfter || null;
      errorDialog.showModal();
    }
  }

  function requireEmail() {
    const email = emailInput.value.trim();
    if (!email || !emailInput.checkValidity()) {
      setStatus("Enter a valid email address.", true, emailInput);
      return null;
    }
    return email;
  }

  // Nothing can be edited during a request: the response replaces what's on
  // the page, so an edit made meanwhile would be lost.
  async function whileLocked(task) {
    const focused = document.activeElement;
    const controls = Array.from(form.elements).filter((c) => c.tagName !== "FIELDSET" && !c.disabled);
    controls.forEach((c) => (c.disabled = true));
    try {
      return await task();
    } finally {
      controls.forEach((c) => (c.disabled = false));
      focused.focus({ preventScroll: true }); // disabling it dropped the focus
    }
  }

  async function send(url, options) {
    try {
      const resp = await fetch(url, options);
      const body = await resp.json().catch(() => ({}));
      return { status: resp.status, body: body };
    } catch (err) {
      return { status: 0, body: { error: "Could not reach the server." } };
    }
  }

  function lookUp(email) {
    return send(offerUrl + "?" + new URLSearchParams({ email: email }));
  }

  async function load() {
    const email = requireEmail();
    if (!email) return;
    setStatus("Loading…");
    const { status, body } = await whileLocked(() => lookUp(email));
    if (status === 200) {
      nameInput.value = body.name;
      setSaved(email, body);
      applySelections(body.window_ids, body.enrichment_ids);
      setStatus("Loaded your existing sign-up.");
    } else if (status === 404) {
      // Reset like the selections, so a previously loaded name isn't carried over.
      nameInput.value = "";
      setSaved(email, { name: "", window_ids: [], enrichment_ids: [] });
      applySelections([], []);
      setStatus("No sign-up found for that email. Make your selections and submit to create one.");
    } else {
      setStatus(body.error || "Could not load your sign-up.", true);
    }
  }

  // Combines the existing sign-up with what's on the page, saving nothing.
  // New picks are added; a new dropdown choice or a typed name replaces the old.
  function mergeForReview(email, existing) {
    const picked = collectSelections();
    const name = nameInput.value.trim();
    const nameWasTyped = name !== "" && name !== saved.name; // not left over from another email
    const replaced = new Set();
    form.querySelectorAll('select[name="enrichment-select"]').forEach((select) => {
      if (select.value) Array.from(select.options).forEach((option) => replaced.add(option.value));
    });

    setSaved(email, existing);
    nameInput.value = nameWasTyped ? name : existing.name;
    applySelections(
      picked.window_ids.concat(existing.window_ids),
      picked.enrichment_ids.concat(existing.enrichment_ids.filter((id) => !replaced.has(id)))
    );

    const merged = collectSelections();
    const ids = merged.window_ids.concat(merged.enrichment_ids);
    const renamed = nameInput.value !== existing.name;
    if (!renamed && ids.length === saved.ids.size && ids.every((id) => saved.ids.has(id))) {
      setStatus("Loaded your existing sign-up. It's already up to date, so there was nothing to save.");
      return;
    }
    let message = "You already have a sign-up, so your changes were combined with it. "
      + "Nothing is saved yet: check the form, then press Submit again.";
    if (renamed && existing.name) {
      message += ` Your name will change from "${existing.name}" to "${nameInput.value}".`;
    }
    setStatus(message);
    statusEl.classList.add("review");
    statusEl.scrollIntoView({ block: "nearest" });
  }

  // A save replaces the whole sign-up. So for an email whose sign-up the page
  // doesn't know, look first: if there is one, merge it in and let the
  // volunteer review that before a second Submit saves it.
  async function submit(event) {
    event.preventDefault();
    const email = requireEmail();
    if (!email) return;
    setStatus("Saving…");
    const payload = Object.assign(
      { email: email, name: nameInput.value.trim() }, collectSelections()
    );
    const known = isKnown(email);
    const { existing, status, body } = await whileLocked(async () => {
      if (!known) {
        const found = await lookUp(email);
        if (found.status === 200) return { existing: found.body };
        if (found.status !== 404) return found; // can't tell, so don't risk overwriting
      }
      return send(offerUrl, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    });
    if (existing) {
      mergeForReview(email, existing);
    } else if (status === 200 || status === 201) {
      nameInput.value = body.name;
      setSaved(email, body);
      applySelections(body.window_ids, body.enrichment_ids);
      setStatus(status === 201 ? "Thanks! Your sign-up was created." : "Your sign-up was updated.");
    } else {
      setStatus(body.error || "Could not save your sign-up.", true);
    }
  }

  renderWindows();
  renderEnrichments();
  form.addEventListener("change", markChanges);
  emailInput.addEventListener("input", refreshSelectionDisplay);
  // The browser can restore the form's values when coming back to the page.
  window.addEventListener("pageshow", refreshSelectionDisplay);
  document.getElementById("load").addEventListener("click", load);
  form.addEventListener("submit", submit);
  // A double-click or a held Enter mustn't confirm a merge nobody has seen yet.
  submitButton.addEventListener("click", (event) => {
    if (event.detail > 1) event.preventDefault();
  });
  form.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && event.repeat) event.preventDefault();
  });
})();
