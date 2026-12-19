"use strict";
const byId = id => document.getElementById(id);
let candidates = [];
async function request(path, body, type) {
  const response = await fetch(path, {method: "POST", headers: {"Content-Type": type}, body});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Ошибка обработки");
  return result;
}
function status(message) { byId("status").textContent = message; }
function card(item) {
  const box = document.createElement("article");
  const img = document.createElement("img");
  img.src = "/crop/" + item.id;
  img.alt = "Фрагмент " + item.id;
  const label = document.createElement("input");
  label.placeholder = "Текст фрагмента";
  label.value = item.flags.includes("unlabeled") ? "" : item.text;
  const select = document.createElement("select");
  for (const [value, text] of [["", "Пропустить"], ["accept", "Принять"], ["reject", "Отклонить"]]) {
    const option = document.createElement("option");
    option.value = value; option.textContent = text; select.append(option);
  }
  box.append(img, label, select);
  byId("cards").append(box);
  return {id: item.id, label, select};
}
byId("upload").onclick = async () => {
  const file = byId("file").files[0];
  if (!file) return status("Сначала выбери фото.");
  if (file.size > 25 * 1024 * 1024) return status("Максимальный размер 25 МиБ.");
  byId("upload").disabled = true;
  status("Обработка фото…");
  try {
    const data = await request("/api/upload", file, "application/octet-stream");
    byId("cards").replaceChildren();
    candidates = data.candidates.map(card);
    byId("review").hidden = false;
    byId("downloads").hidden = true;
    byId("confirm").checked = false;
    status("Предложено фрагментов: " + candidates.length);
  } catch (error) { status(error.message); }
  finally { byId("upload").disabled = false; }
};
byId("export").onclick = async () => {
  if (!byId("confirm").checked) return status("Подтверди проверку образцов.");
  const decisions = {};
  for (const item of candidates) {
    if (item.select.value === "accept") {
      if (!item.label.value.trim()) return status("У принятого фрагмента должна быть подпись.");
      decisions[item.id] = {action: "accept", text: item.label.value.trim()};
    } else if (item.select.value === "reject") decisions[item.id] = {action: "reject"};
  }
  byId("export").disabled = true;
  try {
    const data = await request("/api/export", JSON.stringify({
      confirmed: true, decisions, text: byId("preview").value.trim()
    }), "application/json");
    byId("links").replaceChildren();
    for (const name of data.downloads) {
      const link = document.createElement("a");
      link.href = "/download/" + name; link.textContent = name; link.download = name;
      byId("links").append(link);
    }
    byId("downloads").hidden = false;
    const missing = data.summary.missing_preview_text;
    status(missing.length ? "Банк готов. Для PDF не хватает знаков: " + missing.join(", ")
                          : "Готово. Скачай результаты до закрытия сервера.");
  } catch (error) { status(error.message); }
  finally { byId("export").disabled = false; }
};