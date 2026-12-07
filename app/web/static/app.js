/* Shared behaviour: theme toggle, header border, copy link, delete, result filter chips,
   and (home only) the search card and parallax. No framework, no build step.
   Every user-facing string comes from #i18n (i18n/en.py, the "js" dict), never from here. */
(function () {
  "use strict";
  var doc = document, root = doc.documentElement;
  var reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  function $(s, c) { return (c || doc).querySelector(s); }
  function $$(s, c) { return Array.prototype.slice.call((c || doc).querySelectorAll(s)); }

  var T = {};
  try { T = JSON.parse(doc.getElementById("i18n").textContent) || {}; } catch (e) { T = {}; }
  function t(k, vars) {
    var s = T[k] || "";
    if (vars) { Object.keys(vars).forEach(function (n) { s = s.split("{" + n + "}").join(String(vars[n])); }); }
    return s;
  }

  // theme (the pre-paint script in <head> already set the attribute)
  var tog = $("#theme-toggle");
  if (tog) { tog.addEventListener("click", function () {
    var next = root.getAttribute("data-theme") === "light" ? "dark" : "light";
    root.setAttribute("data-theme", next);
    try { localStorage.setItem("th-theme", next); } catch (e) {}
  }); }

  // header gains a border after 4px of scroll; home parallax
  var site = $("#site"), hero = $("#hero");
  function onScroll() {
    var y = window.scrollY || 0;
    if (site) { site.classList.toggle("scrolled", y > 4); }
    if (hero && !reduce) {
      var p = Math.min(y, 600);
      hero.style.transform = "translate3d(0," + (p * 0.06) + "px,0)";
      var bg = $(".hero-bg", hero); if (bg) { bg.style.transform = "translate3d(0," + (p * -0.12) + "px,0)"; }
    }
  }
  window.addEventListener("scroll", onScroll, { passive: true }); onScroll();

  // copy link, with feedback and no toast library
  doc.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-copy]");
    if (!b) { return; }
    var v = b.getAttribute("data-copy"), old = b.textContent;
    var done = function () { b.textContent = t("copied"); setTimeout(function () { b.textContent = old; }, 1400); };
    if (navigator.clipboard) { navigator.clipboard.writeText(v).then(done, function () { b.textContent = t("copy_failed"); }); }
    else { b.textContent = t("copy_failed"); }
  });

  // delete: DELETE /investigations/{id}; the audit log keeps a tombstone
  doc.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-delete]");
    if (!b) { return; }
    if (!window.confirm(t("delete_confirm"))) { return; }
    fetch(b.getAttribute("data-api") + "/investigations/" + encodeURIComponent(b.getAttribute("data-delete")), { method: "DELETE" })
      .then(function (r) { if (!r.ok) { throw new Error(); } window.location.reload(); })
      .catch(function () { b.textContent = t("delete_failed"); });
  });

  // filter chips on the report
  var chips = $("#chips");
  if (chips) {
    chips.addEventListener("click", function (e) {
      var c = e.target.closest(".chip"); if (!c) { return; }
      $$(".chip", chips).forEach(function (x) { x.setAttribute("aria-selected", x === c ? "true" : "false"); });
      var f = c.getAttribute("data-f"), cat = c.getAttribute("data-cat"), shown = 0;
      $$("#results .item").forEach(function (li) {
        var o = li.getAttribute("data-o");
        var ok = cat ? (o === "found" && li.getAttribute("data-cat") === cat) : (!f || f === "all" || f === o);
        li.hidden = !ok; if (ok) { shown += 1; }
      });
      $$("#results [data-sec]").forEach(function (h) {
        var list = $("[data-sec-list='" + h.getAttribute("data-sec") + "']");
        var any = list && $$(".item", list).some(function (li) { return !li.hidden; });
        h.hidden = !any; if (list) { list.hidden = !any; }
      });
      var none = $("#no-rows"); if (none) { none.hidden = shown !== 0; }
    });
  }

  // search card (home only)
  var form = $("#scan-form"); if (!form) { return; }
  var input = $("#target"), tag = $("#kind-tag"), note = $("#kind-note"), err = $("#form-err"), go = $("#go");
  var supported = (form.getAttribute("data-kinds") || "").split(",").filter(Boolean);

  // Advisory only: the server normalises and validates. The tag shows what will be sent.
  function detect(v) {
    v = v.trim(); if (!v) { return null; }
    if (/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v)) { return "email"; }
    // A number is a number whether it was typed with its country code or the way it is
    // written locally: an Egyptian mobile is 11 digits starting 010, 011, 012 or 015.
    // Typed into the one box, it was read as a username and checked against every
    // platform, which is a scan of a handle nobody has rather than an analysis of a
    // number. The server normalises it and rejects one that cannot be parsed.
    if (/^\+[\d\s().-]{6,}$/.test(v)) { return "phone"; }
    if (/^0\d{9,10}$/.test(v.replace(/[\s().-]/g, ""))) { return "phone"; }
    return "username";
  }
  function refresh() {
    var k = detect(input.value);
    tag.hidden = !k; tag.textContent = k ? t("k_" + k) : "";
    note.hidden = !(k && supported.indexOf(k) === -1);
  }
  input.addEventListener("input", refresh); refresh();

  // platform selection
  var plats = $("#plats");
  function platCount() {
    var all = $$("input[name=source]", form), on = all.filter(function (x) { return x.checked; });
    var c = $("#plats-count"); if (c) { c.textContent = on.length === all.length ? t("plats_all", { n: all.length }) : t("plats_some", { n: on.length, total: all.length }); }
  }
  if (plats) {
    plats.addEventListener("change", platCount);
    [["#plats-all", true], ["#plats-none", false]].forEach(function (p) {
      var a = $(p[0]); if (a) { a.addEventListener("click", function (e) { e.preventDefault(); $$("input[name=source]", form).forEach(function (x) { x.checked = p[1]; }); platCount(); }); }
    });
  }

  var consent = $("#consent"), consentLine = consent ? consent.closest(".consent-line") : null;
  // The alert is looked up once, but a page whose markup predates it must still be able
  // to say what went wrong: an element that is missing is created inside the form rather
  // than throwing a TypeError that kills the handler and leaves the button looking live.
  function alertBox() {
    if (!err) {
      err = doc.createElement("p");
      err.id = "form-err"; err.className = "err"; err.setAttribute("role", "alert");
      form.appendChild(err);
    }
    return err;
  }
  function say(m) {
    err = alertBox();
    err.textContent = m || "";
    // The alert is filled, so it is on the page: bring it into view. A refusal a phone
    // never scrolled to is the same as no refusal at all.
    if (m && err.scrollIntoView) { try { err.scrollIntoView({ block: "nearest" }); } catch (e) {} }
  }
  // A refusal is an answer, so the button answers: it goes down and stays down until the
  // reader changes something. Leaving it live after a refusal is the bug this fixes - it
  // looked like the press did nothing at all.
  function refuse(m, where) {
    say(m);
    go.disabled = true;
    if (consentLine) { consentLine.classList.toggle("needs-consent", where === "consent"); }
    if (where === "consent" && consent) { consent.focus(); }
    else if (where === "target") { input.focus(); }
  }
  // Any change to what the refusal was about makes the button usable again.
  function allow() {
    if (!go.disabled) { return; }
    go.disabled = false; say("");
    if (consentLine) { consentLine.classList.remove("needs-consent"); }
  }
  input.addEventListener("input", allow);
  if (consent) { consent.addEventListener("change", allow); }
  function apiError(r, body) {
    var m = body && body.error && body.error.message;
    return m || t("server_refused");
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault(); say("");
    var value = input.value.trim(), kind = detect(value);
    if (!value) { refuse(t("type_first"), "target"); return; }
    if (!consent.checked) { refuse(t("tick_consent"), "consent"); return; }
    // Nothing can answer for this kind: refuse before a run exists, rather than
    // creating one that asks nobody anything and then reporting "complete". Nothing is
    // asked of the reader here - typing again does not make a phone number a username.
    if (supported.length && supported.indexOf(kind) === -1) { refuse(t("kind_blocked", { kind: kind })); return; }
    var api = form.getAttribute("data-api");
    var body = { targets: [{ kind: kind, value: value }], consent: true };
    var label = form.elements["label"].value.trim(), op = form.elements["operator"].value.trim();
    if (label) { body.label = label; } if (op) { body.operator = op; }
    var all = $$("input[name=source]", form), on = all.filter(function (x) { return x.checked; });
    if (all.length) {
      if (!on.length) { refuse(t("pick_platform")); return; }
      if (on.length !== all.length) { body.sources = on.map(function (x) { return x.value; }); }
    }
    go.disabled = true;
    var json = { "Content-Type": "application/json" };
    fetch(api + "/investigations", { method: "POST", headers: json, body: JSON.stringify(body) })
      .then(function (r) { return r.json().then(function (b) { if (!r.ok) { throw new Error(apiError(r, b)); } return b; }); })
      .then(function (inv) {
        return fetch(api + "/investigations/" + encodeURIComponent(inv.id) + "/run", { method: "POST" })
          .then(function (r) { return r.json().then(function (b) { if (!r.ok) { throw new Error(apiError(r, b)); } return inv; }); });
      })
      .then(function (inv) { window.location.href = "/investigations/" + encodeURIComponent(inv.id) + "/live"; })
      .catch(function (ex) {
        // The reason goes to the console as well as to the reader: a report of "nothing
        // happens" is answerable in one look when the page has already said why.
        if (window.console && console.error) { console.error("scan could not start", ex); }
        refuse(ex && ex.message ? ex.message : t("cannot_reach"));
        // A failure that was not about the reader's input releases itself, so a transient
        // one does not leave the card's only button down until the page is reloaded.
        window.setTimeout(allow, 4000);
      });
  });
})();
