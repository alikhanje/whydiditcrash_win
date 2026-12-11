import { drawTimeline, el, kindMark, sensorCharts, svg } from "/charts.js";

const $ = (id) => document.getElementById(id);
const token = document.querySelector('meta[name="token"]').content;
const LIVE_REFRESH = 5000;

const state = { report: null, selected: null, code: null };

const longDate = new Intl.DateTimeFormat("ru", { day: "numeric", month: "long", year: "numeric" });
const clock = new Intl.DateTimeFormat("ru", { hour: "2-digit", minute: "2-digit" });
const listTime = new Intl.DateTimeFormat("ru", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
const fullTime = new Intl.DateTimeFormat("ru", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" });

const TIME_LABELS = {
  dump: "Время сбоя",
  samples: "Последняя запись датчиков",
  log: "Последний раз система работала",
};

const KIND_LABELS = {
  bsod: "Синий экран",
  power_button_hold: "Выключение кнопкой",
  unexpected_shutdown: "Без синего экрана",
};

function plural(count, one, few, many) {
  const tail = count % 100;
  if (tail > 10 && tail < 20) return many;
  return { 1: one, 2: few, 3: few, 4: few }[count % 10] ?? many;
}

function upperFirst(text) {
  return text[0].toUpperCase() + text.slice(1);
}

async function request(path, method = "GET") {
  let response;
  try {
    response = await fetch(path, { method, headers: { "X-Token": token } });
  } catch {
    throw new Error("Программа закрыта. Запустите её снова.");
  }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}

function showError(error) {
  $("alert").textContent = error.message;
  $("alert").hidden = false;
}

async function work(status, action) {
  $("alert").hidden = true;
  $("status").textContent = status;
  $("content").classList.add("busy");
  for (const id of ["scan", "dumps", "days"]) $(id).disabled = true;
  try {
    $("status").textContent = (await action()) ?? "";
  } catch (error) {
    $("status").textContent = "";
    showError(error);
  } finally {
    $("content").classList.remove("busy");
    for (const id of ["scan", "dumps", "days"]) $(id).disabled = false;
  }
}

function setReport(report) {
  state.report = report;
  const ids = report.incidents.map((incident) => incident.id);
  if (!ids.includes(state.selected)) state.selected = ids[0] ?? null;
  if (!report.summary.repeated.some((item) => item.code === state.code)) state.code = null;
  render();
}

function loadReport() {
  return work("Читаю историю...", async () => {
    setReport(await request(`/api/report?days=${$("days").value}`));
  });
}

function scan() {
  return work("Читаю журнал Windows...", async () => {
    setReport(await request(`/api/scan?days=${$("days").value}`, "POST"));
    return `Журнал проверен в ${clock.format(new Date())}.`;
  });
}

function readDumps() {
  return work("Читаю минидампы. Подтвердите запрос Windows.", async () => {
    const { count, errors } = await request("/api/dumps", "POST");
    setReport(await request(`/api/report?days=${$("days").value}`));
    const failed = errors.length ? ` Не удалось прочитать: ${errors.join("; ")}.` : "";
    return count ? `Разобрано минидампов: ${count}.${failed}` : `Минидампов на этом ПК нет.${failed}`;
  });
}

const matches = (incident) => !state.code || incident.code === state.code;

function select(id) {
  state.selected = id;
  if (!matches(state.report.incidents.find((incident) => incident.id === id))) state.code = null;
  render();
  $("list").querySelector('[aria-current="true"]').scrollIntoView({ block: "nearest" });
}

function filterByCode(code) {
  state.code = state.code === code ? null : code;
  if (state.code) state.selected = state.report.incidents.find(matches).id;
  render();
}

function render() {
  const { incidents } = state.report;
  $("content").classList.toggle("empty", !incidents.length);
  $("timeline").hidden = !incidents.length;
  renderFinding();
  if (!incidents.length) return;
  renderRepeated();
  renderList();
  renderCard();
  drawTimeline($("timeline-plot"), { ...state.report, selected: state.selected, matches, onSelect: select });
}

function replaceKeepingFocus(list, items, focusedSelector) {
  const hadFocus = list.contains(document.activeElement);
  const scroll = list.scrollTop;
  list.replaceChildren(...items);
  list.scrollTop = scroll;
  if (hadFocus) (list.querySelector(focusedSelector) ?? list.querySelector("button"))?.focus({ preventScroll: true });
}

function renderFinding() {
  const { summary, days } = state.report;
  const { total, kinds, repeated } = summary;
  const span = days === 365 ? "год" : `${days} ${plural(days, "день", "дня", "дней")}`;
  $("face").textContent = total ? ":(" : ":)";
  if (!total) {
    $("title").textContent = `За ${span} сбоев не было`;
    $("subtitle").textContent = "Ни синих экранов, ни неожиданных выключений. Чтобы увидеть более старые сбои, выберите другой период.";
    return;
  }
  $("title").textContent = `${total} ${plural(total, "сбой", "сбоя", "сбоев")} за ${span}`;
  const sentences = [];
  if (repeated.length) {
    const [first] = repeated;
    sentences.push(`Чаще всего ${first.code}${first.name ? ` (${first.name})` : ""}: ${first.count} из ${total}.`);
  }
  if (summary.different_codes) {
    sentences.push(`Синие экраны были с разными кодами (${summary.different_codes}): так часто бывает из-за памяти или другого железа, хотя виноват может быть и драйвер. Начните с проверки памяти и сбросьте разгон, если он есть.`);
  }
  $("subtitle").textContent = sentences.join(" ");
  $("timeline-legend").replaceChildren(...Object.entries(KIND_LABELS).filter(([kind]) => kinds[kind])
    .map(([kind, label]) => el("span", {}, kindMark(kind), `${label}: ${kinds[kind]}`)));
}

function renderRepeated() {
  const { repeated } = state.report.summary;
  $("repeated-block").hidden = !repeated.length;
  const most = Math.max(...repeated.map((item) => item.count));
  replaceKeepingFocus($("repeated"), repeated.map((item) => {
    const place = item.same_place > 1 ? `, из них ${item.same_place} в одном месте кода` : "";
    const bar = svg("svg", { "aria-hidden": "true" },
      svg("rect", { width: `${(100 * item.count) / most}%`, height: 12, rx: 2 }));
    return el("li", {}, el("button", {
      type: "button",
      title: `${item.name ?? "Нет в справочнике"}: ${item.count}${place}`,
      "aria-pressed": String(state.code === item.code),
      onclick: () => filterByCode(item.code),
    }, el("span", { className: "code" }, item.code), bar, el("span", { className: "count" }, String(item.count))));
  }), '[aria-pressed="true"]');
}

function renderList() {
  $("list-title").textContent = state.code ? `Сбои с кодом ${state.code}` : "Все сбои";
  $("clear").hidden = !state.code;
  replaceKeepingFocus($("list"), state.report.incidents.filter(matches).map((incident) => el("li", {}, el("button", {
    type: "button",
    "aria-current": String(incident.id === state.selected),
    onclick: () => select(incident.id),
  },
  el("span", { className: "when" }, listTime.format(new Date(incident.time))),
  el("span", { className: "code" }, incident.code ?? ""),
  el("span", { className: "what" }, incident.name ?? incident.type_label)))), '[aria-current="true"]');
}

function renderCard() {
  const incident = state.report.incidents.find((item) => item.id === state.selected);
  const fact = (label, value, className = "") => el("div", {}, el("dt", {}, label), el("dd", { className }, value));
  const facts = [];
  if (TIME_LABELS[incident.time_source]) {
    facts.push(fact(TIME_LABELS[incident.time_source], fullTime.format(new Date(incident.time))));
  }
  facts.push(fact("Перезагрузка", fullTime.format(new Date(incident.reboot))));
  if (incident.code) facts.push(fact("Код", incident.code, "code"));

  $("card").replaceChildren(
    el("p", { className: "when" }, `${incident.type_label}, ${longDate.format(new Date(incident.time))}`),
    el("h2", {}, incident.name ?? incident.type_label),
    el("p", { className: "meaning" }, incident.meaning),
    el("dl", { className: "facts" }, ...facts),
    ...adviceBlock(incident),
    ...(incident.repeats ? [block("Повторы", el("p", {}, incident.repeats))] : []),
    ...dumpBlock(incident),
    ...samplesBlock(incident),
  );
}

function block(title, ...content) {
  return el("section", { className: "block" }, el("h3", {}, title), ...content);
}

function adviceBlock({ check, causes }) {
  const list = (title, tag, items) =>
    el("section", {}, el("h3", {}, title), el(tag, {}, ...items.map((item) => el("li", {}, upperFirst(item)))));
  if (!check.length) return [];
  return [el("div", { className: "advice" },
    list("Что проверить", "ol", check), list("Возможные причины", "ul", causes))];
}

function dumpBlock({ dump, type }) {
  if (dump) return [block("Из минидампа", el("p", {}, dump.place), el("p", {}, dump.stack))];
  if (type !== "bsod") return [];
  return [block("Из минидампа",
    el("p", { className: "hint" }, "Минидамп этого сбоя ещё не разобран, или Windows его не сохранила."))];
}

function samplesBlock({ samples, warnings }) {
  if (!samples.length) return [];
  return [block("Последние минуты перед сбоем",
    ...warnings.map((warning) => el("p", { className: "warning" }, warning)),
    el("div", { className: "charts" }, ...sensorCharts(samples)))];
}

async function refreshLive() {
  if (document.hidden) return;
  let data;
  try {
    data = await request("/api/live");
  } catch {
    return;
  }
  if (!$("recording").disabled) $("recording").checked = data.recording;
  if (data.samples.length) {
    $("sensors-note").textContent = data.recording ? "Обновляется каждые 5 секунд." : "Запись остановлена.";
    if (!$("live").matches(":hover")) {
      $("live").replaceChildren(...sensorCharts(data.samples, { to: Math.floor(Date.now() / 1000) }));
    }
    return;
  }
  $("live").replaceChildren();
  $("sensors-note").textContent = data.recording
    ? "Запись включена, первые данные появятся через несколько секунд."
    : "Включите запись, и при следующем сбое в его карточке будут температура, загрузка и память за последние минуты. Запись работает и после закрытия страницы, включается вместе с Windows и хранит 7 дней.";
}

async function toggleRecording() {
  const box = $("recording");
  box.disabled = true;
  try {
    box.checked = (await request(`/api/recording?enabled=${Number(box.checked)}`, "POST")).recording;
  } catch (error) {
    box.checked = !box.checked;
    showError(error);
  } finally {
    box.disabled = false;
    refreshLive();
  }
}

function watchProgram() {
  const connection = new EventSource(`/api/alive?token=${encodeURIComponent(token)}`);
  connection.onerror = () => {
    connection.close();
    showError(new Error("Программа закрыта. Запустите её снова, чтобы обновить данные."));
  };
}

const savedDays = localStorage.getItem("days");
$("days").value = [...$("days").options].some((option) => option.value === savedDays) ? savedDays : "90";
$("days").addEventListener("change", () => {
  localStorage.setItem("days", $("days").value);
  scan();
});
$("scan").addEventListener("click", scan);
$("dumps").addEventListener("click", readDumps);
$("clear").addEventListener("click", () => filterByCode(state.code));
$("recording").addEventListener("change", toggleRecording);

watchProgram();
refreshLive();
setInterval(refreshLive, LIVE_REFRESH);
await loadReport();
await scan();
