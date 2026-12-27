"use strict";

const tasks = [
  { id: "spec", name: "Спецификация запуска", state: "done", description: "Зафиксированы цель, границы и критерии приёмки." },
  { id: "design", name: "Проектирование интерфейса", state: "done", description: "Определены основные состояния, навигация и материалы." },
  { id: "assets", name: "Подготовка компонентов", state: "done", description: "Подготовлены компоненты и базовые стили интерфейса." },
  { id: "build", name: "Сборка рабочего экрана", state: "running", description: "Собирается экран диспетчерской и подключаются локальные взаимодействия." },
  { id: "verify", name: "Проверка результата", state: "pending", description: "Предстоит проверить сценарии, клавиатуру и адаптивную вёрстку." },
];
const events = [
  { title: "Началась сборка экрана", time: "Сейчас" },
  { title: "Компоненты подготовлены", time: "2 мин назад" },
  { title: "Дизайн принят", time: "8 мин назад" },
  { title: "Спецификация сохранена", time: "12 мин назад" },
];
const labels = { done: "Готово", running: "В работе", pending: "Ожидает" };
const viewNames = { overview: "Обзор", tasks: "Задачи", events: "События" };
const $ = (selector) => document.querySelector(selector);
const all = (selector) => Array.from(document.querySelectorAll(selector));
let filter = "all";
let selectedTask = null;

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(svg.namespaceURI, "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

function renderTasks(container, items) {
  container.replaceChildren();
  if (!items.length) {
    const empty = document.createElement("p");
    empty.className = "dialog-note";
    empty.textContent = "Задач с таким статусом пока нет.";
    container.append(empty);
    return;
  }
  for (const task of items) {
    const row = document.createElement("button");
    row.className = "task-row";
    const symbol = document.createElement("span");
    symbol.className = `task-icon ${task.state}`;
    symbol.append(icon(task.state === "done" ? "check" : task.state === "running" ? "play" : "clock"));
    const name = document.createElement("span");
    name.className = "task-name";
    name.textContent = task.name;
    const status = document.createElement("span");
    status.className = `status ${task.state}`;
    status.textContent = labels[task.state];
    row.append(symbol, name, status);
    row.addEventListener("click", () => openTask(task));
    container.append(row);
  }
}

function renderEvents(container, items) {
  container.replaceChildren();
  for (const event of items) {
    const row = document.createElement("div");
    row.className = "event";
    const dot = document.createElement("span");
    dot.className = "event-dot";
    dot.setAttribute("aria-hidden", "true");
    const body = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = event.title;
    const time = document.createElement("span");
    time.className = "event-time";
    time.textContent = event.time;
    body.append(title, time);
    row.append(dot, body);
    container.append(row);
  }
}

function render() {
  const done = tasks.filter((task) => task.state === "done").length;
  const percent = Math.round(done / tasks.length * 100);
  $("#progress-text").textContent = `${done} из ${tasks.length} задач`;
  $("#progress-percent").textContent = `${percent}%`;
  $("#progress-fill").style.width = `${percent}%`;
  $(".progress-track").setAttribute("aria-valuenow", String(percent));
  $("#run-state").textContent = done === tasks.length ? "Запуск завершён" : "Запуск выполняется";
  $("#task-count").textContent = tasks.length;
  renderTasks($("#overview-tasks"), tasks);
  renderTasks($("#all-tasks"), tasks.filter((task) => filter === "all" || task.state === filter));
  renderEvents($("#overview-events"), events.slice(0, 3));
  renderEvents($("#all-events"), events);
}

function showView() {
  const requested = location.hash.slice(1);
  const view = Object.hasOwn(viewNames, requested) ? requested : "overview";
  for (const name of Object.keys(viewNames)) $(`#${name}-view`).hidden = name !== view;
  $("#crumb").textContent = viewNames[view];
  for (const button of all("[data-view]")) {
    const active = button.dataset.view === view;
    button.classList.toggle("active", active);
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
}

function openTask(task) {
  selectedTask = task;
  $("#task-title").textContent = task.name;
  $("#task-description").textContent = task.description;
  $("#task-status").textContent = `Статус: ${labels[task.state]}`;
  $("#complete-task").hidden = task.state !== "running";
  $("#task-dialog").showModal();
}

for (const button of all("[data-view]")) {
  button.addEventListener("click", () => { location.hash = button.dataset.view; });
}
$("#open-tasks").addEventListener("click", () => { location.hash = "tasks"; });
$("#open-events").addEventListener("click", () => { location.hash = "events"; });
for (const button of all("[data-filter]")) {
  button.addEventListener("click", () => {
    filter = button.dataset.filter;
    for (const item of all("[data-filter]")) item.setAttribute("aria-pressed", String(item === button));
    render();
  });
}
for (const button of all(".appearance-trigger")) {
  button.addEventListener("click", () => $("#appearance-dialog").showModal());
}
for (const button of all("[data-close]")) {
  button.addEventListener("click", () => button.closest("dialog").close());
}
for (const [attribute, dataset] of [["theme", "themeChoice"], ["material", "materialChoice"]]) {
  const buttons = all(`[data-${attribute}-choice]`);
  for (const button of buttons) {
    button.addEventListener("click", () => {
      document.documentElement.dataset[attribute] = button.dataset[dataset];
      for (const item of buttons) item.setAttribute("aria-pressed", String(item === button));
    });
  }
}
$("#complete-task").addEventListener("click", () => {
  if (!selectedTask || selectedTask.state !== "running") return;
  selectedTask.state = "done";
  events.unshift({ title: `Завершено: ${selectedTask.name}`, time: "Сейчас" });
  const next = tasks.find((task) => task.state === "pending");
  if (next) {
    next.state = "running";
    events.unshift({ title: `Начато: ${next.name}`, time: "Сейчас" });
  }
  $("#task-dialog").close();
  $("#announcement").textContent = `Задача «${selectedTask.name}» завершена.`;
  selectedTask = null;
  render();
});
window.addEventListener("hashchange", showView);
render();
showView();
