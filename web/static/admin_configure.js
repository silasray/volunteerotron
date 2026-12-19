(function () {
  "use strict";

  // Kept current: Reload Details swaps in a type's fresh data.
  const config = JSON.parse(document.getElementById("config-data").textContent);
  const typeById = (id) => config.enrichment_types.find((t) => t.id === id);

  // ---------------------------------------------------------------- time helpers
  // Times are shown and typed in the browser's time zone as "YYYY-MM-DD HH:MM"
  // and sent to the server as UTC ISO strings.
  const pad = (n) => String(n).padStart(2, "0");
  const toLocalText = (date) =>
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;

  function parseLocalText(text) {
    const m = /^\s*(\d{4})-(\d{1,2})-(\d{1,2})[ T](\d{1,2}):(\d{2})(?::(\d{2}))?\s*$/.exec(text);
    if (!m) return null;
    const [, y, mo, d, h, mi, s] = m.map(Number);
    const date = new Date(y, mo - 1, d, h, mi, s || 0);
    // Reject impossible dates like 2026-02-31 instead of rolling them over.
    if (date.getFullYear() !== y || date.getMonth() !== mo - 1 || date.getDate() !== d || h > 23) return null;
    return date;
  }

  const dayFmt = new Intl.DateTimeFormat(undefined, { weekday: "long", year: "numeric", month: "long", day: "numeric" });
  const timeFmt = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
  const dateTimeFmt = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  const dayKey = (d) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;

  function rangeText(start, end, withDate) {
    const s = (withDate ? dateTimeFmt : timeFmt).format(start);
    const e = (dayKey(start) === dayKey(end) ? timeFmt : dateTimeFmt).format(end);
    return `${s} – ${e}`;
  }

  function syncIso(input) {
    const hidden = document.getElementById(input.dataset.isoTarget);
    // Unedited, send exactly what was saved: the text has neither the seconds
    // nor, in the hour repeated when clocks go back, which of the two it is.
    if (input.dataset.initialIso && !timeChange(input)) {
      hidden.value = input.dataset.initialIso;
      input.setCustomValidity("");
      return true;
    }
    const text = input.value.trim();
    if (!text) {
      hidden.value = "";
      input.setCustomValidity("");
      return true;
    }
    const date = parseLocalText(text);
    if (!date) {
      input.setCustomValidity("Use YYYY-MM-DD HH:MM, e.g. 2026-10-04 09:00");
      return false;
    }
    input.setCustomValidity("");
    hidden.value = date.toISOString();
    return true;
  }

  // ---------------------------------------------------------------- message dialog
  // Used for failed saves and failed reloads; never navigates away.
  const msgDialog = document.getElementById("values-error-dialog");
  const msgTitle = document.getElementById("values-error-title");
  const msgSummary = document.getElementById("values-error-summary");
  const msgList = document.getElementById("values-error-list");
  const msgHint = document.getElementById("values-error-hint");
  document.getElementById("values-error-ok").addEventListener("click", () => msgDialog.close());

  function showMessage(title, summary, items, { hint = false, focus = null } = {}) {
    msgTitle.textContent = title;
    msgSummary.textContent = summary;
    msgList.textContent = "";
    items.forEach((text) => {
      const li = document.createElement("li");
      li.textContent = text;
      msgList.append(li);
    });
    msgHint.hidden = !hint;
    msgDialog.showModal();
    msgDialog.addEventListener("close", () => focus && focus.focus(), { once: true });
  }

  // ---------------------------------------------------------------- calendar picker
  const whenDialog = document.getElementById("when-dialog");
  const calDays = document.getElementById("cal-days");
  const calMonth = document.getElementById("cal-month");
  const calTime = document.getElementById("cal-time");
  const monthFmt = new Intl.DateTimeFormat(undefined, { month: "long", year: "numeric" });
  let pickTarget = null;
  let shown = null; // first day of the month on screen
  let picked = null; // selected day

  const weekdayRow = document.getElementById("cal-weekdays");
  for (let i = 0; i < 7; i++) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = new Intl.DateTimeFormat(undefined, { weekday: "narrow" }).format(new Date(2026, 1, 1 + i)); // Feb 1 2026 is a Sunday
    weekdayRow.append(th);
  }

  function renderMonth() {
    calMonth.textContent = monthFmt.format(shown);
    calDays.textContent = "";
    const first = new Date(shown.getFullYear(), shown.getMonth(), 1);
    const daysInMonth = new Date(shown.getFullYear(), shown.getMonth() + 1, 0).getDate();
    let row = document.createElement("tr");
    for (let i = 0; i < first.getDay(); i++) row.append(document.createElement("td"));
    for (let d = 1; d <= daysInMonth; d++) {
      const date = new Date(shown.getFullYear(), shown.getMonth(), d);
      const td = document.createElement("td");
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = d;
      b.className = "cal-day";
      b.setAttribute("aria-label", dayFmt.format(date));
      if (picked && dayKey(picked) === dayKey(date)) b.setAttribute("aria-pressed", "true");
      if (dayKey(new Date()) === dayKey(date)) b.classList.add("today");
      b.addEventListener("click", () => {
        picked = date;
        renderMonth();
      });
      td.append(b);
      row.append(td);
      if (date.getDay() === 6) {
        calDays.append(row);
        row = document.createElement("tr");
      }
    }
    if (row.children.length) calDays.append(row);
  }

  document.getElementById("cal-prev").addEventListener("click", () => {
    shown = new Date(shown.getFullYear(), shown.getMonth() - 1, 1);
    renderMonth();
  });
  document.getElementById("cal-next").addEventListener("click", () => {
    shown = new Date(shown.getFullYear(), shown.getMonth() + 1, 1);
    renderMonth();
  });
  document.getElementById("when-cancel").addEventListener("click", () => whenDialog.close());
  document.getElementById("when-ok").addEventListener("click", () => {
    const [h, m] = (calTime.value || "00:00").split(":").map(Number);
    const date = new Date(picked.getFullYear(), picked.getMonth(), picked.getDate(), h, m);
    pickTarget.value = toLocalText(date);
    pickTarget.dispatchEvent(new Event("input", { bubbles: true })); // as if it had been typed
    whenDialog.close();
    pickTarget.focus();
  });

  // Time text boxes and their 📅 buttons inside root.
  function bindTimeInputs(root) {
    root.querySelectorAll(".when-text").forEach((input) => {
      if (input.dataset.initialIso) input.value = toLocalText(new Date(input.dataset.initialIso));
      input.dataset.shown = input.value; // not worked out again: the time zone may change meanwhile
      input.addEventListener("input", () => syncIso(input));
    });
    root.querySelectorAll(".pick-when").forEach((button) => {
      button.addEventListener("click", () => {
        pickTarget = document.getElementById(button.dataset.for);
        const current = parseLocalText(pickTarget.value);
        picked = current || new Date();
        shown = new Date(picked.getFullYear(), picked.getMonth(), 1);
        calTime.value = current ? `${pad(current.getHours())}:${pad(current.getMinutes())}` : "09:00";
        renderMonth();
        whenDialog.showModal();
      });
    });
  }

  // ---------------------------------------------------------------- delete dialog
  // Deleting something volunteers chose asks what to do with their choices:
  // move them to another item of the same kind, or delete them too.
  const delDialog = document.getElementById("delete-dialog");
  const delMessage = document.getElementById("delete-dialog-message");
  const delTitle = document.getElementById("delete-dialog-title");
  const delReassign = document.getElementById("delete-dialog-reassign");
  const delTarget = document.getElementById("delete-dialog-target");
  const delTargetLabel = document.getElementById("delete-dialog-target-label");
  const delMove = document.getElementById("delete-dialog-move");
  const delCascade = document.getElementById("delete-dialog-cascade");
  let pendingForm = null;

  function enrichmentLabel(type, enrichment) {
    const parts = type.fields
      .map((f) => {
        const v = enrichment.values[f.id];
        if (!v) return null;
        return v.value !== undefined ? v.value : rangeText(new Date(v.start), new Date(v.end), true);
      })
      .filter(Boolean);
    return parts.length ? parts.join(" · ") : "(empty row)";
  }

  function candidates(form) {
    const id = form.dataset.id;
    if (form.dataset.kind === "window") {
      return config.windows
        .filter((w) => w.id !== id)
        .map((w) => {
          const s = new Date(w.start);
          return [w.id, `${dayFmt.format(s)}, ${rangeText(s, new Date(w.end), false)}`];
        });
    }
    if (form.dataset.kind === "row") {
      const type = typeById(form.dataset.typeId);
      return type.enrichments.filter((e) => e.id !== id).map((e) => [e.id, enrichmentLabel(type, e)]);
    }
    return null; // whole enrichment types and columns: delete-with-everything only
  }

  const TEXT = {
    window: (n) => ({
      title: "Delete this window?",
      message: `${n} volunteer${n === 1 ? " has" : "s have"} already offered their time in this window.`,
      label: "Move their offers to",
      cascade: "Delete window and their offers",
    }),
    row: (n) => ({
      title: "Delete this row?",
      message: `${n} volunteer${n === 1 ? " has" : "s have"} already chosen this option.`,
      label: "Move their choices to",
      cascade: "Delete row and their choices",
    }),
    order: () => ({
      title: "Remove drag-and-drop order?",
      message: "This permanently discards your manual order. Volunteers' choices aren't affected.",
      label: "",
      cascade: "Remove it",
    }),
    field: (n, label) => ({
      title: `Delete the ${label} column?`,
      message: `${n} row${n === 1 ? " has a value" : "s have values"} in this column. Deleting it removes those values; volunteers' choices aren't affected.`,
      label: "",
      cascade: "Delete column and its values",
    }),
    type: (n, label) => ({
      title: `Delete ${label}?`,
      message: `${n} volunteer choice${n === 1 ? " uses" : "s use"} this enrichment. Deleting it removes them, along with all its fields and rows.`,
      label: "",
      cascade: "Delete enrichment and their choices",
    }),
  };

  function bindDeleteForms(root) {
    root.querySelectorAll("form.needs-delete-dialog").forEach((form) => {
      form.addEventListener("submit", (event) => {
        const linked = Number(form.dataset.linked || 0);
        if (!linked || form.dataset.confirmed === "1") return; // nothing linked: delete directly
        event.preventDefault();
        pendingForm = form;
        const order = form.dataset.kind === "field" && config.enrichment_types.some(
          (type) => type.fields.some((f) => f.id === form.dataset.id && f.content_type === "row_order"));
        const t = TEXT[order ? "order" : form.dataset.kind](linked, form.dataset.label);
        delTitle.textContent = t.title;
        delMessage.textContent = t.message;
        delCascade.textContent = t.cascade;
        const options = candidates(form);
        delReassign.hidden = options === null;
        if (options !== null) {
          delTargetLabel.textContent = t.label;
          delTarget.textContent = "";
          options.forEach(([value, text]) => {
            const o = document.createElement("option");
            o.value = value;
            o.textContent = text;
            delTarget.append(o);
          });
          delTarget.disabled = delMove.disabled = options.length === 0;
          if (!options.length) {
            const o = document.createElement("option");
            o.textContent = "(nothing else to move them to)";
            delTarget.append(o);
          }
        }
        delDialog.showModal();
      });
    });
  }

  function submitPending(mode) {
    pendingForm.querySelector('input[name="mode"]').value = mode;
    const target = pendingForm.querySelector('input[name="reassign_to"]');
    if (target) target.value = mode === "reassign" ? delTarget.value : "";
    pendingForm.dataset.confirmed = "1";
    delDialog.close();
    pendingForm.requestSubmit();
  }

  delMove.addEventListener("click", () => submitPending("reassign"));
  delCascade.addEventListener("click", () => submitPending("cascade"));
  document.getElementById("delete-dialog-cancel").addEventListener("click", () => delDialog.close());

  // ---------------------------------------------------------------- add field dialog
  const fieldDialog = document.getElementById("add-field-dialog");
  const fieldForm = document.getElementById("add-field-form");
  document.getElementById("add-field-cancel").addEventListener("click", () => fieldDialog.close());

  function openAddField({ typeId, typeName }, rowOrder) {
    fieldForm.action = fieldForm.dataset.actionTemplate.replace("__TYPE__", typeId);
    document.getElementById("add-field-title").textContent = `Add field to ${typeName}`;
    fieldForm.reset();
    document.getElementById("add-field-kind-choice").hidden = rowOrder;
    document.getElementById("add-field-kind").disabled = rowOrder;
    document.getElementById("add-field-kind-order").hidden = !rowOrder;
    document.getElementById("add-field-kind-fixed").disabled = !rowOrder;
    fieldDialog.showModal();
    document.getElementById("add-field-name").focus();
  }

  function bindAddField(root) {
    root.querySelectorAll(".open-add-field").forEach((button) => {
      button.addEventListener("click", () => openAddField(button.dataset, false));
    });
    root.querySelectorAll(".open-add-order").forEach((button) => {
      button.addEventListener("click", () => openAddField(button.dataset, true));
    });
  }

  // ---------------------------------------------------------------- sort priority
  // Saved on Enter or on leaving the box. Anything invalid stays as typed.
  const priorityDialog = document.getElementById("priority-dialog");
  let priorityConfirmed = false;
  document.getElementById("priority-dialog-cancel").addEventListener("click", () => priorityDialog.close());
  document.getElementById("priority-dialog-ok").addEventListener("click", () => {
    priorityConfirmed = true;
    priorityDialog.close();
  });

  function bindPriorities(etype) {
    etype.querySelectorAll(".priority-form").forEach((form) => {
      const input = form.querySelector(".sort-priority");
      const error = form.querySelector(".priority-error");
      let sending = null; // the value already on its way

      function commit() {
        const value = input.value.trim();
        const valid = /^\d+$/.test(value) && Number(value) <= 2147483647;
        error.hidden = valid;
        input.toggleAttribute("aria-invalid", !valid);
        if (!valid || value === sending || Number(value) === Number(input.defaultValue)) return;
        sending = value;
        if (form.dataset.contentType !== "row_order" || Number(value) === 1) {
          form.requestSubmit();
          return;
        }
        priorityConfirmed = false;
        priorityDialog.addEventListener("close", () => {
          if (priorityConfirmed) {
            form.requestSubmit();
          } else {
            sending = null;
            input.value = input.defaultValue;
          }
        }, { once: true });
        priorityDialog.showModal();
      }

      input.addEventListener("change", commit);
      input.addEventListener("input", () => (sending = null));
      input.addEventListener("keydown", (event) => {
        if (event.key !== "Enter") return;
        event.preventDefault(); // commit() does the submitting
        commit();
      });
    });
  }

  // ---------------------------------------------------------------- locking
  // While a type's values are being saved or reloaded, so nothing can be typed
  // that the new copy would replace. Returns the function that unlocks it.
  function lockEtype(etype) {
    const focused = document.activeElement;
    const controls = Array.from(
      etype.querySelectorAll(".etype-body input:not([type=hidden]), .etype-body button, .reload-type"),
    ).filter((control) => !control.disabled);
    controls.forEach((control) => (control.disabled = true));
    return () => {
      controls.forEach((control) => (control.disabled = false));
      // Disabling drops focus. Give it back, unless it has been moved since.
      if (document.activeElement === document.body) focused.focus();
    };
  }

  // ---------------------------------------------------------------- update values
  // Saved in the background so a failure never reloads the page: problems are
  // listed in a dialog and highlighted, and everything typed stays in place.
  function cellInputs(rowId, fieldId) {
    const text = document.querySelector(`input[name="t|${rowId}|${fieldId}"]`);
    if (text) return [text];
    return ["start", "end"]
      .map((part) => document.getElementById(`c-${rowId}-${fieldId}-${part}-text`))
      .filter(Boolean);
  }

  function showProblems(typeId, summary, problems) {
    const type = typeById(typeId);
    const rowNumber = Object.fromEntries(type.enrichments.map((e, i) => [e.id, i + 1]));
    const fieldName = Object.fromEntries(type.fields.map((f) => [f.id, f.name]));
    let first = null;
    const items = problems.map((p) => {
      cellInputs(p.row, p.field).forEach((input) => {
        input.setAttribute("aria-invalid", "true");
        input.closest("td").classList.add("cell-error");
        first = first || input;
      });
      const where = [p.row in rowNumber ? `Row ${rowNumber[p.row]}` : null, fieldName[p.field] || null]
        .filter(Boolean).join(", ");
      return where ? `${where}: ${p.message}` : p.message;
    });
    showMessage("Couldn't save the values", summary, items, { hint: true, focus: first });
  }

  function bindValuesForm(etype) {
    const typeId = etype.dataset.typeId;
    const form = document.getElementById(`values-${typeId}`);
    if (!form) return;
    const body = etype.querySelector(".etype-body");

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      body.querySelectorAll(".cell-error").forEach((td) => td.classList.remove("cell-error"));
      body.querySelectorAll("[aria-invalid]").forEach((el) => el.removeAttribute("aria-invalid"));

      // Times typed in a form we can't read are reported the same way.
      const problems = [];
      body.querySelectorAll(".when-text").forEach((input) => {
        const hidden = document.getElementById(input.dataset.isoTarget);
        if (!hidden || hidden.getAttribute("form") !== form.id) return;
        if (!syncIso(input)) {
          const [, rowId, fieldId, part] = hidden.name.split("|");
          problems.push({ row: rowId, field: fieldId, message: `${part} isn't a date and time (use YYYY-MM-DD HH:MM)` });
        }
      });
      if (problems.length) {
        showProblems(typeId, "Some values need fixing before they can be saved.", problems);
        return;
      }

      const data = new FormData(form); // before locking: disabled fields aren't sent
      const unlock = lockEtype(etype);
      let result = null;
      try {
        const resp = await fetch(new URL(form.getAttribute("action"), window.location.href), {
          method: "POST",
          body: data,
          headers: { Accept: "application/json" },
        });
        result = await resp.json();
      } catch (err) {
        result = null;
      }
      if (result && result.ok) {
        // Still locked: anything typed now would be gone with this page.
        carryEdits();
        // Reload for fresh data and the "Saved" message. If only the #anchor
        // differs, assign() would just scroll, so force a real reload.
        const target = new URL(result.reload, window.location.href);
        if (target.pathname + target.search === window.location.pathname + window.location.search) {
          // Update the address without a navigation, then reload once.
          window.history.replaceState(null, "", target);
          window.location.reload();
        } else {
          window.location.assign(target);
        }
        return;
      }
      unlock();
      if (!result) {
        showProblems(typeId, "The values couldn't be saved: the server didn't respond as expected. "
          + "If you've been signed out, sign in again in another tab, then retry here.", []);
        return;
      }
      showProblems(typeId, result.error, result.problems || []);
    });
  }

  // ---------------------------------------------------------------- reordering rows
  // A row is dragged by its handle, or moved with the arrow keys, and saved as
  // soon as it lands. The page isn't loaded again, so unsaved edits stay put.
  // Rows only move among those of their group: the ones tied on whatever sorts
  // ahead of the manual order.
  const rowsOf = (tbody) => Array.from(tbody.querySelectorAll("tr[data-row-id]"));
  const groupOf = (row) => rowsOf(row.parentNode).filter((r) => r.dataset.group === row.dataset.group);

  function showNumbers(type, values) {
    const field = type.fields.find((f) => f.content_type === "row_order");
    const column = type.fields.indexOf(field) + 1; // after the handle
    type.enrichments.forEach((e) => {
      e.values[field.id] = { value: values[e.id] };
      const row = document.querySelector(`tr[data-row-id="${e.id}"]`);
      row.cells[column].querySelector(".row-order-value").textContent = values[e.id];
    });
  }

  async function saveMove(etype, row) {
    const tbody = row.parentNode;
    const type = typeById(etype.dataset.typeId);
    const data = new FormData();
    data.set("csrf", document.querySelector('input[name="csrf"]').value);
    const group = groupOf(row);
    data.set("previous_id", group[group.indexOf(row) - 1]?.dataset.rowId || "");
    data.set("next_id", group[group.indexOf(row) + 1]?.dataset.rowId || "");
    const url = new URL(`${tbody.dataset.moveBase}${row.dataset.rowId}/move`, window.location.href);

    const handle = row.querySelector(".drag-handle");
    handle.focus(); // moving the row dropped it
    const unlock = lockEtype(etype); // one move at a time
    let result = null;
    try {
      const resp = await fetch(url, { method: "POST", body: data, headers: { Accept: "application/json" } });
      result = await resp.json();
    } catch (err) {
      result = null;
    }
    const order = rowsOf(tbody).map((r) => r.dataset.rowId);
    if (result && result.ok) {
      // "Row N" and the delete dialog's choices go by this order.
      type.enrichments.sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id));
      showNumbers(type, result.values);
      unlock();
    } else if (result) {
      // Out of date: show what's there now, with the reason at the top.
      carryEdits();
      window.history.scrollRestoration = "manual";
      window.location.reload();
    } else {
      // Put the rows back as they were. Reloading could lose the edits.
      type.enrichments.forEach((e) => tbody.append(document.querySelector(`tr[data-row-id="${e.id}"]`)));
      unlock();
      showMessage("Couldn't move the row", "The server didn't respond as expected, so the move may not "
        + "have been saved. If you've been signed out, sign in again in another tab, then try again.", [],
      { focus: handle });
    }
  }

  function dragRow(etype, row, start) {
    const tbody = row.parentNode;
    const original = rowsOf(tbody);
    const following = row.nextElementSibling;
    row.classList.add("dragging");

    // The other rows move around the pointer; the dragged one goes before the
    // first whose middle is below it.
    const onMove = (event) => {
      if (event.pointerId !== start.pointerId) return;
      const others = groupOf(row).filter((r) => r !== row);
      if (!others.length) return;
      const next = others.find((other) => {
        const box = other.getBoundingClientRect();
        return event.clientY < box.top + box.height / 2;
      });
      const before = next || others[others.length - 1].nextElementSibling;
      if (before !== row.nextElementSibling) tbody.insertBefore(row, before);
    };
    const finish = (save) => {
      document.removeEventListener("pointermove", onMove);
      document.removeEventListener("pointerup", onUp);
      document.removeEventListener("pointercancel", onCancel);
      document.removeEventListener("keydown", onKey);
      row.classList.remove("dragging");
      const moved = rowsOf(tbody).some((r, i) => r !== original[i]);
      if (save && moved) saveMove(etype, row);
      else if (moved) tbody.insertBefore(row, following);
    };
    const onUp = (event) => event.pointerId === start.pointerId && finish(true);
    const onCancel = (event) => event.pointerId === start.pointerId && finish(false);
    const onKey = (event) => event.key === "Escape" && finish(false);

    // On the document: moving the row would end a capture by its handle.
    document.addEventListener("pointermove", onMove);
    document.addEventListener("pointerup", onUp);
    document.addEventListener("pointercancel", onCancel);
    document.addEventListener("keydown", onKey);
  }

  function bindRowOrder(etype) {
    etype.querySelectorAll(".drag-handle").forEach((handle) => {
      const row = handle.closest("tr");
      handle.addEventListener("pointerdown", (event) => {
        if (event.button !== 0 || !event.isPrimary) return;
        event.preventDefault(); // no text selection while dragging
        // Touch captures the pointer to the handle; let the events through.
        if (handle.hasPointerCapture(event.pointerId)) handle.releasePointerCapture(event.pointerId);
        dragRow(etype, row, event);
      });
      handle.addEventListener("keydown", (event) => {
        if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
        event.preventDefault(); // not a scroll
        const up = event.key === "ArrowUp";
        const other = up ? row.previousElementSibling : row.nextElementSibling;
        if (!other || other.dataset.group !== row.dataset.group) return;
        row.parentNode.insertBefore(row, up ? other : other.nextElementSibling);
        saveMove(etype, row);
      });
    });
  }

  // ---------------------------------------------------------------- unsaved changes
  // Anything that waits for an Update button is marked while it differs from
  // what the page was loaded with, as on the signup page. Actions that submit
  // immediately, and the forms for new items, have nothing to mark.
  const changeTrackers = new WeakMap(); // each type's block: {markAll, watched}
  let noteCount = 0;

  // What was saved, as of loading the page.
  // The server trims text, and a text box can't hold line breaks.
  const savedText = (input) => input.defaultValue.replace(/[\r\n]/g, "").trim();
  const savedTime = (input) => input.dataset.initialIso;
  const savedChoice = (select) =>
    (Array.from(select.options).find((o) => o.defaultSelected) || select.options[0]).value;

  function textChange(input) {
    const from = savedText(input);
    const to = input.value.trim();
    return from === to ? null : { from, to };
  }

  // Times are compared as displayed, so typing one differently isn't a change.
  function timeChange(input) {
    const { shown: from, initialIso: iso } = input.dataset;
    const to = input.value.trim();
    const typed = parseLocalText(to);
    const same = to === from || (typed !== null
      && ((!typed.getSeconds() && toLocalText(typed) === from) || typed.getTime() === new Date(iso).getTime()));
    return same ? null : { from, to };
  }

  function choiceChange(select) {
    const from = savedChoice(select);
    return select.value === from ? null : { from, to: select.value };
  }

  function changeLine(kind, text) {
    const line = document.createElement("span");
    line.className = kind;
    line.textContent = text;
    return line;
  }

  function bindChangeMarks(etype) {
    const body = etype.querySelector(".etype-body");
    const summary = document.createElement("span");
    summary.className = "badge unsaved unsaved-summary";
    summary.textContent = "Unsaved changes";
    summary.hidden = true;
    etype.querySelector("h3").after(summary); // shown while collapsed (see style.css)

    const typeId = etype.dataset.typeId;
    const watched = [];
    // ids: the type, row and field it belongs to, as far as they apply.
    function watch(control, { ids, part = "", changeOf, savedOf, placeNote }) {
      const note = document.createElement("p");
      note.className = "change-note";
      note.id = `change-note-${++noteCount}`;
      note.hidden = true;
      placeNote(note);
      control.setAttribute("aria-describedby", note.id);

      const mark = () => {
        const change = changeOf(control);
        const lines = [];
        if (change && change.from) lines.push(changeLine("unsaved-remove", change.from));
        if (change && change.to) lines.push(changeLine("unsaved-add", change.to));
        note.replaceChildren(...lines);
        note.hidden = !lines.length;
        control.classList.toggle("unsaved", Boolean(change));
      };
      const onEdit = () => {
        mark();
        summary.hidden = !body.querySelector(".unsaved");
      };
      control.addEventListener("input", onEdit);
      control.addEventListener("change", onEdit);
      watched.push({ key: [...ids, part].join("|"), ids, part, control, changeOf, savedOf, mark });
    }

    const header = etype.querySelector(".etype-header");
    watch(header.querySelector('select[name="volunteer_interaction"]'), {
      ids: [typeId],
      changeOf: choiceChange,
      savedOf: savedChoice,
      placeNote: (note) => header.append(note),
    });
    body.querySelectorAll('input[name^="t|"]').forEach((input) => {
      const [, rowId, fieldId] = input.name.split("|");
      watch(input, {
        ids: [typeId, rowId, fieldId],
        changeOf: textChange,
        savedOf: savedText,
        placeNote: (note) => input.after(note),
      });
    });
    body.querySelectorAll(".when-text").forEach((input) => {
      const [, rowId, fieldId, part] = document.getElementById(input.dataset.isoTarget).name.split("|");
      watch(input, {
        ids: [typeId, rowId, fieldId],
        part,
        changeOf: timeChange,
        savedOf: savedTime,
        placeNote: (note) => input.closest(".cal-part").after(note),
      });
    });

    const markAll = () => {
      watched.forEach((item) => item.mark());
      summary.hidden = !body.querySelector(".unsaved");
    };
    changeTrackers.set(etype, { markAll, watched });
    markAll();
  }

  // Going back to the page, the browser may put edits back without any event.
  window.addEventListener("pageshow", () => {
    document.querySelectorAll(".etype").forEach((etype) => changeTrackers.get(etype).markAll());
  });

  // ---------------------------------------------------------------- carrying edits over
  // Immediate actions show their result by loading the page again. What hasn't
  // been submitted is put aside as the page goes and put back on the next one,
  // unless it was changed on the server meanwhile: then the server's value is
  // shown, and a message says what was typed.
  // Reload Details and the user's own reload still discard edits.
  const CARRY_KEY = `configure-carried:${config.event.id}:${document.getElementById("config-data").dataset.user}`;
  const DRAFT_IDS = ["window-start", "window-end", "new-type-name", "new-type-interaction"];
  let carrying = false;
  const deleting = []; // ids being deleted here: edits to those can go quietly
  const sent = new WeakMap(); // control: its value when its form was last submitted
  const confirmed = new WeakMap(); // control: that value, once the server has taken it

  const allWatched = () =>
    Array.from(document.querySelectorAll(".etype")).flatMap((etype) => changeTrackers.get(etype).watched);

  function editLabel({ ids: [typeId, rowId, fieldId], part }) {
    const type = typeById(typeId);
    if (!rowId) return `${type.name} › volunteer interaction`;
    const row = type.enrichments.find((e) => e.id === rowId);
    const field = type.fields.find((f) => f.id === fieldId);
    return [type.name, row && enrichmentLabel(type, row), field && `${field.name} ${part}`.trim()]
      .filter(Boolean).join(" › ");
  }

  function stashEdits() {
    const edits = [];
    allWatched().forEach((item) => {
      const { key, ids, control, changeOf, savedOf } = item;
      const to = control.value;
      const wasSent = confirmed.has(control);
      // Once sent, it's an edit if it has changed again, even to what it was before.
      if (wasSent ? to === confirmed.get(control) : !changeOf(control)) return;
      const from = wasSent ? confirmed.get(control) : savedOf(control);
      edits.push({ key, ids, from, to, label: editLabel(item) });
    });
    const drafts = DRAFT_IDS
      .map((id) => document.getElementById(id))
      .filter((control) => control.value && control.value !== confirmed.get(control))
      .map((control) => [control.id, control.value]);
    try {
      sessionStorage.setItem(CARRY_KEY, JSON.stringify({ edits, drafts, deleting }));
    } catch (e) {
      /* storage unavailable: the action still works, but edits aren't carried */
    }
  }

  // Now, and again on the way out to catch what's typed in between.
  function carryEdits() {
    carrying = true;
    stashEdits();
  }

  function restoreEdits() {
    let carried = null;
    try {
      carried = JSON.parse(sessionStorage.getItem(CARRY_KEY));
      sessionStorage.removeItem(CARRY_KEY); // only for the one load
    } catch (e) {
      return;
    }
    if (!carried) return;

    const here = new Map(allWatched().map((item) => [item.key, item]));
    const dropped = [];
    carried.edits.forEach(({ key, ids, from, to, label }) => {
      const entered = to.trim() ? `you entered “${to.trim()}”` : "you cleared it";
      const item = here.get(key);
      if (!item) {
        const wanted = to.trim() && !ids.some((id) => carried.deleting.includes(id));
        if (wanted) dropped.push(`${label}: ${entered}; it was deleted`);
        return;
      }
      const { control, changeOf, savedOf } = item;
      const shown = control.value;
      control.value = to;
      if (!changeOf(control)) {
        control.value = shown; // it's what is saved now
      } else if (savedOf(control) !== from) {
        control.value = shown;
        dropped.push(`${label}: ${entered}; it's now ${shown ? `“${shown}”` : "empty"}`);
      } else {
        control.dispatchEvent(new Event("input", { bubbles: true }));
      }
    });
    carried.drafts.forEach(([id, value]) => {
      const control = document.getElementById(id);
      control.value = value;
      control.dispatchEvent(new Event("input", { bubbles: true }));
    });

    if (dropped.length) {
      showMessage("Some unsaved changes weren't kept", "These were changed or deleted by someone else, "
        + "so the page shows what's saved now. What you entered is listed here in case you still need it.", dropped);
    }
  }

  // On the window, so this runs after every handler that could cancel the submit.
  window.addEventListener("submit", (event) => {
    const form = event.target;
    form.querySelectorAll("input:not([type=hidden]), select").forEach((control) => sent.set(control, control.value));
    // Deletes are ordinary posts: the page is on its way out.
    if (!event.defaultPrevented && form.matches(".needs-delete-dialog")) {
      deleting.push(form.dataset.id);
      carryEdits();
    }
  });

  document.addEventListener("background-form-done", ({ detail: { form, url } }) => {
    // Sent elsewhere (say, to sign in again), it may not have been saved.
    if (new URL(url, window.location.href).pathname === window.location.pathname) {
      form.querySelectorAll("input:not([type=hidden]), select").forEach((control) => {
        if (sent.has(control)) confirmed.set(control, sent.get(control));
      });
    }
    carryEdits();
  });

  // Choosing an organization loads this page again too (admin.js).
  const orgPicker = document.querySelector(".org-picker select");
  if (orgPicker) orgPicker.addEventListener("change", carryEdits);

  window.addEventListener("pagehide", () => {
    if (carrying) stashEdits();
  });
  // Back to a page frozen as it was leaving: it's out of date and may be locked.
  window.addEventListener("pageshow", (event) => {
    if (event.persisted && carrying) window.location.reload();
  });

  // ---------------------------------------------------------------- expand / collapse
  const OPEN_KEY = "configure-open-types:" + config.event.id;
  let remembered = [];
  try {
    remembered = JSON.parse(sessionStorage.getItem(OPEN_KEY) || "[]");
  } catch (e) {
    remembered = [];
  }

  function setOpen(etype, open) {
    const twisty = etype.querySelector(".twisty");
    etype.querySelector(".etype-body").hidden = !open;
    etype.querySelector(".reload-type").hidden = !open; // only offered while expanded
    twisty.setAttribute("aria-expanded", String(open));
    twisty.textContent = open ? "▾" : "▸";
    etype.querySelectorAll(".keep-open").forEach((i) => (i.value = open ? etype.dataset.typeId : ""));
  }

  function saveOpen() {
    const ids = Array.from(document.querySelectorAll(".etype"))
      .filter((e) => !e.querySelector(".etype-body").hidden)
      .map((e) => e.dataset.typeId);
    try {
      sessionStorage.setItem(OPEN_KEY, JSON.stringify(ids));
    } catch (e) {
      /* storage unavailable: open state just isn't remembered */
    }
  }

  // ---------------------------------------------------------------- reload details
  // Replaces one type's block (header controls, fields and rows) with what the
  // server has now, discarding unsaved edits in that type only.
  async function reloadType(etype) {
    const typeId = etype.dataset.typeId;
    const button = etype.querySelector(".reload-type");
    const unlock = lockEtype(etype);
    let doc = null;
    try {
      const url = new URL(window.location.href);
      url.hash = "";
      url.searchParams.set("open", typeId);
      const resp = await fetch(url, { headers: { Accept: "text/html" } });
      if (resp.ok) doc = new DOMParser().parseFromString(await resp.text(), "text/html");
    } catch (err) {
      doc = null;
    }
    const fresh = doc && doc.getElementById(`type-${typeId}`);
    const freshConfig = doc && doc.getElementById("config-data");
    if (!doc || !freshConfig) {
      unlock();
      showMessage("Couldn't reload", "The latest details couldn't be loaded. If you've been signed out, "
        + "sign in again in another tab, then try again. Your edits are still on the page.", [], { focus: button });
      return;
    }
    const latest = JSON.parse(freshConfig.textContent);
    const index = config.enrichment_types.findIndex((t) => t.id === typeId);
    if (!fresh) {
      // Deleted elsewhere since this page loaded.
      config.enrichment_types.splice(index, 1);
      etype.remove();
      saveOpen();
      showMessage("Enrichment no longer exists", "It was deleted since this page was loaded.", []);
      return;
    }
    config.enrichment_types[index] = latest.enrichment_types.find((t) => t.id === typeId);
    const replacement = document.importNode(fresh, true);
    etype.replaceWith(replacement);
    initEtype(replacement, true);
    saveOpen();
    replacement.querySelector(".reload-type").focus();
  }

  function initEtype(etype, open) {
    setOpen(etype, open);
    const body = etype.querySelector(".etype-body");
    etype.querySelector(".twisty").addEventListener("click", () => {
      setOpen(etype, body.hidden);
      saveOpen();
    });
    etype.querySelector(".reload-type").addEventListener("click", () => reloadType(etype));
    bindTimeInputs(etype);
    bindDeleteForms(etype);
    bindAddField(etype);
    bindValuesForm(etype);
    bindRowOrder(etype);
    bindPriorities(etype);
    bindChangeMarks(etype); // after bindTimeInputs has filled the times in
  }

  // ---------------------------------------------------------------- page setup
  // Windows: sorted by the server; add a day heading before the first window of each day.
  let lastDay = null;
  document.querySelectorAll(".window-row").forEach((row) => {
    const start = new Date(row.dataset.start);
    const end = new Date(row.dataset.end);
    row.querySelector(".window-time").textContent = rangeText(start, end, false);
    if (dayKey(start) !== lastDay) {
      lastDay = dayKey(start);
      const heading = document.createElement("li");
      heading.className = "day-heading";
      heading.textContent = dayFmt.format(start);
      row.parentNode.insertBefore(heading, row);
    }
  });

  const windowsSection = document.getElementById("windows");
  bindTimeInputs(windowsSection);
  bindDeleteForms(windowsSection);
  // Add Window: convert both times, refuse to submit if either is invalid.
  windowsSection.querySelectorAll("form.add-window").forEach((form) => {
    form.addEventListener("submit", (event) => {
      let ok = true;
      form.querySelectorAll(".when-text").forEach((input) => {
        if (!syncIso(input)) {
          ok = false;
          input.reportValidity();
        }
      });
      if (!ok) event.preventDefault();
    });
  });

  document.querySelectorAll(".etype").forEach((etype) => {
    const open = etype.querySelector(".etype-body").dataset.initiallyOpen === "true"
      || remembered.includes(etype.dataset.typeId);
    initEtype(etype, open);
  });
  saveOpen();
  restoreEdits();
})();
