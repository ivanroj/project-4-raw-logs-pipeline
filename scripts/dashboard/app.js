"use strict";
(function () {
const DATA = JSON.parse(document.getElementById("data").textContent);
const S = DATA.summary, V = DATA.verification, ABI = DATA.abi;
const DECIMALS = S.parameters.token_decimals;
const MAX_UINT256 = (1n << 256n) - 1n;
const number = new Intl.NumberFormat("ru-RU");
const $ = (id) => document.getElementById(id);
// How verify.py names the kind of an address -> the CSS class of its shape. The labels come with the data.
const KIND_CLASS = {"contract": "", "EOA": "eoa", "EOA+7702": "delegated"};

const ROWS = DATA.rows.map((r, index) => ({
  index, block: r[0], time: r[1], tx: DATA.transactions[r[2]], logIndex: r[3], event: r[4],
  from: r[5] < 0 ? "" : DATA.addresses[r[5]], to: r[6] < 0 ? "" : DATA.addresses[r[6]], amount: BigInt(r[7]),
}));
const kindOf = {};
if (V) for (const item of V.token_balances) kindOf[item.address] = item.kind;

// Creates an element; strings among children become text nodes, so data never goes through innerHTML.
function el(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child !== null && child !== undefined && child !== false) node.append(child);
  }
  return node;
}

const short = (address) => address.slice(0, 6) + "…" + address.slice(-4);
const eventIndex = (name) => ABI.findIndex((item) => item.name === name);
const dot = (index) => el("span", {class: "dot ev" + (index % 6), "aria-hidden": "true"});

const percentFormat = new Intl.NumberFormat("ru-RU", {minimumFractionDigits: 1, maximumFractionDigits: 1});
const percent = (value) => percentFormat.format(value) + "\u00a0%";

const dateTime = new Intl.DateTimeFormat("ru-RU", {timeZone: "UTC", dateStyle: "short", timeStyle: "medium"});
const isoToText = (iso) => iso ? dateTime.format(new Date(iso)) : "";

const timeText = (seconds) => seconds === null ? "" : dateTime.format(new Date(seconds * 1000));

function plural(count, forms) {
  const tens = count % 100, ones = count % 10;
  if (tens >= 11 && tens <= 14) return forms[2];
  return ones === 1 ? forms[0] : ones >= 2 && ones <= 4 ? forms[1] : forms[2];
}

// A decimal string cut for display: at most six digits after the point, huge values in powers of ten.
function shorten(full) {
  const [whole, fraction = ""] = full.split(".");
  if (whole.replace("-", "").length > 15) return "≈ " + whole[0] + "," + whole.slice(1, 4) + " × 10^" + (whole.length - 1);
  if (fraction.length > 6) return whole + "." + fraction.slice(0, 6) + "…";
  return full;
}

function amountCell(raw) {
  const full = formatAmount(raw, DECIMALS);
  const label = raw === MAX_UINT256 ? "2^256 − 1" : shorten(full);
  return el("td", {class: "num", title: raw.toString() + " wei = " + full}, label);
}

function kindTag(kind) {
  if (!kind) return "";
  const [label, hint] = DATA.kinds[kind];
  return el("span", {class: "kind " + KIND_CLASS[kind], title: hint}, label);
}

function addressLink(address) {
  if (!address) return el("span", {class: "dim"}, "—");
  return el("a", {class: "addr mono", href: "#logs", title: address + ": показать логи этого адреса",
    onclick: () => setQuery(address)}, short(address));
}

function header(...titles) {
  return el("thead", null, el("tr", null, titles.map((title) => {
    const numeric = title.startsWith("#");
    return el("th", numeric ? {class: "num", scope: "col"} : {scope: "col"}, numeric ? title.slice(1) : title);
  })));
}

// A 32-byte word as a hex dump: eight groups of four bytes. The first `padding` digits only fill the word,
// the rest carry the value. Only the first word of `data` has "0x" in front.
function hexWord(text, padding, first = true) {
  const groups = [];
  for (let at = 0; at < 64; at += 8) {
    const cut = Math.min(Math.max(padding - at, 0), 8);
    groups.push(el("span", {class: "grp"},
      cut > 0 && el("span", {class: "pad"}, text.slice(at, at + cut)),
      cut < 8 && el("span", {class: "val"}, text.slice(at + cut, at + 8))));
  }
  return el("span", {class: first ? "hex" : "hex next"}, first && el("span", {class: "x"}, "0x"), groups);
}

// How many leading hex digits of a word only fill it: 24 for an address, the leading zeros for a number.
function paddingOf(parameter, text) {
  return parameter.column === "amount_raw" ? Math.min(text.match(/^0*/)[0].length, 63) : 24;
}

function renderOverview() {
  const p = S.parameters, t = S.totals;
  const figures = [
    [number.format(t.logs), plural(t.logs, ["сырой лог", "сырых лога", "сырых логов"])],
    [number.format(t.transactions), plural(t.transactions, ["транзакция", "транзакции", "транзакций"])],
    [number.format(t.unique_addresses), plural(t.unique_addresses, ["адрес", "адреса", "адресов"])],
    [number.format(S.events.length), plural(S.events.length, ["тип событий", "типа событий", "типов событий"])],
    [number.format(t.blocks_with_logs), "блоков с логами из " + number.format(t.blocks_in_range)],
  ];
  $("figures").append(...figures.map(([value, label]) => el("div", null, el("dt", null, value), el("dd", null, label))));
  const period = S.first_log.timestamp_utc
    ? " Первый лог записан " + isoToText(S.first_log.timestamp_utc) + ", последний " + isoToText(S.last_log.timestamp_utc) + " по UTC."
    : "";
  $("facts").append("Контракт ", el("code", {translate: "no"}, p.contract), ", сеть с chain id " + p.chain_id
    + ", блоки с " + number.format(p.from_block) + " по " + number.format(p.to_block) + "." + period);
  $("strip-prev").addEventListener("click", () => select(Math.max(state.selected - 1, 0)));
  $("strip-next").addEventListener("click", () => select(Math.min(state.selected + 1, ROWS.length - 1)));
  $("strip-open").addEventListener("click", () => $("logs").scrollIntoView());
}

// The first screen: the words of the selected log and what each of them became.
function renderStrip() {
  const row = ROWS[state.selected], event = ABI[row.event];
  const raw = rawLogOf(row, ABI, S.parameters.contract);
  $("strip-title").textContent = "Лог " + number.format(row.index + 1) + " из " + number.format(ROWS.length)
    + ": блок " + number.format(row.block) + ", событие " + event.name;
  const entries = [];
  const entry = (slot, word, field, value, hint) => entries.push(el("div", {class: "entry"},
    el("dt", null, slot),
    el("dd", null, word, el("div", {class: "leader"},
      el("b", null, field), el("span", {class: "value"}, value), el("span", {class: "hint"}, hint)))));
  entry("topics[0]", hexWord(raw.topics[0].slice(2), 0), "event", event.name, "keccak256 от " + event.signature);
  const body = raw.data.slice(2);
  const plainCount = event.inputs.filter((parameter) => !parameter.indexed).length;
  let topic = 1, dataWord = 0;
  for (const parameter of event.inputs) {
    const isAmount = parameter.column === "amount_raw";
    let slot, text, first = true;
    if (parameter.indexed) {
      slot = "topics[" + topic + "]";
      text = raw.topics[topic].slice(2);
      topic += 1;
    } else {
      slot = plainCount > 1 ? "data, слово " + (dataWord + 1) : "data";
      text = body.slice(64 * dataWord, 64 * dataWord + 64);
      first = dataWord === 0;
      dataWord += 1;
    }
    entry(slot, hexWord(text, paddingOf(parameter, text), first), isAmount ? "amount" : parameter.column,
      isAmount ? formatAmount(row.amount, DECIMALS) : row[parameter.column],
      isAmount ? row.amount.toString() + " wei, параметр " + parameter.name
        : "параметр " + parameter.name + ": адрес в последних 20 байтах слова");
  }
  $("strip").replaceChildren(...entries);
  $("strip-prev").disabled = state.selected === 0;
  $("strip-next").disabled = state.selected === ROWS.length - 1;
}

function renderSteps() {
  const logs = number.format(S.totals.logs);
  const checks = !V ? "не запускалась" : V.ok ? "все проверки пройдены" : "есть расхождения";
  const steps = [
    ["Sepolia", "публичный RPC настоящей сети", "chain id " + S.parameters.chain_id],
    ["Anvil", "локальный форк сети на этой машине", "anvil --fork-url"],
    ["cast logs", "сырые логи контракта за диапазон блоков", "raw_logs.json: " + logs],
    ["decode.py", "topics и data превращаются в колонки таблицы по ABI", "decoded.csv: " + logs],
    ["verify.py", "балансы из сети против сумм из таблицы", checks],
    ["report.py", "графики и эта страница", "index.html"],
  ];
  $("steps").append(...steps.map(([name, what, result]) => el("li", null,
    el("div", {class: "name", translate: "no"}, name), el("div", {class: "what"}, what),
    el("div", {class: "out", translate: "no"}, result))));
}

function renderEvents() {
  const body = el("tbody");
  const notes = [];
  for (const item of S.events) {
    const unlimited = item.max_uint256_amounts > 0;
    const why = "сумма не имеет смысла: часть значений равна 2^256 − 1";
    const cell = (value) => unlimited
      ? el("td", {class: "num dim", title: why}, "—")
      : el("td", {class: "num", title: value}, shorten(value));
    body.append(el("tr", null,
      el("td", {class: "name"}, dot(eventIndex(item.event)), item.event),
      el("td", {class: "num"}, number.format(item.logs)),
      el("td", {class: "num"}, percent(item.share_percent)),
      cell(item.amount_sum),
      el("td", {class: "num", title: item.amount_median}, shorten(item.amount_median)),
      cell(item.amount_max)));
    if (unlimited || item.zero_amounts > 0) {
      notes.push(item.event + ": " + number.format(item.max_uint256_amounts) + " с суммой 2^256 − 1 (без ограничения), "
        + number.format(item.zero_amounts) + " с нулевой суммой.");
    }
  }
  $("events-table").append(header("Событие", "#Логов", "#Доля", "#Сумма", "#Медиана", "#Максимум"), body);
  const perTx = S.transactions_by_log_count;
  $("events-note").textContent = "Суммы указаны в токенах, точное значение видно при наведении. Логов с неизвестным topics[0]: "
    + S.totals.unknown_topic0 + ". В одной транзакции от " + perTx[0].logs + " до " + perTx[perTx.length - 1].logs
    + " логов этого контракта. " + notes.join(" ");
}

function renderHoursNote() {
  const full = S.logs_by_hour_utc.slice(1, -1);
  if (full.length < 2) return;
  const least = full.reduce((a, b) => b.logs < a.logs ? b : a), most = full.reduce((a, b) => b.logs > a.logs ? b : a);
  $("hours-note").textContent = "За " + full.length + " " + plural(full.length, ["полный час", "полных часа", "полных часов"])
    + ": от " + number.format(least.logs) + " логов (час с " + least.hour.slice(-2) + ":00) до " + number.format(most.logs)
    + " (час с " + most.hour.slice(-2) + ":00).";
}

function renderAddresses() {
  const body = el("tbody");
  S.top_addresses.forEach((item, rank) => {
    const roles = Object.entries(item.roles).map(([event, sides]) => event + ": "
      + Object.entries(sides).map(([side, count]) => side + " × " + number.format(count)).join(", ")).join("; ");
    body.append(el("tr", null,
      el("td", {class: "num"}, String(rank + 1)),
      el("td", {class: "mono"}, el("a", {class: "addr", href: "#logs", title: "показать логи этого адреса",
        onclick: () => setQuery(item.address)},
        el("span", {class: "wide"}, item.address), el("span", {class: "narrow"}, short(item.address)))),
      el("td", null, kindTag(kindOf[item.address])),
      el("td", {class: "num"}, number.format(item.logs)),
      el("td", {class: "num"}, percent(item.share_percent)),
      el("td", null, roles)));
  });
  $("top-table").append(header("#№", "Адрес", "Тип", "#Логов", "#Доля", "В каких событиях и на каком месте"), body);
  if (V) {
    $("kinds-legend").append(el("span", null, "Тип адреса определён командой cast code:"),
      ...Object.entries(DATA.kinds).map(([kind, [label, hint]]) =>
        el("span", null, el("span", {class: "kind " + KIND_CLASS[kind]}, label), ": " + hint)));
  }
  const t = S.totals;
  $("kinds-legend").append(el("span", null, "Пять первых адресов участвуют в " + number.format(t.logs_with_top5_addresses)
    + " логах из " + number.format(t.logs) + " (" + percent(t.logs_with_top5_addresses_percent) + "); "
    + number.format(t.addresses_with_one_log) + " из " + number.format(t.unique_addresses) + " адресов встречаются один раз."));
}

function renderFlows() {
  const twoSided = S.events.find((item) => {
    const columns = ABI[eventIndex(item.event)].inputs.map((parameter) => parameter.column);
    return columns.includes("from") && columns.includes("to");
  });
  const shapes = V ? " Форма — тип адреса: квадрат — " + DATA.kinds["contract"][0] + ", круг — " + DATA.kinds["EOA"][0]
    + ", ромб — " + DATA.kinds["EOA+7702"][0] + "." : "";
  $("flows-sub").textContent = twoSided
    ? "Логи " + twoSided.event + " между самыми активными адресами. Номер — место адреса в рейтинге выше." + shapes
    : "В ABI нет события с отправителем и получателем.";
  const body = el("tbody");
  for (const pair of S.top_pairs) {
    body.append(el("tr", null,
      el("td", {class: "mono"}, addressLink(pair.from)), el("td", {class: "mono"}, addressLink(pair.to)),
      el("td", {class: "name"}, dot(eventIndex(pair.event)), pair.event),
      el("td", {class: "num"}, number.format(pair.logs))));
  }
  $("pairs-table").append(header("Откуда", "Куда", "Событие", "#Логов"), body);
}

function verdict(ok) {
  return el("span", {class: ok ? "ok" : "bad"}, ok ? "✓ совпало" : "✗ расхождение");
}

function renderChecks() {
  const box = $("checks-body");
  if (!V) {
    box.append(el("div", {class: "card"}, el("h3", null, "Проверки для этой таблицы не запускались"),
      "Файла verify.json нет или он относится к другой версии decoded.csv. Запустите bash scripts/run_pipeline.sh."));
    return;
  }
  const token = (text) => formatAmount(BigInt(text), DECIMALS);
  const eth = V.eth_balance;
  const line = (sign, label, value, css) => [
    el("span", {class: "op"}, sign), el("span", {class: "num" + (css ? " " + css : "")}, token(value)),
    el("span", {class: "unit"}, "ETH"), el("span", {class: "what"}, label)];
  box.append(el("div", {class: "card"},
    el("h3", null, "1. ETH на контракте: изменение баланса равно Deposit минус Withdrawal ", verdict(eth.ok)),
    el("div", {class: "equation"},
      line(" ", "баланс контракта на блоке " + number.format(V.block_after), eth.balance_after),
      line("−", "баланс контракта на блоке " + number.format(V.block_before), eth.balance_before),
      line("=", "изменение за диапазон по данным сети", eth.change, "res"),
      line("=", "сумма Deposit минус сумма Withdrawal по таблице", eth.deposit_minus_withdrawal, "res")),
    el("p", {class: "note"}, "Контракт выпускает токены только в обмен на ETH. Потеряй декодер хотя бы один лог Deposit "
      + "или Withdrawal или ошибись в сумме на 1 wei, два последних числа разошлись бы.")));

  const balances = el("tbody");
  V.token_balances.forEach((item, rank) => {
    balances.append(el("tr", null,
      el("td", {class: "num"}, String(rank + 1)), el("td", {class: "mono"}, addressLink(item.address)),
      el("td", null, kindTag(item.kind)),
      el("td", {class: "num", title: item.balance_before + " wei"}, shorten(token(item.balance_before))),
      el("td", {class: "num", title: item.balance_after + " wei"}, shorten(token(item.balance_after))),
      el("td", {class: "num", title: item.change + " wei"}, shorten(token(item.change))),
      el("td", {class: "num", title: item.change_from_logs + " wei"}, shorten(token(item.change_from_logs))),
      el("td", null, verdict(item.ok))));
  });
  box.append(el("div", {class: "card"},
    el("h3", null, "2. balanceOf самых активных адресов: изменение баланса равно сумме по логам"),
    el("div", {class: "scroll"}, el("table", null,
      header("#№", "Адрес", "Тип", "#Было", "#Стало", "#Изменение", "#По логам", ""), balances)),
    el("p", {class: "note"}, "Изменение по логам: входящие Transfer минус исходящие, плюс Deposit, минус Withdrawal. "
      + "Балансы прочитаны вызовом balanceOf на блоках " + number.format(V.block_before) + " и "
      + number.format(V.block_after) + ".")));

  const cast = V.cast_check, sample = el("tbody");
  for (const item of cast.events) {
    sample.append(el("tr", null,
      el("td", {class: "name"}, dot(eventIndex(item.event)), item.event),
      el("td", null, verdict(item.topic0_ok)),
      el("td", {class: "num"}, item.matched + " из " + item.sampled), el("td", null, verdict(item.ok))));
  }
  box.append(el("div", {class: "card"},
    el("h3", null, "3. Независимое декодирование той же выборки логов командой cast"),
    el("div", {class: "scroll"}, el("table", null,
      header("Событие", "topics[0] от cast sig-event", "#Логов совпало", ""), sample)),
    el("p", {class: "note"}, "В raw_logs.json " + number.format(cast.raw_logs) + " логов, в decoded.csv "
      + number.format(cast.rows) + " строк, набор логов один и тот же: ", verdict(cast.same_keys),
      ". Для выборки cast abi-decode заново разобрал слова из topics и data.")));
}

// ---- log explorer -----------------------------------------------------------
const PAGE = 25;
const state = {events: new Set(ABI.map((_, index) => index)), query: "", sort: "block", ascending: true, page: 0, selected: 0};

function filteredRows() {
  const query = state.query.trim().toLowerCase();
  const rows = ROWS.filter((row) => state.events.has(row.event) && (!query
    || row.from.toLowerCase().includes(query) || row.to.toLowerCase().includes(query)
    || row.tx.includes(query) || String(row.block).startsWith(query)));
  if (state.sort === "amount") {
    rows.sort((a, b) => a.amount < b.amount ? -1 : a.amount > b.amount ? 1 : a.index - b.index);
  }
  return state.ascending ? rows : rows.reverse();
}

function renderRows() {
  const rows = filteredRows();
  const pages = Math.max(1, Math.ceil(rows.length / PAGE));
  state.page = Math.min(Math.max(state.page, 0), pages - 1);
  const first = state.page * PAGE;
  const address = (value) => value ? el("td", {class: "mono", title: value}, short(value)) : el("td", {class: "dim"}, "—");
  $("rows").replaceChildren(...rows.slice(first, first + PAGE).map((row) => el("tr", {
    tabindex: "0", "aria-current": String(row.index === state.selected), onclick: () => select(row.index),
    onkeydown: (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      select(row.index);
      $("rows").querySelector('[aria-current="true"]').focus();
    },
  },
    el("td", {class: "mono"}, String(row.block)),
    el("td", {class: "mono"}, timeText(row.time)),
    el("td", {class: "name"}, dot(row.event), ABI[row.event].name),
    address(row.from), address(row.to), amountCell(row.amount),
    el("td", {class: "mono", title: row.tx}, row.tx.slice(0, 10) + "…" + row.tx.slice(-4)))));
  $("count").textContent = rows.length
    ? "Строки " + number.format(first + 1) + "–" + number.format(Math.min(first + PAGE, rows.length)) + " из " + number.format(rows.length)
    : "Ничего не найдено. Измените запрос или сбросьте фильтры.";
  $("page").textContent = (state.page + 1) + " / " + pages;
  $("prev").disabled = state.page === 0;
  $("next").disabled = state.page >= pages - 1;
  for (const chip of $("chips").children) chip.setAttribute("aria-pressed", String(state.events.has(Number(chip.dataset.event))));
  for (const cell of document.querySelectorAll("th[data-sort]")) {
    cell.setAttribute("aria-sort", state.sort !== cell.dataset.sort ? "none" : state.ascending ? "ascending" : "descending");
  }
  syncUrl();
}

// Selects a log everywhere at once: in the table, in the byte-by-byte view and on the first screen.
function select(index) {
  state.selected = index;
  const position = filteredRows().findIndex((row) => row.index === index);
  if (position >= 0) state.page = Math.floor(position / PAGE);
  renderRows();
  renderInspect();
  renderStrip();
}

// The address of the page keeps the filter and the selected log, so a link can point at one log.
function readUrl() {
  const params = new URLSearchParams(location.search);
  const whole = (name) => /^[0-9]+$/.test(params.get(name) || "") ? Number(params.get(name)) : null;
  state.query = params.get("q") || "";
  if (params.has("events")) {
    const chosen = params.get("events").split(".").filter((part) => /^[0-9]+$/.test(part)).map(Number);
    state.events = new Set(chosen.filter((index) => index < ABI.length));
  }
  if (params.get("sort") === "amount") state.sort = "amount";
  state.ascending = !params.has("desc");
  if (whole("log") !== null && whole("log") >= 1 && whole("log") <= ROWS.length) state.selected = whole("log") - 1;
  if (whole("page") !== null) state.page = whole("page") - 1;
  else if (state.selected) state.page = Math.floor(Math.max(filteredRows().findIndex((row) => row.index === state.selected), 0) / PAGE);
}

function syncUrl() {
  const params = new URLSearchParams();
  if (state.query) params.set("q", state.query);
  if (state.events.size !== ABI.length) params.set("events", [...state.events].sort().join("."));
  if (state.sort !== "block") params.set("sort", state.sort);
  if (!state.ascending) params.set("desc", "1");
  if (state.page) params.set("page", state.page + 1);
  if (state.selected) params.set("log", state.selected + 1);
  const theme = new URLSearchParams(location.search).get("theme");
  if (theme) params.set("theme", theme);
  const query = params.toString();
  try {
    history.replaceState(null, "", location.pathname + (query ? "?" + query : "") + location.hash);
  } catch (error) { /* some browsers do not allow it for pages opened from disk */ }
}

function setQuery(text) {
  $("query").value = text;
  state.query = text;
  state.page = 0;
  renderRows();
}

function setupExplorer() {
  ABI.forEach((event, index) => {
    const count = ROWS.filter((row) => row.event === index).length;
    $("chips").append(el("button", {class: "chip", type: "button", "data-event": index, "aria-pressed": "true", onclick: () => {
      if (state.events.has(index)) state.events.delete(index); else state.events.add(index);
      state.page = 0;
      renderRows();
    }}, dot(index), event.name + " " + number.format(count)));
  });
  $("query").value = state.query;
  $("query").addEventListener("input", (event) => setQuery(event.target.value));
  $("reset").addEventListener("click", () => {
    state.events = new Set(ABI.map((_, index) => index));
    state.sort = "block";
    state.ascending = true;
    setQuery("");
  });
  $("prev").addEventListener("click", () => { state.page -= 1; renderRows(); });
  $("next").addEventListener("click", () => { state.page += 1; renderRows(); });
  for (const button of document.querySelectorAll("th[data-sort] button")) {
    button.addEventListener("click", () => {
      const key = button.parentElement.dataset.sort;
      if (state.sort === key) state.ascending = !state.ascending;
      else { state.sort = key; state.ascending = key === "block"; }
      state.page = 0;
      renderRows();
    });
  }
}

function copyButton(text) {
  const button = el("button", {type: "button"}, "Копировать команду");
  const done = () => {
    button.textContent = "Скопировано";
    setTimeout(() => { button.textContent = "Копировать команду"; }, 1200);
  };
  button.addEventListener("click", () => {
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done, () => {});
      return;
    }
    const area = el("textarea");
    area.value = text;
    document.body.append(area);
    area.select();
    try { if (document.execCommand("copy")) done(); } finally { area.remove(); }
  });
  return button;
}

function addPair(box, key, value, hint) {
  box.append(el("dt", null, key), el("dd", null, value, hint ? el("span", {class: "hint"}, hint) : null));
}

function renderInspect() {
  const row = ROWS[state.selected], event = ABI[row.event];
  const raw = rawLogOf(row, ABI, S.parameters.contract);
  const indexed = event.inputs.filter((parameter) => parameter.indexed);
  const plain = event.inputs.filter((parameter) => !parameter.indexed);
  const body = raw.data.slice(2);
  const left = el("dl", {class: "kv"});
  addPair(left, "address", raw.address, "контракт, который записал лог");
  addPair(left, "topics[0]", hexWord(raw.topics[0].slice(2), 0), "keccak256 от строки " + event.signature);
  indexed.forEach((parameter, i) => {
    const text = raw.topics[i + 1].slice(2);
    addPair(left, "topics[" + (i + 1) + "]", hexWord(text, paddingOf(parameter, text)),
      "indexed-параметр " + parameter.name + ": " + parameter.type + ", значение в конце 32-байтного слова");
  });
  const dataWords = plain.map((parameter, i) => {
    const text = body.slice(64 * i, 64 * i + 64);
    return hexWord(text, paddingOf(parameter, text), i === 0);
  });
  addPair(left, "data", dataWords.length ? dataWords : "0x", dataWords.length
    ? "остальные параметры по порядку: " + plain.map((parameter) => parameter.name + " " + parameter.type).join(", ")
    : "пусто: все параметры этого события indexed");
  addPair(left, "blockNumber", raw.blockNumber);
  if (raw.blockTimestamp) addPair(left, "blockTimestamp", raw.blockTimestamp);
  addPair(left, "logIndex", raw.logIndex);
  addPair(left, "transactionHash", raw.transactionHash);

  const side = (value) => value || el("span", {class: "dim"}, "пусто");
  const right = el("dl", {class: "kv"});
  addPair(right, "event", event.name, "событие, у которого такой topics[0]");
  addPair(right, "from", side(row.from), row.from ? "адрес в виде EIP-55" : "в этом событии нет отправителя");
  addPair(right, "to", side(row.to), row.to ? "адрес в виде EIP-55" : "в этом событии нет получателя");
  addPair(right, "amount_raw", row.amount.toString(), "число uint256 из data, в wei");
  addPair(right, "amount", formatAmount(row.amount, DECIMALS), "amount_raw, делённое на 10^" + DECIMALS);
  addPair(right, "block", String(row.block), "blockNumber в десятичном виде");
  if (row.time !== null) addPair(right, "timestamp_utc", new Date(row.time * 1000).toISOString().slice(0, 19) + "Z");
  addPair(right, "log_index", String(row.logIndex));
  addPair(right, "tx_hash", row.tx);

  const ordered = indexed.concat(plain);
  const command = 'cast abi-decode "f()(' + ordered.map((parameter) => parameter.type).join(",") + ')" 0x'
    + raw.topics.slice(1).map((topic) => topic.slice(2)).join("") + body;
  $("inspect").replaceChildren(
    el("div", {class: "card"}, el("h3", null, "Было: сырой лог"), left,
      el("p", {class: "note"}, "Поля blockHash, transactionIndex и removed декодеру не нужны и здесь не показаны.")),
    el("div", {class: "card"}, el("h3", null, "Стало: строка таблицы"), right,
      el("div", {class: "cmd"}, el("code", null, command), copyButton(command)),
      el("p", {class: "note"}, "Проверка вручную: эта команда Foundry разбирает те же слова и печатает значения "
        + ordered.map((parameter) => parameter.name).join(", ") + ".")));
}

// ---- decoder playground -------------------------------------------------------
function selectedLogText() {
  return JSON.stringify(rawLogOf(ROWS[state.selected], ABI, S.parameters.contract), null, 2);
}

function showDecoded() {
  const box = $("decoded");
  let log;
  try {
    log = JSON.parse($("raw").value);
  } catch (error) {
    box.replaceChildren(el("div", {class: "result fail"}, el("b", {class: "bad"}, "✗ Это не JSON: "), error.message,
      el("p", {class: "note"}, "Исправьте текст или нажмите «Взять выбранный лог».")));
    return;
  }
  try {
    const {event, values} = decodeLog(log, ABI);
    const pairs = el("dl", {class: "kv"});
    addPair(pairs, "event", event.name, event.signature);
    for (const parameter of event.inputs) {
      const column = parameter.column === "amount_raw" ? "amount_raw" : parameter.column;
      addPair(pairs, parameter.name, String(values[parameter.name]), parameter.type
        + (parameter.indexed ? ", indexed, взят из topics" : ", взят из data") + ", колонка " + column);
      if (parameter.column === "amount_raw") {
        addPair(pairs, "amount", formatAmount(values[parameter.name], DECIMALS), "то же в токенах");
      }
    }
    box.replaceChildren(el("div", {class: "result pass"},
      el("p", {class: "result-title"}, el("b", {class: "ok"}, "✓ Лог декодирован")), pairs));
  } catch (error) {
    if (!(error instanceof DecodeError)) throw error;
    box.replaceChildren(el("div", {class: "result fail"},
      el("b", {class: "bad"}, "✗ Декодер отказался: "), error.message,
      el("p", {class: "note"}, "Так же поступает scripts/decode.py: лог, который не соответствует ABI, "
        + "останавливает работу с ошибкой, а не пропускается молча.")));
  }
}

function setupDecoder() {
  const load = (change) => {
    const log = rawLogOf(ROWS[state.selected], ABI, S.parameters.contract);
    if (change) change(log);
    $("raw").value = JSON.stringify(log, null, 2);
    showDecoded();
  };
  const breakers = [
    ["Убрать одну тему", (log) => { log.topics.pop(); }],
    ["Испортить адрес", (log) => { log.topics[1] = "0x01" + log.topics[1].slice(4); }],
    ["Неизвестное событие", (log) => { log.topics[0] = "0x" + "ab".repeat(32); }],
    ["Обрезать data", (log) => { log.data = log.data.slice(0, -2); }],
  ];
  $("breakers").append(el("span", {class: "dim"}, "Сломать пример:"),
    ...breakers.map(([label, change]) => el("button", {class: "chip", type: "button", onclick: () => load(change)}, label)));
  $("decode").addEventListener("click", showDecoded);
  $("take").addEventListener("click", () => load(null));
  load(null);

  const matched = ABI.filter((event) => "0x" + keccak256(asciiBytes(event.signature)) === event.topic0).length;
  const sample = DATA.addresses[0];
  const checksum = !sample || toChecksum(sample.slice(2)) === sample;
  const passed = matched === ABI.length && checksum;
  $("selftest").append(el("span", {class: passed ? "ok" : "bad"}, passed ? "✓ " : "✗ "),
    "Самопроверка страницы: keccak256 на JavaScript дал для " + matched + " из " + ABI.length
    + " сигнатур те же topics[0], что и Python; контрольная сумма EIP-55 " + (checksum ? "совпала." : "не совпала."));

  const body = el("tbody");
  ABI.forEach((event, index) => {
    body.append(el("tr", null,
      el("td", {class: "name"}, dot(index), event.name, el("div", {class: "mono sig"}, event.signature)),
      el("td", {class: "mono"}, event.topic0),
      el("td", {class: "name"}, event.inputs.map((parameter) => el("div", null, parameter.name + ": " + parameter.type
        + (parameter.indexed ? ", indexed" : "") + " → " + parameter.column)))));
  });
  $("abi-table").append(header("Событие и его сигнатура", "topics[0] = keccak256(сигнатура)", "Параметры → колонки таблицы"), body);
}

function setupChrome() {
  const root = document.documentElement, meta = document.querySelector('meta[name="theme-color"]');
  const paint = () => {
    $("theme").textContent = root.dataset.theme === "dark" ? "Светлая тема" : "Тёмная тема";
    meta.content = getComputedStyle(root).getPropertyValue("--bg").trim();
  };
  $("theme").addEventListener("click", () => {
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
    try { localStorage.setItem("theme", root.dataset.theme); } catch (error) { /* no storage for pages opened from disk */ }
    paint();
  });
  paint();
  // The link of the section on the screen is marked and, when the list of sections does not fit, moved into view.
  const nav = $("nav"), links = [...nav.querySelectorAll("a")];
  const observer = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      for (const link of links) {
        if (link.getAttribute("href") !== "#" + entry.target.id) {
          link.removeAttribute("aria-current");
          continue;
        }
        link.setAttribute("aria-current", "location");
        nav.scrollLeft = link.offsetLeft - nav.offsetLeft - (nav.clientWidth - link.offsetWidth) / 2;
      }
    }
  }, {rootMargin: "-40% 0px -55% 0px"});
  for (const section of document.querySelectorAll("main section")) observer.observe(section);
  $("footer").append("Страница собрана скриптом scripts/report.py из файлов summary.json, decoded.csv и verify.json: "
    + "все числа здесь взяты из них. Sepolia — тестовая сеть: активность в ней создают разработчики, краны и боты, "
    + "поэтому цифры описывают работу контракта и автоматики вокруг него, а не поведение реальных пользователей.");
}

readUrl();
renderOverview();
renderSteps();
renderEvents();
renderHoursNote();
renderAddresses();
renderFlows();
renderChecks();
setupExplorer();
renderRows();
renderInspect();
renderStrip();
setupDecoder();
setupChrome();
})();
