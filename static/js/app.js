/* PledgePoint Edu — small progressive enhancements. Every page works without this file. */
(function () {
  "use strict";

  /* Dark mode toggle (remembered on this device only). */
  document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var root = document.documentElement;
      var current = root.getAttribute("data-theme");
      if (!current) current = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
      var next = current === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem("pp-theme", next); } catch (e) {}
    });
  });

  /* Selects that submit their form on change (school switcher, child switcher). */
  document.querySelectorAll("form[data-autosubmit] select").forEach(function (sel) {
    sel.addEventListener("change", function () { sel.form.submit(); });
  });

  /* Buttons that ask before doing something final. */
  document.querySelectorAll("[data-confirm]").forEach(function (el) {
    el.addEventListener("click", function (e) {
      if (!window.confirm(el.getAttribute("data-confirm"))) e.preventDefault();
    });
  });

  /* Snap & Submit: photos of exercise-book pages are resized on the phone before upload
     (about 1600 px, JPEG), which cuts data use by roughly 80–90% for typical phone photos. */
  function shrink(file) {
    return new Promise(function (resolve) {
      if (!/^image\/(jpeg|png|webp)$/.test(file.type) || !window.createImageBitmap) return resolve(file);
      createImageBitmap(file).then(function (bmp) {
        var max = 1600, scale = Math.min(1, max / Math.max(bmp.width, bmp.height));
        if (scale === 1 && file.size < 600000) return resolve(file);
        var c = document.createElement("canvas");
        c.width = Math.round(bmp.width * scale); c.height = Math.round(bmp.height * scale);
        c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
        c.toBlob(function (blob) {
          if (!blob || blob.size >= file.size) return resolve(file);
          var name = file.name.replace(/\.[^.]+$/, "") + ".jpg";
          resolve(new File([blob], name, { type: "image/jpeg", lastModified: Date.now() }));
        }, "image/jpeg", 0.8);
      }).catch(function () { resolve(file); });
    });
  }

  document.querySelectorAll("[data-snap]").forEach(function (box) {
    var inputs = box.querySelectorAll("input[type=file]");
    var target = box.querySelector("input[data-snap-target]");
    var thumbs = box.querySelector(".thumbs");
    var status = box.querySelector("[data-snap-status]");
    var collected = [];
    function render() {
      if (!thumbs) return;
      thumbs.innerHTML = "";
      collected.forEach(function (f) {
        if (/^image\//.test(f.type)) {
          var img = document.createElement("img");
          img.alt = "Page to submit";
          img.src = URL.createObjectURL(f);
          thumbs.appendChild(img);
        } else {
          var span = document.createElement("span");
          span.className = "chip";
          span.textContent = f.name;
          thumbs.appendChild(span);
        }
      });
      if (status) {
        var total = collected.reduce(function (s, f) { return s + f.size; }, 0);
        status.textContent = collected.length ? collected.length + " file(s) ready · " + (total / 1048576).toFixed(1) + " MB" : "";
      }
    }
    inputs.forEach(function (input) {
      input.addEventListener("change", function () {
        var files = Array.prototype.slice.call(input.files);
        Promise.all(files.map(shrink)).then(function (small) {
          collected = collected.concat(small);
          if (window.DataTransfer && target) {
            var dt = new DataTransfer();
            collected.forEach(function (f) { dt.items.add(f); });
            target.files = dt.files;
            if (input !== target) input.value = "";
          }
          render();
        });
      });
    });
  });

  /* Exam timer: counts down and hands the paper in when time runs out. */
  document.querySelectorAll("[data-deadline]").forEach(function (el) {
    var deadline = new Date(el.getAttribute("data-deadline")).getTime();
    var form = document.getElementById(el.getAttribute("data-form"));
    var out = el.querySelector("[data-time]");
    var done = false;
    function tick() {
      var left = Math.max(0, Math.floor((deadline - Date.now()) / 1000));
      var m = Math.floor(left / 60), s = left % 60;
      out.textContent = m + ":" + (s < 10 ? "0" : "") + s;
      if (left <= 120) el.classList.add("timer--low");
      if (left === 0 && !done && form) { done = true; form.submit(); return; }
      if (left > 0) setTimeout(tick, 1000);
    }
    tick();
  });

  /* Installable app: register the service worker (offline page + cached styles and icons). */
  if ("serviceWorker" in navigator && location.protocol !== "file:") {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js").catch(function () {});
    });
  }
})();

/* Instant filter for short lists (a class of 20–40): type a name, matching rows stay. */
(function () {
  document.querySelectorAll("input[data-filter]").forEach(function (input) {
    var list = document.querySelector(input.getAttribute("data-filter"));
    if (!list) return;
    var rows = Array.prototype.slice.call(list.children);
    var status = document.createElement("p");
    status.className = "small muted filter-status";
    status.setAttribute("aria-live", "polite");
    input.parentNode.appendChild(status);
    input.addEventListener("input", function () {
      var q = input.value.trim().toLowerCase();
      var shown = 0;
      rows.forEach(function (row) {
        var text = (row.getAttribute("data-filter-text") || row.textContent).toLowerCase();
        var match = !q || q.split(/\s+/).every(function (w) { return text.indexOf(w) !== -1; });
        if (match) { row.removeAttribute("data-filter-hidden"); shown++; } else { row.setAttribute("data-filter-hidden", ""); }
      });
      status.textContent = q ? shown + " of " + rows.length + " shown" : "";
    });
  });
})();
