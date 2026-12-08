/* Step-by-step application forms. Plain JavaScript, no libraries, works offline.
   Without JavaScript every step shows on one page and the server checks everything. */
(function () {
  "use strict";
  var form = document.querySelector("[data-wizard]");

  /* ---- course category -> courses (job form) ---- */
  var catSelect = document.querySelector("[data-course-category]");
  var courseSelect = document.querySelector("[data-course-select]");
  var dataNode = document.getElementById("courses-data");
  if (catSelect && courseSelect && dataNode) {
    var courses = JSON.parse(dataNode.textContent);
    var wanted = courseSelect.value;
    var fill = function (keep) {
      var list = courses[catSelect.value] || [];
      courseSelect.innerHTML = "";
      var first = document.createElement("option");
      first.value = "";
      first.textContent = list.length ? "Choose a course or trade" : "Choose a course category first";
      courseSelect.appendChild(first);
      list.forEach(function (name) {
        var o = document.createElement("option");
        o.value = o.textContent = name;
        if (name === keep) o.selected = true;
        courseSelect.appendChild(o);
      });
      courseSelect.disabled = !list.length;
    };
    fill(wanted);
    catSelect.addEventListener("change", function () { fill(""); });
  }

  /* ---- chosen file names ---- */
  document.querySelectorAll(".upload input[type=file]").forEach(function (input) {
    input.addEventListener("change", function () {
      var out = input.closest("label").querySelector("[data-picked]");
      if (out) out.textContent = input.files && input.files[0] ? input.files[0].name : "";
    });
  });

  if (!form) return;
  document.body.classList.add("is-js");
  var steps = [].slice.call(form.querySelectorAll(".steps"));
  var counter = document.getElementById("stepper");
  var current = 0, dots = [];

  /* ---- numbered step counter ---- */
  steps.forEach(function (s, i) {
    if (i) { var line = document.createElement("span"); line.className = "step-line"; counter.appendChild(line); dots.push(line); }
    var b = document.createElement("button");
    b.type = "button"; b.className = "steps-number"; b.textContent = String(i + 1);
    b.setAttribute("aria-label", "Step " + (i + 1) + ": " + (s.getAttribute("data-title") || ""));
    b.addEventListener("click", function () { go(i); });
    counter.appendChild(b); dots.push(b);
  });
  var numbers = [].slice.call(counter.querySelectorAll(".steps-number"));
  var lines = [].slice.call(counter.querySelectorAll(".step-line"));

  /* ---- tile carousel: six tiles at a time ---- */
  var carousel = form.querySelector("[data-carousel]");
  var pages = 1, page = 0, tiles = [];
  var indicators = form.querySelector("[data-indicators]");
  if (carousel) {
    tiles = [].slice.call(carousel.querySelectorAll(".job-single"));
    var per = 6;
    pages = Math.ceil(tiles.length / per);
    var showPage = function (n) {
      page = n;
      tiles.forEach(function (t, i) { t.hidden = Math.floor(i / per) !== n; });
      [].slice.call(indicators.children).forEach(function (d, i) { d.classList.toggle("active", i === n); });
    };
    if (pages > 1) {
      for (var p = 0; p < pages; p++) {
        (function (n) {
          var d = document.createElement("button");
          d.type = "button"; d.setAttribute("aria-label", "Page " + (n + 1));
          d.addEventListener("click", function () { showPage(n); });
          indicators.appendChild(d);
        })(p);
      }
      showPage(0);
      // A tile that is already ticked keeps working; the page with the first one opens first.
      var firstOn = tiles.findIndex(function (t) { return t.querySelector("input:checked"); });
      if (firstOn > -1) showPage(Math.floor(firstOn / per));
    }
  }

  /* ---- validation ---- */
  function clearErrors(step) {
    step.querySelectorAll(".js-err").forEach(function (n) { n.remove(); });
    step.querySelectorAll(".js-flag").forEach(function (n) { n.classList.remove("has-error", "js-flag"); });
  }
  function flag(node, message) {
    var box = node.closest(".block") || node.closest(".field-group") || node.parentNode;
    box.classList.add("has-error", "js-flag");
    var p = document.createElement("p");
    p.className = "err js-err"; p.setAttribute("role", "alert"); p.textContent = message;
    box.appendChild(p);
  }
  function valid(step) {
    clearErrors(step);
    var first = null;
    step.querySelectorAll("input, select, textarea").forEach(function (el) {
      if (el.type === "hidden" || el.disabled || el.type === "file") return;
      if (el.type === "checkbox" && !el.required) return;
      if (el.type === "radio") {
        if (!el.required) return;
        var named = form.querySelectorAll('input[type=radio][name="' + el.name + '"]');
        if ([].some.call(named, function (r) { return r.checked; })) return;
        if (el !== named[0]) return;
        flag(el, "Choose one."); first = first || el; return;
      }
      if (!el.checkValidity()) { flag(el, el.validationMessage || "This field is required."); first = first || el; }
    });
    step.querySelectorAll("[data-min-checked]").forEach(function (group) {
      var need = parseInt(group.getAttribute("data-min-checked"), 10) || 1;
      if (group.querySelectorAll("input:checked").length < need) {
        flag(group, "Choose at least one category.");
        first = first || group.querySelector("input");
      }
    });
    if (first) first.focus({ preventScroll: false });
    return !first;
  }

  function show(i, scroll) {
    current = i;
    steps.forEach(function (s, k) { s.hidden = k !== i; });
    numbers.forEach(function (n, k) {
      n.classList.toggle("active", k === i);
      n.classList.toggle("done", k < i);
      n.textContent = k < i ? "✓" : String(k + 1);
      if (k === i) n.setAttribute("aria-current", "step"); else n.removeAttribute("aria-current");
    });
    lines.forEach(function (l, k) { l.classList.toggle("done", k < i); });
    if (scroll) counter.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  function go(k) {
    if (k <= current) { show(k, true); return; }
    for (var j = current; j < k; j++) { if (!valid(steps[j])) { show(j, true); return; } }
    show(k, true);
  }

  form.addEventListener("click", function (e) {
    var btn = e.target.closest("button");
    if (!btn) return;
    if (btn.classList.contains("next")) { if (valid(steps[current])) show(current + 1, true); }
    else if (btn.classList.contains("prev")) { show(current - 1, true); }
  });
  form.addEventListener("submit", function (e) {
    for (var j = 0; j < steps.length; j++) {
      if (!valid(steps[j])) { e.preventDefault(); show(j, true); return; }
    }
  });
  form.addEventListener("keydown", function (e) {
    // Enter moves on to the next step instead of sending half a form.
    if (e.key === "Enter" && e.target.tagName === "INPUT" && e.target.type !== "submit" && current < steps.length - 1) {
      e.preventDefault();
      if (valid(steps[current])) show(current + 1, true);
    }
  });

  // Open on the first step that the server marked with an error.
  var start = 0;
  for (var k = 0; k < steps.length; k++) {
    if (steps[k].querySelector(".has-error, .err")) { start = k; break; }
  }
  show(start, false);
})();
