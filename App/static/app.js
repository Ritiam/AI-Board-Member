// Click a report -> pop-up -> parse. A progress bar appears under the report while it runs;
// click the report again to stop (and delete everything half-done).
(function () {
  const dlg = document.getElementById("dlg");
  if (!dlg) return;
  const $ = (id) => document.getElementById(id);
  const rows = () => Array.from(document.querySelectorAll(".doc[data-doc]"));
  const rowOf = (docId) => rows().find((r) => r.dataset.doc === docId);
  let wasRunning = new Set();

  function ask(title, bodyHtml, buttons) {
    $("dlg-title").textContent = title;
    $("dlg-body").innerHTML = bodyHtml;
    const box = $("dlg-actions");
    box.innerHTML = "";
    buttons.forEach(([text, cls, fn]) => {
      const b = document.createElement("button");
      b.className = "btn " + (cls || "");
      b.textContent = text;
      b.onclick = () => { dlg.close(); if (fn) fn(); };
      box.appendChild(b);
    });
    if (!dlg.open) dlg.showModal();
  }
  const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const list = (items) => items.length ? "<ul>" + items.map((i) => "<li>" + esc(i) + "</li>").join("") + "</ul>" : "";
  const OK = ["OK", "primary"];

  async function api(path, body) {
    const res = await fetch(path, body === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    let data = {};
    try { data = await res.json(); } catch (e) { /* not JSON */ }
    return { status: res.status, data };
  }

  async function onClick(row) {
    const docId = row.dataset.doc;
    if (row.dataset.running === "1") {
      ask("Stop parsing?", "<b>" + esc(docId) + "</b> is being parsed. Stopping deletes everything created so far; nothing half-done is kept.",
        [["Keep parsing"], ["Stop and delete", "danger", async () => { await api("/api/parse/stop", { doc_id: docId }); poll(); }]]);
      return;
    }
    const { status, data } = await api("/api/parse/check?doc_id=" + encodeURIComponent(docId));
    if (status === 401) { location.href = "/auth/login"; return; }
    if (data.running) { ask("Already running", "This document is being parsed right now (maybe by someone else).", [OK]); return; }
    if (data.state === "no_formatter") {
      ask("Company-specific formatter not found",
        "There are no formatting files for this company yet, so <b>" + esc(docId) + "</b> cannot be parsed.<br><br>Set one up with:" +
        "<pre>python pipeline.py init " + esc(docId) + " --name \"...\" --framework IFRS --currency EUR --country \"...\"</pre>", [OK]);
      return;
    }
    if (data.state === "incomplete") {
      ask("Company set-up is not finished", "The formatter exists but cannot run yet:" + list(data.problems) +
        "<br>Fix it, then try again. Check with <code>python pipeline.py check " + esc(docId) + "</code>.", [OK]);
      return;
    }
    const again = row.dataset.state === "parsed";
    if (row.dataset.hasJson === "1") {         // the Docling file from an earlier run is in Drive: offer to reuse it
      ask("Parse this document again?",
        "<b>" + esc(docId) + "</b><br>" + (again ? "It is already parsed; parsing again replaces the existing files in Drive."
                                                 : "It is partly parsed; parsing again replaces the existing files in Drive.") +
        "<br><br><b>Reuse the Docling file</b> skips reading the PDF and takes seconds. " +
        "<b>Read the PDF again</b> takes several minutes; use it after a Docling update or if the reading looks wrong." +
        list(data.notes || []),
        [["Cancel"], ["Read the PDF again", "", () => start(row, false)],
         ["Reuse the Docling file", "primary", () => start(row, true)]]);
      return;
    }
    ask("Do you want to parse this document?",
      "<b>" + esc(docId) + "</b>" + (again ? "<br>It is already parsed; parsing again replaces the existing files in Drive." : "") +
      "<br>It can take several minutes." + list(data.notes || []),
      [["No"], ["Yes, parse", "primary", () => start(row, false)]]);
  }

  async function start(row, reuse) {
    const payload = { company: row.dataset.company, doc_id: row.dataset.doc, pdf_id: row.dataset.pdf, reuse: !!reuse };
    const { status, data } = await api("/api/parse/start", payload);
    if (status === 403 && data.error === "need_permission") {
      ask("Permission needed", "To save the parsed files, the app needs permission to add files to your Drive. Google will ask once; you will not be asked again.",
        [["Not now"], ["Give permission", "primary", () => { location.href = data.login; }]]);
    } else if (status === 409) {
      ask("Cannot start", esc(data.error === "busy" ? "This document is already being parsed." : data.error), [OK]);
    } else if (status >= 400) {
      ask("Cannot start", esc(data.error || "Something went wrong."), [OK]);
    } else {
      poll();
    }
  }

  function paint(jobs) {
    const nowRunning = new Set();
    rows().forEach((r) => { r.dataset.running = "0"; });
    jobs.forEach((j) => {
      const row = rowOf(j.doc_id);
      if (!row) return;
      const box = row.querySelector(".job"), fill = row.querySelector(".fill"), label = row.querySelector(".joblabel");
      if (j.state === "running") {
        nowRunning.add(j.doc_id);
        row.dataset.running = "1";
        box.hidden = false;
        label.className = "joblabel";
        label.textContent = "Parsing " + j.percent + "%";
        label.title = j.percent + "% · " + j.label;
        fill.style.width = Math.max(j.percent, 3) + "%";
        fill.classList.remove("indeterminate");
      } else if (j.state === "failed") {
        box.hidden = false;
        fill.style.width = "0";
        fill.classList.remove("indeterminate");
        label.className = "joblabel err";
        label.textContent = "Failed";
        label.title = "Failed: " + j.error;
      } else {
        box.hidden = true;
      }
    });
    rows().forEach((r) => { if (r.dataset.running !== "1" && !jobs.some((j) => j.doc_id === r.dataset.doc && j.state === "failed")) r.querySelector(".job").hidden = true; });
    // a job that just finished: reload so the card shows the new parsed status
    wasRunning.forEach((id) => {
      const j = jobs.find((x) => x.doc_id === id);
      if (j && j.state === "done") location.reload();
    });
    wasRunning = nowRunning;
    return nowRunning.size > 0;
  }

  let timer = null;
  async function poll() {
    clearTimeout(timer);
    const { data } = await api("/api/parse/status");
    const active = paint(data.jobs || []);
    if (active) timer = setTimeout(poll, 1500);
  }

  rows().forEach((r) => {
    r.addEventListener("click", () => onClick(r));
    r.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onClick(r); } });
  });
  poll();
})();
