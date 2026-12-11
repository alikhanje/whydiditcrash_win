const SVG = "http://www.w3.org/2000/svg";
const DAY = 86400000;
const BREAK_SECONDS = 30;
const KINDS = ["bsod", "power_button_hold", "unexpected_shutdown"];

const GROUPS = [
  { title: "Температура, °C", unit: "°C", series: [["gpu_temp", "Видеокарта", "blue"], ["zone_temp", "Датчик ПК", "orange"]] },
  { title: "Загрузка, %", unit: "%", series: [["gpu_load", "Видеокарта", "blue"], ["cpu_load", "Процессор", "aqua"]] },
  { title: "Память, %", unit: "%", series: [["memory_load", "Оперативная", "violet"], ["commit_load", "С файлом подкачки", "yellow"]] },
];

const shortDate = new Intl.DateTimeFormat("ru", { day: "numeric", month: "short" });
const clock = new Intl.DateTimeFormat("ru", { hour: "2-digit", minute: "2-digit" });
const exactClock = new Intl.DateTimeFormat("ru", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key in node) node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children);
  return node;
}

export function svg(tag, attributes = {}, ...children) {
  const node = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  node.append(...children);
  return node;
}

const resizeObserver = new ResizeObserver((entries) => entries.forEach(({ target }) => target.redraw()));

function keepDrawn(plot, draw) {
  plot.redraw = () => {
    if (plot.clientWidth) draw(plot.clientWidth, plot.clientHeight);
  };
  resizeObserver.observe(plot);
  plot.redraw();
}

function showTip(plot, x, content) {
  let tip = plot.querySelector(".tip");
  if (!tip) plot.append((tip = el("div", { className: "tip" })));
  tip.replaceChildren(...content);
  tip.hidden = false;
  const left = x + tip.offsetWidth + 14 > plot.clientWidth ? x - tip.offsetWidth - 12 : x + 12;
  tip.style.left = `${Math.max(0, left)}px`;
}

function hideTip(plot) {
  const tip = plot.querySelector(".tip");
  if (tip) tip.hidden = true;
}

function startOfDay(time) {
  const date = new Date(time);
  return new Date(date.getFullYear(), date.getMonth(), date.getDate());
}

export function kindMark(kind) {
  return svg("svg", { viewBox: "0 0 12 12", "aria-hidden": "true" },
    svg("rect", { x: 1, y: 1, width: 10, height: 10, rx: 2, class: `cell ${kind}` }));
}

export function drawTimeline(plot, { incidents, days, selected, matches, onSelect }) {
  keepDrawn(plot, (width, height) => {
    const bottom = height - 24;
    const today = startOfDay(Date.now());
    const step = [1, 2, 7, 14, 31].find((size) => width / Math.ceil((days + 1) / size) >= 9) ?? 31;
    const count = Math.ceil((days + 1) / step);
    const slot = width / count;
    const bins = Array.from({ length: count }, () => []);
    for (const incident of incidents) {
      const age = Math.max(0, Math.round((today - startOfDay(incident.time)) / DAY));
      bins[Math.max(0, count - 1 - Math.floor(age / step))].push(incident);
    }
    const tallest = Math.max(1, ...bins.map((bin) => bin.length));
    const size = Math.min(16, slot - 2, bottom / tallest - 2);
    const picture = svg("svg", { role: "img", "aria-label": `Сбои по дням, всего ${incidents.length}. Полный список ниже.` },
      svg("line", { class: "axis", x1: 0, x2: width, y1: bottom + 0.5, y2: bottom + 0.5 }));

    const labels = Math.min(days, Math.max(2, Math.floor(width / 130)));
    for (let i = 0; i <= labels; i++) {
      const ago = Math.round((days * (labels - i)) / labels);
      const date = new Date(today.getFullYear(), today.getMonth(), today.getDate() - ago);
      const anchor = i === 0 ? "start" : i === labels ? "end" : "middle";
      picture.append(svg("text", { x: (width * i) / labels, y: height - 5, "text-anchor": anchor },
        i === labels ? "сегодня" : shortDate.format(date)));
    }

    bins.forEach((bin, index) => {
      if (!bin.length) return;
      bin.sort((a, b) => KINDS.indexOf(a.type) - KINDS.indexOf(b.type) || a.id - b.id);
      const center = slot * (index + 0.5);
      const group = svg("g");
      bin.forEach((incident, level) => {
        const box = {
          x: center - size / 2, y: bottom - (level + 1) * (size + 2),
          width: size, height: size, rx: Math.min(2, size / 4),
        };
        const cell = svg("rect", { ...box, class: `cell ${incident.type}${matches(incident) ? "" : " dim"}` });
        cell.addEventListener("click", () => onSelect(incident.id));
        group.append(cell);
        if (incident.id === selected) group.append(svg("rect", { ...box, class: "selected" }));
      });
      group.addEventListener("pointerenter", () => showTip(plot, center, binSummary(bin, step)));
      group.addEventListener("pointerleave", () => hideTip(plot));
      picture.append(group);
    });
    plot.replaceChildren(picture);
  });
}

function binSummary(bin, step) {
  const newest = [...bin].sort((a, b) => b.id - a.id);
  const day = (incident) => shortDate.format(new Date(incident.time));
  const rows = newest.slice(0, 5).map((incident) => el("div", {},
    el("b", {}, `${step > 1 ? `${day(incident)}, ` : ""}${clock.format(new Date(incident.time))}`),
    incident.code ?? incident.type_label));
  if (step === 1) rows.unshift(el("div", {}, day(bin[0])));
  if (newest.length > 5) rows.push(el("div", {}, `и ещё ${newest.length - 5}`));
  return rows;
}

function lineKey(color) {
  return svg("svg", { viewBox: "0 0 16 4", "aria-hidden": "true" },
    svg("line", { x1: 2, x2: 14, y1: 2, y2: 2, "stroke-width": 3, "stroke-linecap": "round", class: `stroke-${color}` }));
}

function linePath(points) {
  let path = "", previous = null;
  for (const { x, y, time } of points) {
    const command = previous === null || time - previous > BREAK_SECONDS ? "M" : "L";
    path += `${command}${x.toFixed(1)},${y.toFixed(1)}`;
    previous = time;
  }
  return path;
}

export function sensorCharts(samples, { from, to } = {}) {
  const start = from ?? samples[0].time, end = to ?? samples.at(-1).time;
  return GROUPS.map((group) => sensorChart(group, samples, start, end)).filter(Boolean);
}

function sensorChart(group, samples, from, to) {
  const series = group.series.filter(([field]) => samples.some((sample) => sample[field] !== null));
  if (!series.length) return null;
  const keys = el("div", { className: "keys" }, ...series.map(([field, label, color]) => {
    const values = samples.map((sample) => sample[field]).filter((value) => value !== null);
    const lowest = Math.min(...values), highest = Math.max(...values);
    const range = lowest === highest ? "" : ` от ${lowest} до ${highest}`;
    return el("div", {}, lineKey(color),
      el("span", {}, label, el("span", { className: "range" }, range)),
      el("b", {}, `${values.at(-1)} ${group.unit}`));
  }));
  const plot = el("div", { className: "plot" });

  keepDrawn(plot, (width, height) => {
    const left = 30, right = width - 6, top = 10, bottom = height - 24;
    const x = (time) => left + ((time - from) / Math.max(1, to - from)) * (right - left);
    const y = (value) => bottom - (Math.min(100, value) / 100) * (bottom - top);
    const picture = svg("svg", { role: "img", "aria-label": group.title });
    for (const value of [0, 50, 100]) {
      picture.append(svg("line", { class: "grid", x1: left, x2: right, y1: y(value), y2: y(value) }),
        svg("text", { x: left - 6, y: y(value) + 4, "text-anchor": "end" }, value));
    }
    const format = to - from > 900 ? clock : exactClock;
    picture.append(svg("text", { x: left, y: height - 5 }, format.format(from * 1000)),
      svg("text", { x: right, y: height - 5, "text-anchor": "end" }, format.format(to * 1000)));
    for (const [field, , color] of series) {
      const points = samples.filter((sample) => sample[field] !== null)
        .map((sample) => ({ x: x(sample.time), y: y(sample[field]), time: sample.time }));
      picture.append(svg("path", { class: `series stroke-${color}`, d: linePath(points) }));
    }
    const cross = svg("line", { class: "cross", y1: top, y2: bottom });
    picture.append(cross);
    plot.replaceChildren(picture);

    plot.onpointermove = (event) => {
      const position = event.clientX - plot.getBoundingClientRect().left;
      const nearest = samples.reduce((best, sample) =>
        Math.abs(x(sample.time) - position) < Math.abs(x(best.time) - position) ? sample : best);
      cross.setAttribute("x1", x(nearest.time));
      cross.setAttribute("x2", x(nearest.time));
      cross.style.visibility = "visible";
      showTip(plot, x(nearest.time), [
        el("div", {}, exactClock.format(nearest.time * 1000)),
        ...series.filter(([field]) => nearest[field] !== null).map(([field, label, color]) =>
          el("div", {}, lineKey(color), el("b", {}, `${nearest[field]} ${group.unit}`), label)),
      ]);
    };
    plot.onpointerleave = () => {
      cross.style.visibility = "hidden";
      hideTip(plot);
    };
  });
  return el("section", { className: "chart" }, el("h3", {}, group.title), plot, keys);
}
