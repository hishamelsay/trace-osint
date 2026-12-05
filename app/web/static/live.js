/* Live progress for one screen. No framework, no build step.
   Consumes the existing SSE route: snapshot, progress, done, heartbeat.
   The stream is advisory (bounded queue, drops oldest). On "done", or if the
   stream dies, the script re-reads /progress, which comes from the database. */
(function () {
  "use strict";
  var root = document.getElementById("live");
  if (!root || !window.EventSource) { return; }

  var id = root.dataset.investigation;
  var api = root.dataset.api;
  var base = api + "/investigations/" + encodeURIComponent(id);
  var STALE_MS = 45000; // longer than the server heartbeat; adjust to its setting
  var lastEvent = Date.now();
  var finished = false;

  function el(name) { return document.getElementById(name); }
  function setText(name, value) { var e = el(name); if (e) { e.textContent = value; } }

  function setConn(state, text) {
    var e = el("conn");
    if (!e) { return; }
    e.dataset.state = state;
    e.textContent = text;
  }

  function render(p) {
    setText("n-done", p.completed_tasks);
    setText("n-total", p.total_tasks);
    setText("n-pct", p.progress_percent);
    setText("n-ok", p.successful_tasks);
    setText("n-failed", p.failed_tasks);
    setText("n-interrupted", p.interrupted_tasks || 0);
    setText("n-cancelled", p.cancelled_tasks);
    setText("n-current", p.current_source || "none yet");
    var fill = el("meter-fill");
    if (fill) { fill.style.width = p.progress_percent + "%"; }
    var st = el("live-status");
    if (st) { st.textContent = String(p.status).toUpperCase(); st.className = "rs rs-" + p.status; }
  }

  function showEnded(p) {
    finished = true;
    var head = el("live-banner-head");
    var body = el("live-banner-body");
    var partial = p.status !== "completed" ||
      p.failed_tasks > 0 || p.cancelled_tasks > 0 || (p.interrupted_tasks || 0) > 0;
    if (head) {
      head.textContent = p.status === "completed" && !partial ? "Run finished." :
        p.status === "completed" ? "Run finished, but some checks gave no answer." :
        "Run ended early, results are partial.";
    }
    if (body) {
      body.textContent = partial
        ? " " + (p.failed_tasks + p.cancelled_tasks + (p.interrupted_tasks || 0)) +
          " check(s) failed, were interrupted or cancelled. They are not negative results."
        : "";
    }
    setConn("closed", "Stream closed. Final numbers were read from the stored record.");
  }

  function reread(thenEnd) {
    // Authoritative copy from the database.
    fetch(base + "/progress", { headers: { "Accept": "application/json" } })
      .then(function (r) { if (!r.ok) { throw new Error(r.status); } return r.json(); })
      .then(function (p) { render(p); if (thenEnd) { showEnded(p); } })
      .catch(function () {
        setConn("lost", "Could not read the stored progress. The numbers above may be stale. Reload the page.");
      });
  }

  var es = new EventSource(base + "/events");

  es.addEventListener("open", function () {
    lastEvent = Date.now();
    setConn("open", "Live stream connected.");
  });
  ["snapshot", "progress"].forEach(function (name) {
    es.addEventListener(name, function (ev) {
      lastEvent = Date.now();
      try { render(JSON.parse(ev.data)); } catch (e) { /* ignore a malformed frame */ }
      setConn("open", "Live stream connected.");
    });
  });
  es.addEventListener("heartbeat", function () {
    lastEvent = Date.now();
    setConn("open", "Live stream connected. Waiting for the next check to finish.");
  });
  es.addEventListener("done", function (ev) {
    lastEvent = Date.now();
    try { render(JSON.parse(ev.data)); } catch (e) { /* fall through to the re-read */ }
    es.close();
    reread(true);
    // Per-check rows only exist after the tasks route does; reload to pick them up.
    setTimeout(function () { if (el("tasks")) { window.location.reload(); } }, 1500);
  });
  es.onerror = function () {
    if (finished) { return; }
    // EventSource retries by itself. Say so, and do not pretend the numbers are current.
    setConn("lost", "Live stream interrupted. Numbers may be behind. Retrying; the run continues on the server.");
    reread(false);
  };

  setInterval(function () {
    if (!finished && Date.now() - lastEvent > STALE_MS) {
      setConn("lost", "No update for " + Math.round((Date.now() - lastEvent) / 1000) +
        " seconds. Numbers may be behind. The run may still be going.");
    }
  }, 5000);
})();
