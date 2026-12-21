(() => {
  const root = document.getElementById("compare");
  const runs = JSON.parse(document.getElementById("chart-data").textContent);
  const NS = "http://www.w3.org/2000/svg";
  const SLOTS = 8;
  const FIELDS = [["title", "title"], ["author", "author"], ["author_exact", "exact names"], ["year", "year"]];
  const STORE = "ifage-results-runs";
  const tip = document.getElementById("tip");

  runs.forEach((r, i) => {
    r.color = `var(--c${(i % SLOTS) + 1})`;
    r.dashed = i >= SLOTS;
  });
  try {
    const saved = JSON.parse(localStorage.getItem(STORE) || "null");
    if (saved) runs.forEach(r => { if (r.run in saved) r.checked = saved[r.run]; });
  } catch (e) {}

  function svg(tag, attrs, ...children) {
    const node = document.createElementNS(NS, tag);
    Object.entries(attrs || {}).forEach(([k, v]) => node.setAttribute(k, v));
    node.append(...children);
    return node;
  }

  function swatch(r) {
    return svg("svg", {width: 22, height: 10, "aria-hidden": "true"},
      svg("line", {x1: 1, x2: 21, y1: 5, y2: 5, stroke: r.color, "stroke-width": 3, "stroke-linecap": "round",
        "stroke-dasharray": r.dashed ? "4 3" : ""}));
  }

  function save() {
    try { localStorage.setItem(STORE, JSON.stringify(Object.fromEntries(runs.map(r => [r.run, r.checked])))); } catch (e) {}
  }

  function toggles() {
    const box = document.getElementById("run-toggles");
    runs.forEach(r => {
      const input = Object.assign(document.createElement("input"), {type: "checkbox", checked: r.checked});
      input.addEventListener("change", () => { r.checked = input.checked; save(); draw(); });
      r.input = input;
      const label = document.createElement("label");
      label.append(input, swatch(r), r.run);
      box.append(label);
    });
    const bulk = document.createElement("span");
    bulk.className = "bulk";
    [["all", true], ["none", false]].forEach(([text, value], i) => {
      const b = Object.assign(document.createElement("button"), {type: "button", textContent: text});
      b.addEventListener("click", () => { runs.forEach(r => { r.checked = value; r.input.checked = value; }); save(); draw(); });
      bulk.append(i ? " · " : "", b);
    });
    box.append(bulk);
  }

  function showTip(event, head, rows) {
    tip.replaceChildren();
    const h = document.createElement("div");
    h.className = "head";
    h.textContent = head;
    tip.append(h);
    rows.forEach(([r, value]) => {
      const row = document.createElement("div");
      row.className = "row";
      const name = document.createElement("span");
      const mark = document.createElement("i");
      mark.style.background = r.color;
      name.append(mark, r.run);
      const v = document.createElement("strong");
      v.textContent = value === null || value === undefined ? "–" : value.toFixed(3);
      row.append(name, v);
      tip.append(row);
    });
    tip.hidden = false;
    const box = root.getBoundingClientRect();
    const x = event.clientX - box.left + 14, y = event.clientY - box.top + 14;
    tip.style.left = `${Math.min(x, box.width - tip.offsetWidth - 4)}px`;
    tip.style.top = `${y}px`;
  }

  function hideTip() { tip.hidden = true; }

  function yRange(values) {
    const lo = Math.min(...values);
    return [Math.max(0, Math.floor(lo * 10) / 10), 1];
  }

  function empty(target, text) {
    target.replaceChildren(svg("svg", {viewBox: "0 0 720 60"}, svg("text", {x: 360, y: 34, "text-anchor": "middle", class: "empty"}, text)));
  }

  function f1Chart() {
    const target = document.getElementById("f1-chart");
    const metric = root.querySelector("input[name=f1]:checked").value;
    const shown = runs.filter(r => r.checked && r.f1[metric].length);
    if (!shown.length) return empty(target, "No checked run has per-epoch F1 (needs trainer_state.json)");
    const W = 720, H = 296, left = 40, right = 12, top = 10, bottom = 44, pw = W - left - right, ph = H - top - bottom;
    const points = shown.flatMap(r => r.f1[metric]);
    const maxX = Math.max(1, Math.ceil(Math.max(...points.map(p => p[0]))));
    const [lo, hi] = yRange(points.map(p => p[1]));
    const x = e => left + pw * e / maxX;
    const y = v => top + ph * (1 - (v - lo) / (hi - lo));
    const chart = svg("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `val span F1 per epoch, ${metric}`});
    for (let v = lo; v <= hi + 1e-9; v += 0.1) {
      chart.append(svg("line", {x1: left, x2: W - right, y1: y(v), y2: y(v), class: "grid"}),
        svg("text", {x: left - 6, y: y(v) + 4, "text-anchor": "end"}, v.toFixed(1)));
    }
    for (let e = 0; e <= maxX; e += 1) chart.append(svg("text", {x: x(e), y: top + ph + 16, "text-anchor": "middle"}, String(e)));
    chart.append(svg("text", {x: left + pw / 2, y: H - 4, "text-anchor": "middle"}, "epoch"));
    const hair = svg("line", {x1: 0, x2: 0, y1: top, y2: top + ph, class: "hair", visibility: "hidden"});
    chart.append(hair);
    shown.forEach(r => {
      const pts = r.f1[metric];
      if (pts.length > 1) chart.append(svg("polyline", {points: pts.map(p => `${x(p[0])},${y(p[1])}`).join(" "), fill: "none",
        stroke: r.color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-dasharray": r.dashed ? "6 4" : ""}));
      pts.forEach(p => chart.append(svg("circle", {cx: x(p[0]), cy: y(p[1]), r: 4, fill: r.color, stroke: "var(--card)", "stroke-width": 2})));
    });
    const epochs = [...new Set(points.map(p => p[0]))].sort((a, b) => a - b);
    const hit = svg("rect", {x: left, y: top, width: pw, height: ph, fill: "transparent"});
    hit.addEventListener("mousemove", event => {
      const box = chart.getBoundingClientRect();
      const e = (event.clientX - box.left) * W / box.width;
      const near = epochs.reduce((a, b) => Math.abs(x(b) - e) < Math.abs(x(a) - e) ? b : a);
      hair.setAttribute("x1", x(near));
      hair.setAttribute("x2", x(near));
      hair.setAttribute("visibility", "visible");
      const rows = shown.map(r => [r, (r.f1[metric].find(p => p[0] === near) || [])[1]]).filter(([, v]) => v !== undefined)
        .sort((a, b) => b[1] - a[1]);
      showTip(event, `epoch ${+near.toFixed(2)} · ${metric === "all" ? "span F1" : `${metric} F1`}`, rows);
    });
    hit.addEventListener("mouseleave", () => { hair.setAttribute("visibility", "hidden"); hideTip(); });
    chart.append(hit);
    target.replaceChildren(chart);
  }

  function scoreChart() {
    const target = document.getElementById("score-chart");
    const split = root.querySelector("input[name=split]:checked").value;
    const shown = runs.filter(r => r.checked && r.scores[split]);
    if (!shown.length) return empty(target, `No checked run is scored on ${split}`);
    const W = 720, H = 260, left = 40, right = 12, top = 10, bottom = 28, pw = W - left - right, ph = H - top - bottom;
    const groupW = pw / FIELDS.length, gap = 2;
    const bar = Math.min(22, (groupW - 24 - gap * (shown.length - 1)) / shown.length);
    const y = v => top + ph * (1 - v);
    const chart = svg("svg", {viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `document accuracy per field, ${split}`});
    [0, 0.25, 0.5, 0.75, 1].forEach(v => chart.append(svg("line", {x1: left, x2: W - right, y1: y(v), y2: y(v), class: "grid"}),
      svg("text", {x: left - 6, y: y(v) + 4, "text-anchor": "end"}, v.toFixed(2))));
    FIELDS.forEach(([field, label], g) => {
      const width = shown.length * bar + (shown.length - 1) * gap;
      const x0 = left + g * groupW + (groupW - width) / 2;
      shown.forEach((r, i) => {
        const value = r.scores[split][field];
        if (value === null || value === undefined) return;
        const bx = x0 + i * (bar + gap), h = Math.max(2, ph * value), by = y(value), rad = Math.min(4, h / 2, bar / 2);
        const d = `M${bx},${y(0)} V${by + rad} Q${bx},${by} ${bx + rad},${by} H${bx + bar - rad} Q${bx + bar},${by} ${bx + bar},${by + rad} V${y(0)} Z`;
        chart.append(svg("path", {d, fill: r.color, "fill-opacity": r.dashed ? 0.45 : 1, stroke: r.dashed ? r.color : "none",
          "stroke-dasharray": r.dashed ? "3 2" : ""}));
      });
      const hit = svg("rect", {x: left + g * groupW, y: top, width: groupW, height: ph, fill: "transparent"});
      hit.addEventListener("mousemove", event => showTip(event, `${label} · ${split}`,
        shown.map(r => [r, r.scores[split][field]]).sort((a, b) => (b[1] ?? -1) - (a[1] ?? -1))));
      hit.addEventListener("mouseleave", hideTip);
      chart.append(hit, svg("text", {x: left + g * groupW + groupW / 2, y: H - 10, "text-anchor": "middle"}, label));
    });
    chart.append(svg("line", {x1: left, x2: W - right, y1: y(0), y2: y(0), class: "axis"}));
    target.replaceChildren(chart);
  }

  function draw() { hideTip(); f1Chart(); scoreChart(); }

  toggles();
  root.querySelectorAll("input[name=f1], input[name=split]").forEach(i => i.addEventListener("change", draw));
  draw();
})();
