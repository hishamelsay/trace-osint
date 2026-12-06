/* Live progress, this screen only. No framework. Existing SSE events: snapshot, progress, done, heartbeat.
   The stream is advisory (bounded queue, may drop events). On "done", or when the stream is lost,
   the script re-reads /progress, which comes from the database.
   Every user-facing string comes from #i18n (i18n/en.py, the "js" dict), never from here. */
(function () {
  "use strict";
  var root = document.getElementById("live");
  if (!root || !window.EventSource) { return; }
  var base = root.dataset.api + "/investigations/" + encodeURIComponent(root.dataset.investigation);
  var reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  var STALE_MS = 45000; // must exceed the server heartbeat interval
  var lastEvent = Date.now(), finished = false, errors = 0;

  var T = {};
  try { T = JSON.parse(document.getElementById("i18n").textContent) || {}; } catch (e) { T = {}; }
  function t(k, vars) {
    var s = T[k] || "";
    if (vars) { Object.keys(vars).forEach(function (n) { s = s.split("{" + n + "}").join(String(vars[n])); }); }
    return s;
  }

  function el(id) { return document.getElementById(id); }

  // The counted noun, in the form this language prints it. English has two forms and
  // Arabic four: one, two, three to ten, and eleven and up. The forms come from the
  // catalogue (#i18n), so the script never composes a word of its own.
  function counted(noun, n) {
    var forms = T[noun + "_forms"] || [];
    if (!forms.length) { return String(n); }
    var lang = (document.documentElement.getAttribute("lang") || "en").toLowerCase();
    var word;
    if (lang === "ar") {
      if (n === 1) { return forms[0]; }
      if (n === 2) { return forms[1]; }
      word = (n >= 3 && n <= 10) ? forms[2] : forms[3];
    } else {
      word = n === 1 ? forms[0] : forms[1];
    }
    return word ? n + " " + word : String(n);
  }
  function setText(id, v) { var e = el(id); if (e) { e.textContent = v; } }
  function conn(state, text) { var e = el("conn"); if (e) { e.dataset.state = state; e.textContent = text; } }

  // Counter easing as in the brief: 250 ms, ease-out cubic. Skipped under reduced motion.
  function tween(id, to) {
    var e = el(id); if (!e) { return; }
    var from = parseInt(e.textContent, 10) || 0;
    if (reduce || from === to) { e.textContent = to; return; }
    var t0 = null;
    function step(ts) {
      if (t0 === null) { t0 = ts; }
      var p = Math.min((ts - t0) / 250, 1), k = 1 - Math.pow(1 - p, 3);
      e.textContent = Math.round(from + (to - from) * k);
      if (p < 1) { requestAnimationFrame(step); }
    }
    requestAnimationFrame(step);
  }

  function pill(status) {
    var cls = status === "running" ? "pill" : status === "completed" ? "pill done" :
              status === "failed" ? "pill err" : "pill warn";
    var key = status === "running" ? "pill_running" : status === "completed" ? "pill_completed" :
              status === "cancelled" ? "pill_cancelled" : status === "failed" ? "pill_failed" : "pill_pending";
    var h = el("live-pill"); if (h) { h.innerHTML = ""; var s = document.createElement("span"); s.className = cls; s.textContent = t(key); h.appendChild(s); }
  }

  function render(p) {
    tween("n-done", p.completed_tasks); setText("n-total", p.total_tasks);
    setText("n-pct", p.progress_percent);
    tween("n-ok", p.successful_tasks); tween("n-failed", p.failed_tasks);
    tween("n-interrupted", p.interrupted_tasks || 0); tween("n-cancelled", p.cancelled_tasks);
    setText("n-current", p.current_source || t("none_yet"));
    var f = el("meter-fill"); if (f) { f.style.width = p.progress_percent + "%"; }
    var m = el("meter"); if (m) { m.setAttribute("aria-valuenow", p.progress_percent); }
    pill(p.status);
  }

  function ended(p) {
    finished = true;
    var bad = p.failed_tasks + p.cancelled_tasks + (p.interrupted_tasks || 0);
    var line = el("status-line");
    if (line) {
      line.textContent = (p.status === "completed" && p.total_tasks === 0)
        ? t("nothing_head") + " " + t("nothing_body")
        : t("ended_complete", { ok: p.successful_tasks, bad: bad, total_phrase: counted("check", p.total_tasks) });
      if (p.status !== "completed") { line.textContent = t("ended_early") + line.textContent; }
    }
    var banner = el("live-banner"), head = el("live-banner-head"), body = el("live-banner-body");
    var nothing = p.total_tasks === 0;
    // A run that asked nobody anything is neither in progress nor partial: it says so, in
    // the words the page was rendered with, and never claims a run is still going.
    if (nothing && p.status === "completed") {
      if (banner) { banner.hidden = false; }
      if (head) { head.textContent = t("nothing_head"); }
      if (body) { body.textContent = " " + t("nothing_body"); }
    }
    else if (p.status === "completed" && bad === 0) { if (banner) { banner.hidden = true; } }
    else {
      if (banner) { banner.hidden = false; }
      if (head) {
        head.textContent = p.status === "completed"
          ? t(bad === 1 ? "banner_noanswer_one" : "banner_noanswer_other", { bad: bad })
          : t("banner_early");
      }
      if (body) {
        body.textContent = " " + (p.status === "completed"
          ? t("banner_noanswer_body", { failed: p.failed_tasks, interrupted: p.interrupted_tasks || 0, cancelled: p.cancelled_tasks })
          : t("banner_notneg"));
      }
    }
    conn("closed", t("finished_note"));
  }

  function reread(thenEnd, thenSettle) {
    fetch(base + "/progress", { headers: { "Accept": "application/json" } })
      .then(function (r) { if (!r.ok) { throw new Error(r.status); } return r.json(); })
      .then(function (p) { render(p); if (thenEnd) { ended(p); } if (thenSettle) { thenSettle(); } })
      .catch(function () { conn("lost", t("lost")); if (thenSettle) { thenSettle(); } });
  }

  // One last read of this page, once. The per-check rows and the breach panel are rendered
  // by the server only after the run has ended, and the stream carries counters, not rows.
  // It replaces the screen's contents in place and stops there: no reload, so the page
  // does not flash, lose its scroll position or start over, and nothing runs afterwards.
  function settle() {
    fetch(window.location.href, { headers: { "Accept": "text/html" }, cache: "no-store" })
      .then(function (r) { if (!r.ok) { throw new Error(r.status); } return r.text(); })
      .then(function (html) {
        var fresh = new DOMParser().parseFromString(html, "text/html").getElementById("live");
        var here = el("live");
        if (fresh && here) { here.innerHTML = fresh.innerHTML; }
      })
      .catch(function () { /* the numbers already on screen are the stored ones */ });
  }

  var es = new EventSource(base + "/events");
  es.addEventListener("open", function () { lastEvent = Date.now(); errors = 0; conn("open", t("waiting")); });
  ["snapshot", "progress"].forEach(function (n) {
    es.addEventListener(n, function (ev) {
      lastEvent = Date.now(); errors = 0;
      try { render(JSON.parse(ev.data)); conn("open", t("connected")); } catch (e) { /* ignore a bad frame */ }
    });
  });
  es.addEventListener("heartbeat", function () { lastEvent = Date.now(); conn("open", t("connected_waiting")); });
  es.addEventListener("done", function (ev) {
    lastEvent = Date.now();
    try { render(JSON.parse(ev.data)); } catch (e) { /* fall through to the re-read */ }
    es.close();
    // The run is over: the stream is closed, the staleness timer stops, and nothing else is
    // scheduled. The page settles once and stays as it is.
    clearInterval(staleTimer);
    reread(true, settle);
  });
  es.onerror = function () {
    if (finished) { return; }
    errors += 1;
    // First few retries are a hiccup; after that say plainly that the stream is lost and keep the data.
    if (errors <= 3) { conn("hiccup", t("hiccup")); }
    else { conn("lost", t("lost")); }
    reread(false);
  };
  var staleTimer = setInterval(function () {
    if (!finished && Date.now() - lastEvent > STALE_MS) {
      conn("lost", t("stale", { s: Math.round((Date.now() - lastEvent) / 1000) }));
    }
  }, 5000);
})();
