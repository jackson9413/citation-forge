"use strict";

var state = { review: null, meta: null, tab: "findings" };

function $(id) { return document.getElementById(id); }

function esc(text) {
  if (text === null || text === undefined) { return ""; }
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function setStatus(msg, kind) {
  var el = $("status");
  el.textContent = msg || "";
  el.className = "status" + (kind ? " " + kind : "");
}

function option(value, label) {
  return '<option value="' + esc(value) + '">' + esc(label) + "</option>";
}

function verdictClass(verdict) {
  if (verdict === "citation_ready") { return "v-good"; }
  if (verdict === "minor_fixes") { return "v-good"; }
  if (verdict === "needs_attention") { return "v-warn"; }
  return "v-bad";
}

function scoreColor(score) {
  if (score >= 75) { return "var(--good)"; }
  if (score >= 50) { return "var(--warn)"; }
  return "var(--bad)";
}

function postJSON(url, body) {
  return fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body)
  }).then(function (r) {
    if (!r.ok) { throw new Error("request failed with status " + r.status); }
    return r.json();
  });
}

function init() {
  fetch("/api/meta").then(function (r) { return r.json(); }).then(function (meta) {
    state.meta = meta;
    var s = "";
    meta.styles.forEach(function (o) { s += option(o.id, o.label); });
    $("style").innerHTML = s;
    var p = "";
    meta.profiles.forEach(function (o) { p += option(o.id, o.label); });
    $("profile").innerHTML = p;
    var d = "";
    meta.doc_types.forEach(function (o) { d += option(o.id, o.label); });
    $("docType").innerHTML = d;
    var chips = "";
    meta.samples.forEach(function (o) {
      chips += '<button class="chip" data-sample="' + esc(o.id) + '">' + esc(o.label) + "</button>";
    });
    $("sampleButtons").innerHTML = chips;
    Array.prototype.forEach.call(document.querySelectorAll("[data-sample]"), function (btn) {
      btn.addEventListener("click", function () { loadSample(btn.getAttribute("data-sample")); });
    });
    $("headMeta").innerHTML =
      meta.styles.length + " styles &middot; " + meta.profiles.length +
      " review profiles &middot; " + meta.doc_types.length + " document types &middot; runs locally";
  }).catch(function (err) { setStatus("could not load options: " + err.message, "err"); });

  $("reviewBtn").addEventListener("click", runReview);
  $("saveBtn").addEventListener("click", saveRun);
  $("clearBtn").addEventListener("click", function () {
    $("brief").value = "";
    $("emptyState").classList.remove("hidden");
    $("results").classList.add("hidden");
    setStatus("");
  });
  $("refreshRuns").addEventListener("click", loadRuns);
  loadRuns();
}

function loadSample(name) {
  fetch("/api/sample/" + encodeURIComponent(name)).then(function (r) { return r.json(); }).then(function (data) {
    if (data.error) { setStatus(data.error, "err"); return; }
    $("brief").value = data.brief;
    var head = document.getElementById("brief").value.split("\n");
    var meta = {};
    for (var i = 0; i < head.length; i++) {
      if (head[i].trim() === "[Meta]") { continue; }
      if (head[i].trim().startsWith("[")) { break; }
      if (head[i].indexOf(":") > 0) {
        meta[head[i].split(":")[0].trim().toLowerCase()] = head[i].split(":").slice(1).join(":").trim();
      }
    }
    if (meta.style) { $("style").value = meta.style; }
    if (meta.doc_type) { $("docType").value = meta.doc_type; }
    if (meta.profile) { $("profile").value = meta.profile; }
    setStatus("sample loaded: " + name, "ok");
    runReview();
  });
}

function runReview() {
  var brief = $("brief").value;
  if (!brief.trim()) { setStatus("paste a reference list first", "err"); return; }
  setStatus("reviewing...");
  postJSON("/api/review", {
    brief: brief,
    style: $("style").value,
    profile: $("profile").value,
    doc_type: $("docType").value
  }).then(function (review) {
    state.review = review;
    render(review);
    setStatus("score " + review.score + "/100", "ok");
  }).catch(function (err) {
    setStatus("review failed: " + err.message, "err");
  });
}

function render(review) {
  $("emptyState").classList.add("hidden");
  $("results").classList.remove("hidden");

  var axes = review.axes;
  var axisKeys = ["structure", "style", "integrity", "quality", "completeness"];
  var bars = "";
  axisKeys.forEach(function (k) {
    var a = axes[k];
    bars += '<div class="axis">' +
      '<div class="nm">' + esc(a.label) + '<span class="wt"> ' + a.weight + "%</span></div>" +
      '<div class="bar"><div class="fill" style="width:' + a.score + "%;background:" + scoreColor(a.score) + '"></div></div>' +
      '<div class="val">' + a.score + "</div></div>";
  });

  var capsHtml = "";
  if (review.caps.length) {
    capsHtml = '<div class="caps"><h4>Structural caps applied</h4><ul>';
    review.caps.forEach(function (c) {
      capsHtml += "<li>" + esc(c.reason) + " (axis ceiling " + c.ceiling + ")</li>";
    });
    capsHtml += "</ul></div>";
  }

  var notesHtml = "";
  if (review.notes.length) {
    notesHtml = '<ul class="notes">';
    review.notes.forEach(function (n) { notesHtml += "<li>" + esc(n) + "</li>"; });
    notesHtml += "</ul>";
  }

  var st = review.stats;
  var statsHtml = '<div class="stats">' +
    "<span><b>" + st.reference_count + "</b> references</span>" +
    "<span><b>" + st.in_text_count + "</b> in-text citations</span>" +
    "<span><b>" + st.with_doi + "</b> with DOI</span>" +
    "<span><b>" + st.finding_count + "</b> findings</span>" +
    "<span><b>" + st.critical_count + "</b> critical</span>" +
    "<span><b>" + st.high_count + "</b> high</span>" +
    "</div>";

  var html =
    '<div class="scorewrap">' +
      '<div><div class="score" style="color:' + scoreColor(review.score) + '">' + review.score + "</div>" +
      '<span class="verdict ' + verdictClass(review.verdict) + '">' + esc(review.verdict_label) + "</span></div>" +
      '<div class="axes">' + bars + "</div>" +
    "</div>" +
    capsHtml + notesHtml + statsHtml +
    '<div class="tabs">' +
      '<button class="tab" data-tab="findings">Findings</button>' +
      '<button class="tab" data-tab="fixes">Fix plan</button>' +
      '<button class="tab" data-tab="refs">Reference table</button>' +
      '<button class="tab" data-tab="bib">Rebuilt bibliography</button>' +
    "</div>" +
    '<div class="panelbox" id="tab-findings"></div>' +
    '<div class="panelbox" id="tab-fixes"></div>' +
    '<div class="panelbox" id="tab-refs"></div>' +
    '<div class="panelbox" id="tab-bib"></div>';

  $("results").innerHTML = html;

  Array.prototype.forEach.call(document.querySelectorAll(".tab"), function (tab) {
    tab.addEventListener("click", function () { showTab(tab.getAttribute("data-tab")); });
  });

  renderFindings(review);
  renderFixes(review);
  renderRefs(review);
  renderBib(review);
  showTab(state.tab);
}

function showTab(name) {
  state.tab = name;
  Array.prototype.forEach.call(document.querySelectorAll(".tab"), function (tab) {
    if (tab.getAttribute("data-tab") === name) { tab.classList.add("on"); }
    else { tab.classList.remove("on"); }
  });
  Array.prototype.forEach.call(document.querySelectorAll(".panelbox"), function (box) {
    if (box.id === "tab-" + name) { box.classList.add("on"); }
    else { box.classList.remove("on"); }
  });
}

function renderFindings(review) {
  var box = $("tab-findings");
  if (!review.findings.length) {
    box.innerHTML = '<p class="notes">No findings. Every entry parses, matches the chosen style and is cited in the text.</p>';
    return;
  }
  var html = "";
  review.findings.forEach(function (f) {
    html += '<div class="finding"><h4><span class="sev sev-' + esc(f.severity) + '">' +
      esc(f.severity) + "</span>" + esc(f.title) + "</h4>" +
      '<div class="evidence">' + esc(f.evidence) + "</div>" +
      "<p><b>Why it matters:</b> " + esc(f.why) + "</p>" +
      "<p><b>Fix:</b> " + esc(f.fix) + "</p></div>";
  });
  box.innerHTML = html;
}

function renderFixes(review) {
  var box = $("tab-fixes");
  if (!review.fix_plan.length) {
    box.innerHTML = '<p class="notes">Nothing to fix.</p>';
    return;
  }
  var html = '<ol class="steps">';
  review.fix_plan.forEach(function (s) {
    html += "<li><h5>" + esc(s.title) + ' <span class="gain">+' + s.gain + " points</span></h5>" +
      "<p>" + esc(s.fix) + "</p>" +
      "<p>" + esc(s.axis_label) + " &middot; " + esc(s.severity) + "</p></li>";
  });
  html += "</ol>";
  box.innerHTML = html;
}

function renderRefs(review) {
  var rows = "";
  review.references.forEach(function (r, i) {
    rows += "<tr><td>" + (i + 1) + "</td>" +
      '<td class="mono">' + esc(r.raw) + "</td>" +
      "<td>" + esc(r.type) + "</td>" +
      "<td>" + esc(r.year || "-") + "</td>" +
      "<td>" + esc(r.container || r.publisher || "-") + "</td>" +
      "<td>" + esc(r.doi || r.url || "-") + "</td></tr>";
  });
  $("tab-refs").innerHTML =
    '<div class="exports">' +
      '<button class="export" data-format="markdown">Download review (md)</button>' +
      '<button class="export" data-format="json">Download review (json)</button>' +
      '<button class="export" data-format="bibtex">Download BibTeX</button>' +
      '<button class="export" data-format="ris">Download RIS</button>' +
      '<button class="export" data-format="checklist">Download checklist (csv)</button>' +
      '<button class="export" data-format="bibliography">Download bibliography (txt)</button>' +
    "</div>" +
    "<table><thead><tr><th>#</th><th>Entry</th><th>Type</th><th>Year</th><th>Container</th><th>DOI / URL</th></tr></thead><tbody>" +
    rows + "</tbody></table>";

  Array.prototype.forEach.call(document.querySelectorAll(".export"), function (btn) {
    btn.addEventListener("click", function () { download(btn.getAttribute("data-format")); });
  });
}

function renderBib(review) {
  var html = '<div class="exports"><button id="copyBib">Copy to clipboard</button></div>' +
    '<pre class="bib">' + esc(review.formatted_bibliography) + "</pre>";
  $("tab-bib").innerHTML = html;
  $("copyBib").addEventListener("click", function () {
    var text = review.formatted_bibliography;
    if (navigator.clipboard) { navigator.clipboard.writeText(text); setStatus("bibliography copied", "ok"); }
    else { setStatus("copy failed, select the text instead", "err"); }
  });
}

function download(format) {
  fetch("/api/export", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      brief: $("brief").value,
      style: $("style").value,
      profile: $("profile").value,
      doc_type: $("docType").value,
      format: format
    })
  }).then(function (r) { return r.blob(); }).then(function (blob) {
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = "citation-forge." + format;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    setStatus("exported " + format, "ok");
  }).catch(function (err) { setStatus("export failed: " + err.message, "err"); });
}

function saveRun() {
  if (!state.review) { setStatus("run a review before saving", "err"); return; }
  postJSON("/api/runs", { brief: $("brief").value, review: state.review }).then(function (data) {
    setStatus("saved run #" + data.id, "ok");
    renderRuns(data.runs);
  }).catch(function (err) { setStatus("save failed: " + err.message, "err"); });
}

function loadRuns() {
  fetch("/api/runs").then(function (r) { return r.json(); }).then(function (data) {
    renderRuns(data.runs || []);
  }).catch(function () { });
}

function renderRuns(runs) {
  var box = $("runList");
  if (!runs.length) {
    box.innerHTML = '<p class="notes">No saved runs yet.</p>';
    return;
  }
  var html = "";
  runs.forEach(function (run) {
    var stars = "";
    for (var i = 1; i <= 5; i++) {
      var on = run.rating && run.rating >= i ? " on" : "";
      stars += '<button class="star' + on + '" data-run="' + run.id + '" data-rating="' + i + '">&#9733;</button>';
    }
    html += '<div class="run"><div><b>' + esc(run.style) + "</b> &middot; " + esc(run.doc_type) +
      ' &middot; score <b>' + run.score + "</b> &middot; " + run.reference_count + " refs &middot; " +
      esc(String(run.created_at).replace("T", " ")) +
      "</div><div class=\"stars\">" + stars + "</div></div>";
  });
  box.innerHTML = html;
  Array.prototype.forEach.call(document.querySelectorAll(".star"), function (btn) {
    btn.addEventListener("click", function () {
      postJSON("/api/runs/" + btn.getAttribute("data-run") + "/rating", {
        rating: parseInt(btn.getAttribute("data-rating"), 10)
      }).then(function (data) { renderRuns(data.runs || []); });
    });
  });
}

document.addEventListener("DOMContentLoaded", init);
