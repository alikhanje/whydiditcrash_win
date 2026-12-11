import { request } from "/api.js";
import { el } from "/charts.js";

const KEY_PAGE = "https://aistudio.google.com/apikey";
const MAX_QUESTION = 2000;

const waiting = new Map();
const drafts = new Map();

export function assistantBlock(id, days) {
  const body = el("div", {}, hint("Загружаю..."));
  const chat = { id, query: `days=${days}&id=${id}`, body, data: null };
  open(chat);
  return el("section", { className: "block assistant" }, el("h3", {}, "ИИ-ассистент"), body);
}

async function open(chat, problem = null) {
  try {
    chat.data = await request(`/api/assistant?${chat.query}`);
  } catch (error) {
    chat.body.replaceChildren(problemText(error.message));
    return;
  }
  if (waiting.has(chat.id)) showWaiting(chat);
  else showChat(chat, problem);
}

function show(chat, ...content) {
  chat.body.replaceChildren(...content.filter(Boolean));
}

function showChat(chat, problem = null) {
  const { connected, messages } = chat.data;
  if (!messages.length && connected && (problem || drafts.has(chat.id))) return showPreview(chat, problem);
  const start = messages.length
    ? null
    : hint("Gemini посмотрит на код ошибки, драйверы, повторы и показания датчиков и предположит причину. Перед отправкой вы увидите, какие данные уйдут.");
  const next = connected
    ? (messages.length ? questionForm(chat) : button("Спросить ИИ", () => showPreview(chat), "main"))
    : button("Подключить Gemini", () => showKeyForm(chat), "main");
  show(chat, start, ...messages.map(messageView), problem && problemText(problem), next, footer(chat));
}

function footer(chat) {
  const { connected, messages } = chat.data;
  return el("p", { className: "links" },
    ...(messages.length ? [button("Начать заново", () => forgetChat(chat), "link")] : []),
    ...(connected ? [button("Удалить ключ Gemini", () => forgetKey(chat), "link")] : []));
}

function showKeyForm(chat) {
  const input = el("input", { type: "password", id: "gemini-key", autocomplete: "off", spellcheck: false, required: true });
  const submit = el("button", { type: "submit", className: "main" }, "Подключить");
  const problem = el("div");
  const form = el("form", {},
    el("ol", { className: "steps" },
      el("li", {}, "Откройте ", el("a", { href: KEY_PAGE, target: "_blank", rel: "noopener noreferrer" }, "Google AI Studio"),
        " и создайте ключ. Он бесплатный, аккаунт Google должен быть 18+."),
      el("li", {}, "Скопируйте ключ и вставьте его сюда. Никому его не показывайте.")),
    el("label", { htmlFor: "gemini-key" }, "Ключ Gemini"), input, problem,
    el("div", { className: "buttons" }, submit, button("Отмена", () => showChat(chat))),
    hint("Ключ хранится только на этом ПК, зашифрован средствами Windows и отправляется только в Google."));
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    submit.disabled = true;
    submit.textContent = "Проверяю...";
    try {
      await request("/api/key", "POST", { key: input.value });
      await open(chat);
    } catch (error) {
      problem.replaceChildren(problemText(error.message));
      submit.disabled = false;
      submit.textContent = "Подключить";
      input.focus();
    }
  });
  show(chat, form);
  input.focus();
}

function showPreview(chat, problem = null) {
  const field = questionField(chat, "Ваш вопрос, если хотите что-то уточнить сразу");
  show(chat,
    el("p", {}, "В Google уйдут ваш вопрос и этот текст:"),
    el("pre", { tabIndex: 0 }, chat.data.facts),
    hint("Пути к файлам и ваше имя в Windows вырезаны. На бесплатном тарифе Google может использовать запрос для улучшения своих продуктов, а его сотрудники могут его прочитать, поэтому не пишите личное."),
    field.label, field.input, problem && problemText(problem),
    el("div", { className: "buttons" },
      button("Отправить в Gemini", () => ask(chat, field.input.value), "main"),
      button("Отмена", () => {
        drafts.delete(chat.id);
        showChat(chat);
      })),
  );
  field.input.focus({ preventScroll: true });
}

function questionField(chat, title) {
  const input = el("textarea", { id: "question", rows: 2, maxLength: MAX_QUESTION, value: drafts.get(chat.id) ?? "" });
  input.addEventListener("input", () => {
    if (input.value) drafts.set(chat.id, input.value);
    else drafts.delete(chat.id);
  });
  return { input, label: el("label", { htmlFor: "question" }, title) };
}

function questionForm(chat) {
  const field = questionField(chat, "Уточняющий вопрос");
  field.input.required = true;
  const form = el("form", {}, field.label, field.input,
    el("div", { className: "buttons" }, el("button", { type: "submit", className: "main" }, "Отправить")));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (field.input.value.trim()) ask(chat, field.input.value);
  });
  return form;
}

function ask(chat, question) {
  const job = request(`/api/assistant?${chat.query}`, "POST", { question });
  waiting.set(chat.id, { question, job });
  job.then(() => drafts.delete(chat.id), () => {}).finally(() => waiting.delete(chat.id));
  showWaiting(chat);
}

async function showWaiting(chat) {
  const { question, job } = waiting.get(chat.id);
  show(chat, ...chat.data.messages.map(messageView), question.trim() && questionView(question),
    el("p", { className: "thinking", role: "status" }, "Gemini думает. Обычно это занимает до минуты."));
  let problem = null;
  try {
    await job;
  } catch (error) {
    problem = error.message;
  }
  if (chat.body.isConnected) await open(chat, problem);
}

async function forgetChat(chat) {
  try {
    await request(`/api/assistant/forget?${chat.query}`, "POST");
    await open(chat);
  } catch (error) {
    showChat(chat, error.message);
  }
}

async function forgetKey(chat) {
  try {
    await request("/api/key/forget", "POST");
    await open(chat);
  } catch (error) {
    showChat(chat, error.message);
  }
}

function messageView({ question, answer, is_cut }) {
  return el("div", { className: "message" }, ...(question ? [questionView(question)] : []),
    el("div", { className: "answer" },
      el("p", { className: "label" }, "Предположение ИИ, может быть неверным"),
      ...formatAnswer(answer),
      ...(is_cut ? [hint("Ответ получился слишком длинным и обрезан.")] : [])));
}

function questionView(question) {
  return el("p", { className: "question" }, question);
}

function formatAnswer(text) {
  const blocks = [];
  for (const line of text.split("\n").map((row) => row.trim())) {
    const item = /^(?:([-*•])|(\d+)[.)])\s+(.*)$/.exec(line);
    const last = blocks.at(-1);
    if (item) {
      const tag = item[1] ? "UL" : "OL";
      const list = last?.tagName === tag ? last : el(tag, tag === "OL" ? { start: Number(item[2]) } : {});
      if (list !== last) blocks.push(list);
      list.append(el("li", {}, ...formatBold(item[3])));
    } else if (line) {
      blocks.push(el("p", {}, ...formatBold(line.replace(/^#+\s+/, ""))));
    }
  }
  return blocks;
}

function formatBold(text) {
  return text.split(/\*\*(.+?)\*\*/).map((part, index) => (index % 2 ? el("b", {}, part) : part.replaceAll("`", "")));
}

function button(title, onclick, className = "") {
  return el("button", { type: "button", className, onclick }, title);
}

function hint(text) {
  return el("p", { className: "hint" }, text);
}

function problemText(text) {
  return el("p", { className: "problem", role: "alert" }, text);
}
