/* Keeps the "Snapshots and reports" list fresh while a background job runs. Works without it: reload the page. */
(function () {
  "use strict";
  var box = document.getElementById("reports");
  var list = document.getElementById("jobs");
  if (!box || !list || !window.fetch) return;
  var url = box.getAttribute("data-status-url");
  var busy = !!list.querySelector('[data-status="queued"],[data-status="running"]');
  if (!busy) return;

  function row(job) {
    var li = document.createElement("li");
    li.setAttribute("data-status", job.status);
    var st = document.createElement("span"); st.className = "st " + job.status; st.textContent = job.label;
    var nm = document.createElement("span"); nm.className = "nm"; nm.textContent = job.kind;
    var when = document.createElement("span"); when.className = "muted"; when.textContent = job.when;
    li.appendChild(st); li.appendChild(nm); li.appendChild(when);
    if (job.url) { var a = document.createElement("a"); a.href = job.url; a.textContent = "Download"; li.appendChild(a); }
    if (job.note) { var n = document.createElement("span"); n.className = job.status === "failed" ? "err" : "muted"; n.textContent = job.note; li.appendChild(n); }
    return li;
  }

  var timer = setInterval(function () {
    fetch(url, { credentials: "same-origin", headers: { "Accept": "application/json" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data) return;
        list.innerHTML = "";
        data.jobs.forEach(function (j) { list.appendChild(row(j)); });
        if (!data.busy) {
          clearInterval(timer);
          if (data.jobs.length && data.jobs[0].status === "done" && !data.jobs[0].url) window.location.reload(); // a freeze changes the figures
        }
      })
      .catch(function () {});
  }, 3000);
})();
