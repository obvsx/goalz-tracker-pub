function renderSparkline(points, opts = {}) {
  const w = opts.width || 84, h = opts.height || 20, pad = 2;
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("width", w); svg.setAttribute("height", h);
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  const vals = points.map(p => p.value).filter(v => v !== null);
  if (vals.length < 2) return svg;
  const min = Math.min(...vals), max = Math.max(...vals);
  const span = max - min || 1;
  const x = i => pad + (i * (w - 2 * pad)) / (points.length - 1);
  const y = v => h - pad - ((v - min) / span) * (h - 2 * pad);
  let d = "", started = false;
  points.forEach((p, i) => {
    if (p.value === null) { started = false; return; }
    d += `${started ? "L" : "M"}${x(i).toFixed(1)} ${y(p.value).toFixed(1)} `;
    started = true;
  });
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", d.trim());
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", "var(--ink)");
  path.setAttribute("stroke-width", "1.25");
  svg.appendChild(path);
  let lastIdx = -1;
  for (let i = points.length - 1; i >= 0; i--) {
    if (points[i].value !== null) { lastIdx = i; break; }
  }
  if (lastIdx !== -1) {
    const dot = document.createElementNS(svg.namespaceURI, "circle");
    dot.setAttribute("cx", x(lastIdx)); dot.setAttribute("cy", y(points[lastIdx].value));
    dot.setAttribute("r", "2"); dot.setAttribute("fill", "var(--accent)");
    svg.appendChild(dot);
  }
  return svg;
}
