/* Research Library — static, no build step. Data: data/library.json */
(() => {
  "use strict";

  const FACETS = [
    { key: "topics", label: "Research topic", open: true },
    { key: "hsr", label: "HSR dimension", open: true },
    { key: "methods", label: "Method", open: true },
    { key: "populations", label: "Population" },
    { key: "countries", label: "Country / region" },
    { key: "data_sources", label: "Data source" },
    { key: "journal", label: "Journal", single: true },
    { key: "month", label: "Added (month)", single: true },
  ];
  const SHORT = { topics: "Topic", hsr: "HSR", methods: "Method", populations: "Pop.", countries: "Country",
    data_sources: "Data", journal: "Journal", month: "Added" };
  const TOPIC_VAR = {
    "Cancer Screening & Decision Modeling": "--t-cancer", "Health Econ & Cost-Effectiveness": "--t-econ",
    "Health Inequality & Disparities": "--t-ineq", "Mental Health": "--t-mental",
    "Causal Inference & Econometrics": "--t-causal", "Behavioral & Experimental (Health)": "--t-behav",
    "Telehealth & Digital Health": "--t-tele", "WTP & Preference Elicitation": "--t-wtp",
  };
  const PAGE = 30;

  let DATA = [], META = {}, BYID = {};
  const state = { sel: {}, q: "", sort: "added", shown: PAGE, expanded: {} };
  FACETS.forEach(f => (state.sel[f.key] = new Set()));

  const $ = s => document.querySelector(s);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const tcolor = t => (TOPIC_VAR[t] ? `var(${TOPIC_VAR[t]})` : "var(--line)");
  const valuesOf = (p, key) => key === "journal" ? [p.journal] : key === "month" ? [p.added.slice(0, 7)] : (p[key] || []);

  // ---------- hash state ----------
  function parseHash() {
    const h = location.hash.replace(/^#\/?/, "");
    if (h.startsWith("p/")) return { view: "paper", id: decodeURIComponent(h.slice(2)) };
    if (h.startsWith("d/")) return { view: "day", date: decodeURIComponent(h.slice(2)) };
    const qs = new URLSearchParams(h.startsWith("?") ? h.slice(1) : "");
    FACETS.forEach(f => (state.sel[f.key] = new Set((qs.get(f.key) || "").split("|").filter(Boolean))));
    state.q = qs.get("q") || "";
    state.sort = qs.get("sort") || "added";
    return { view: "browse" };
  }
  function writeHash() {
    const qs = new URLSearchParams();
    FACETS.forEach(f => { if (state.sel[f.key].size) qs.set(f.key, [...state.sel[f.key]].join("|")); });
    if (state.q) qs.set("q", state.q);
    if (state.sort !== "added") qs.set("sort", state.sort);
    const s = qs.toString();
    const target = "#/" + (s ? "?" + s : "");
    if (location.hash !== target) history.replaceState(null, "", target);
  }
  function goBrowseWith(key, val) {
    FACETS.forEach(f => state.sel[f.key].clear());
    state.q = "";
    state.sel[key].add(val);
    state.shown = PAGE;
    writeHash();
    route();
    window.scrollTo(0, 0);
  }

  // ---------- filtering ----------
  function matchesQuery(p, q) {
    if (!q) return true;
    const hay = p._hay;
    return q.toLowerCase().split(/\s+/).filter(Boolean).every(t => hay.includes(t));
  }
  function passes(p, skipKey) {
    for (const f of FACETS) {
      if (f.key === skipKey) continue;
      const sel = state.sel[f.key];
      if (!sel.size) continue;
      const vals = valuesOf(p, f.key);
      if (![...sel].some(v => vals.includes(v))) return false;
    }
    return matchesQuery(p, state.q);
  }
  function sorted(list) {
    const a = list.slice();
    if (state.sort === "title") a.sort((x, y) => x.title.localeCompare(y.title));
    else if (state.sort === "priority") a.sort((x, y) => (y.priority - x.priority) || y.added.localeCompare(x.added) || y.id.localeCompare(x.id));
    else a.sort((x, y) => y.added.localeCompare(x.added) || y.id.localeCompare(x.id));
    return a;
  }

  // ---------- facets ----------
  function renderFacets() {
    const box = $("#facets");
    const openState = {};
    box.querySelectorAll("details").forEach(d => (openState[d.dataset.key] = d.open));
    let html = "";
    for (const f of FACETS) {
      const counts = new Map();
      for (const p of DATA) {
        if (!passes(p, f.key)) continue;
        for (const v of new Set(valuesOf(p, f.key))) if (v) counts.set(v, (counts.get(v) || 0) + 1);
      }
      let opts;
      if (f.key === "topics") opts = (META.topics || []).filter(t => DATA.some(p => p.topics.includes(t)));
      else if (f.key === "month") opts = [...new Set(DATA.map(p => p.added.slice(0, 7)))].sort().reverse();
      else {
        const all = new Map();
        DATA.forEach(p => valuesOf(p, f.key).forEach(v => v && all.set(v, (all.get(v) || 0) + 1)));
        opts = [...all.keys()].sort((a, b) => (counts.get(b) || 0) - (counts.get(a) || 0) || all.get(b) - all.get(a) || a.localeCompare(b));
      }
      const sel = state.sel[f.key];
      // selected first, then by count
      opts = [...opts.filter(o => sel.has(o)), ...opts.filter(o => !sel.has(o))];
      const limit = state.expanded[f.key] ? opts.length : 8;
      const isOpen = openState[f.key] ?? (f.open || sel.size > 0);
      html += `<details class="facet" data-key="${f.key}" ${isOpen ? "open" : ""}>
        <summary><span>${esc(f.label)}${sel.size ? `<span class="sel-count">${sel.size}</span>` : ""}</span><span class="chev">▶</span></summary>
        <div class="facet-opts" data-key="${f.key}">`;
      opts.slice(0, limit).forEach(o => {
        const n = counts.get(o) || 0;
        const dot = f.key === "topics" ? `<span class="dot" style="background:${tcolor(o)}"></span>` : "";
        html += `<label class="opt ${n || sel.has(o) ? "" : "zero"}"><input type="checkbox" data-k="${f.key}" value="${esc(o)}" ${sel.has(o) ? "checked" : ""}>${dot}<span>${esc(o)}</span><span class="n">${n}</span></label>`;
      });
      if (opts.length > 8) html += `<button class="more-btn" data-more="${f.key}" type="button">${state.expanded[f.key] ? "Show fewer" : `Show all ${opts.length}`}</button>`;
      html += `</div></details>`;
    }
    box.innerHTML = html;
  }

  // ---------- cards ----------
  function chipsFor(p, { compact = false } = {}) {
    const on = (k, v) => document.body.dataset.view === "browse" && state.sel[k].has(v);
    let h = p.topics.map(t => `<button class="chip topic ${on("topics", t) ? "on" : ""}" style="--tc:${tcolor(t)}" data-k="topics" data-v="${esc(t)}">${esc(t)}</button>`).join("");
    const keys = compact ? ["methods", "populations", "countries"] : ["hsr", "methods", "populations", "countries", "data_sources"];
    keys.forEach(k => (p[k] || []).forEach(v => {
      h += `<button class="chip ${on(k, v) ? "on" : ""}" data-k="${k}" data-v="${esc(v)}"><span class="k">${SHORT[k]}</span>${esc(v)}</button>`;
    }));
    return `<div class="chips">${h}</div>`;
  }
  function card(p, opts = {}) {
    const tc = tcolor(p.topics[0]);
    const blurb = p.abstract ? p.abstract.replace(/\n\n/g, " ") : p.summary;
    const summary = blurb
      ? `<p class="summary clamp">${esc(blurb)}</p>`
      : `<p class="summary empty">${esc(p.relevance || "No summary yet.")}</p>`;
    return `<article class="card" style="--tc:${tc}">
      ${p.group === "Preprints" ? '<div class="pre-badge">Preprint · not peer reviewed</div>' : ""}
      <h2>${p.priority ? '<span class="star" title="Priority: cancer screening">★</span>' : ""}<a href="#/p/${esc(p.id)}">${esc(p.title)}</a></h2>
      <div class="meta"><span class="journal">${esc(p.journal)}</span>${p.pub_date ? " · " + esc(p.pub_date) : ""}${p.authors ? " · " + esc(p.authors) : ""}</div>
      ${summary}
      ${chipsFor(p, { compact: opts.compact })}
      <div class="card-foot"><span>${esc(p.id)} · added ${esc(p.added)}</span>${p.link ? `<a href="${esc(p.link)}" target="_blank" rel="noopener">Full text ↗</a>` : ""}</div>
    </article>`;
  }

  // ---------- views ----------
  function viewBrowse() {
    document.body.dataset.view = "browse";
    $("#sidebar").style.display = "";
    $("#q").value = state.q;
    renderFacets();
    const list = sorted(DATA.filter(p => passes(p, null)));
    const pills = [];
    FACETS.forEach(f => state.sel[f.key].forEach(v => pills.push(`<button class="pill" data-k="${f.key}" data-v="${esc(v)}"><b>${SHORT[f.key]}</b>${esc(v)}<span class="x">✕</span></button>`)));
    if (state.q) pills.push(`<button class="pill" data-q="1"><b>Search</b>“${esc(state.q)}”<span class="x">✕</span></button>`);
    let html = `<div class="toolbar">
        <div class="result-count">${list.length} ${list.length === 1 ? "paper" : "papers"}<small>of ${DATA.length}</small></div>
        <select class="sort" id="sort" aria-label="Sort">
          <option value="added" ${state.sort === "added" ? "selected" : ""}>Newest added</option>
          <option value="priority" ${state.sort === "priority" ? "selected" : ""}>Priority first</option>
          <option value="title" ${state.sort === "title" ? "selected" : ""}>Title A–Z</option>
        </select>
      </div>`;
    if (pills.length) html += `<div class="active">${pills.join("")}</div>`;
    if (!list.length) html += `<div class="empty-state">No papers match these filters.</div>`;
    html += list.slice(0, state.shown).map(p => card(p)).join("");
    if (list.length > state.shown) html += `<button class="load-more" id="more">Show more (${list.length - state.shown} left)</button>`;
    $("#view").innerHTML = html;
  }

  function related(p) {
    const keys = ["topics", "hsr", "methods", "populations", "countries", "data_sources"];
    const mine = new Set(keys.flatMap(k => (p[k] || []).map(v => k + ":" + v)));
    return DATA.filter(o => o.id !== p.id)
      .map(o => ({ o, s: keys.flatMap(k => (o[k] || []).map(v => k + ":" + v)).filter(x => mine.has(x)).length }))
      .filter(x => x.s >= 2).sort((a, b) => b.s - a.s || b.o.added.localeCompare(a.o.added)).slice(0, 5).map(x => x.o);
  }

  function abstractBlock(p) {
    if (p.abstract) {
      const paras = p.abstract.split(/\n\n+/).map(t => {
        const m = t.match(/^([A-Z][A-Za-z ,&\/-]{2,40}):\s+([\s\S]*)$/);
        return m ? `<p><b>${esc(m[1])}:</b> ${esc(m[2])}</p>` : `<p>${esc(t)}</p>`;
      }).join("");
      let h = `<div class="abs-label">Original abstract · ${esc(p.license || "open access")}</div><div class="summary abstract">${paras}</div>`;
      if (p.summary && p.abstract.length < 400) h += `<div class="abs-label">Summary by Claude</div><p class="summary">${esc(p.summary)}</p>`;
      return h;
    }
    if (p.summary) {
      return `<div class="abs-label">Summary by Claude${p.link ? ` · <a href="${esc(p.link)}" target="_blank" rel="noopener">original abstract ↗</a>` : ""}</div><p class="summary">${esc(p.summary)}</p>`;
    }
    return `<p class="summary empty">No summary yet for this paper.</p>`;
  }

  function viewPaper(id) {
    document.body.dataset.view = "paper";
    $("#sidebar").style.display = "none";
    const p = BYID[id];
    if (!p) { $("#view").innerHTML = `<a class="back" href="#/">← All papers</a><div class="empty-state">Paper ${esc(id)} not found.</div>`; return; }
    const row = (k, label) => (p[k] && p[k].length) ? `<dt>${label}</dt><dd>${chipsSingle(k, p[k])}</dd>` : "";
    const rel = related(p);
    $("#view").innerHTML = `<a class="back" href="#/">← All papers</a>
      <article class="detail" style="--tc:${tcolor(p.topics[0])}">
        ${p.group === "Preprints" ? '<div class="pre-badge">Preprint · not peer reviewed</div>' : ""}
        <div class="eyebrow">${esc(p.journal)}${p.pub_date ? " · " + esc(p.pub_date) : ""}</div>
        <h1>${p.priority ? '<span class="star">★</span>' : ""}${esc(p.title)}</h1>
        <div class="meta">${esc(p.authors)}</div>
        ${abstractBlock(p)}
        ${p.link ? `<a class="btn" href="${esc(p.link)}" target="_blank" rel="noopener">Open full text ↗</a>` : ""}
        <dl class="kv">
          ${p.design ? `<dt>Design</dt><dd>${esc(p.design)}</dd>` : ""}
          ${p.relevance ? `<dt>Relevance</dt><dd>${esc(p.relevance)}</dd>` : ""}
          ${row("topics", "Topics")}${row("hsr", "HSR dimension")}${row("methods", "Methods")}
          ${row("populations", "Populations")}${row("countries", "Countries")}${row("data_sources", "Data sources")}
          <dt>Added</dt><dd><a href="#/d/${esc(p.added)}">${esc(p.added)}</a> · ${esc(p.id)}${p.doi ? ` · DOI ${esc(p.doi)}` : ""}</dd>
        </dl>
      </article>
      ${rel.length ? `<section class="related"><h3>Related papers in the library</h3>${rel.map(o => card(o, { compact: true })).join("")}</section>` : ""}`;
    window.scrollTo(0, 0);
  }
  function chipsSingle(k, vals) {
    return `<div class="chips">${vals.map(v => k === "topics"
      ? `<button class="chip topic" style="--tc:${tcolor(v)}" data-go="${k}" data-v="${esc(v)}">${esc(v)}</button>`
      : `<button class="chip" data-go="${k}" data-v="${esc(v)}">${esc(v)}</button>`).join("")}</div>`;
  }

  function viewDay(date) {
    document.body.dataset.view = "day";
    $("#sidebar").style.display = "none";
    const days = [...new Set(DATA.map(p => p.added))].sort();
    const list = sorted(DATA.filter(p => p.added === date));
    const i = days.indexOf(date);
    const prev = i > 0 ? days[i - 1] : (i === -1 ? days.filter(d => d < date).pop() : null);
    const next = i >= 0 && i < days.length - 1 ? days[i + 1] : (i === -1 ? days.find(d => d > date) : null);
    $("#view").innerHTML = `<a class="back" href="#/">← All papers</a>
      <div class="day-head"><h1>Added on ${esc(date)}</h1>
        <div class="day-nav">${prev ? `<a href="#/d/${prev}">← ${prev}</a>` : ""}${next ? `<a href="#/d/${next}">${next} →</a>` : ""}</div></div>
      ${list.length ? list.map(p => card(p)).join("") : `<div class="empty-state">No papers were added on this day.</div>`}`;
    window.scrollTo(0, 0);
  }

  function route() {
    const r = parseHash();
    if (r.view === "paper") viewPaper(r.id);
    else if (r.view === "day") viewDay(r.date);
    else viewBrowse();
  }

  // ---------- events ----------
  document.addEventListener("change", e => {
    const t = e.target;
    if (t.matches(".opt input")) {
      const set = state.sel[t.dataset.k];
      const f = FACETS.find(x => x.key === t.dataset.k);
      if (t.checked) { if (f.single) set.clear(); set.add(t.value); } else set.delete(t.value);
      state.shown = PAGE; writeHash(); viewBrowse();
    } else if (t.id === "sort") { state.sort = t.value; writeHash(); viewBrowse(); }
  });
  document.addEventListener("click", e => {
    const chip = e.target.closest(".chip[data-k]");
    if (chip) {
      if (document.body.dataset.view !== "browse") return goBrowseWith(chip.dataset.k, chip.dataset.v);
      const set = state.sel[chip.dataset.k];
      set.has(chip.dataset.v) ? set.delete(chip.dataset.v) : set.add(chip.dataset.v);
      state.shown = PAGE; writeHash(); viewBrowse(); return;
    }
    const go = e.target.closest("[data-go]");
    if (go) return goBrowseWith(go.dataset.go, go.dataset.v);
    const pill = e.target.closest(".pill");
    if (pill) {
      if (pill.dataset.q) state.q = ""; else state.sel[pill.dataset.k].delete(pill.dataset.v);
      writeHash(); viewBrowse(); return;
    }
    const more = e.target.closest("[data-more]");
    if (more) { state.expanded[more.dataset.more] = !state.expanded[more.dataset.more]; renderFacets(); return; }
    if (e.target.id === "more") { state.shown += PAGE; viewBrowse(); return; }
    if (e.target.id === "clearAll") { FACETS.forEach(f => state.sel[f.key].clear()); state.q = ""; writeHash(); viewBrowse(); return; }
    if (e.target.id === "filtersBtn") { $("#sidebar").classList.toggle("open"); return; }
  });
  let qTimer;
  $("#q").addEventListener("input", e => {
    clearTimeout(qTimer);
    qTimer = setTimeout(() => {
      state.q = e.target.value.trim(); state.shown = PAGE;
      if (document.body.dataset.view !== "browse") history.replaceState(null, "", "#/");
      writeHash(); viewBrowse();
    }, 180);
  });
  window.addEventListener("hashchange", route);

  // ---------- boot ----------
  fetch("data/library.json", { cache: "no-cache" })
    .then(r => r.json())
    .then(j => {
      META = j.meta || {};
      DATA = (j.papers || []).map(p => {
        ["topics", "hsr", "methods", "populations", "countries", "data_sources"].forEach(k => (p[k] = p[k] || []));
        p._hay = [p.title, p.summary, p.abstract, p.authors, p.journal, p.relevance, p.design,
          ...p.topics, ...p.hsr, ...p.methods, ...p.populations, ...p.countries, ...p.data_sources].join(" ").toLowerCase();
        return p;
      });
      DATA.forEach(p => (BYID[p.id] = p));
      $("#footMeta").textContent = `${DATA.length} papers · last updated ${META.generated || ""} · updated daily by the research digest`;
      route();
    })
    .catch(() => { $("#view").innerHTML = `<div class="empty-state">Could not load data/library.json.</div>`; });
})();
