import * as config from "./config.js";
import { checkParam, describeRule, lostBetween, numericFields, parseMeta, Series, WINDOW_S } from "./logic.js";

const { mqtt, uPlot } = window;
const DEMO = new URLSearchParams(location.search).get("demo") === "1";
const TOPICS = ["sensor/#", "status/#", "ack/#", "meta/commands"];
const STORAGE_KEY = "ngoai-vi-dashboard";
const ACK_TIMEOUT_MS = 5000;
const RETRY_MS = 5000;
const LOG_SIZE = 50;
const REASONS = {   // mã lý do MQTT 5
  133: "Client ID không hợp lệ",
  134: "sai tên đăng nhập hoặc mật khẩu",
  135: "tài khoản không được phép kết nối",
  137: "broker đang quá tải",
  142: "phiên bị thay thế vì có kết nối khác trùng Client ID (Session taken over, mã 142)",
};

const $ = (id) => document.getElementById(id);

function el(tag, props = {}, ...children) {   // chỉ dùng textContent: dữ liệu từ broker không bao giờ thành HTML
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

/* ---------- nhật ký ---------- */

function log(text, bad = false) {
  const list = $("log");
  list.querySelector(".empty")?.remove();
  list.prepend(el("li", {},
    el("time", { textContent: new Date().toLocaleTimeString("vi-VN", { hour12: false }) }),
    el("span", { textContent: text, className: bad ? "bad" : "" })));
  while (list.children.length > LOG_SIZE) list.lastElementChild.remove();
}

/* ---------- kết nối broker ---------- */

let client = null;
let connected = false;
let publish = null;    // (payload) → gửi vào cloud/cmd

function showConnection(state, text, reason = "") {
  $("conn").dataset.state = state;
  $("conn-state").textContent = text;
  $("conn-reason").textContent = reason;
  connected = state === "ok";
  for (const device of devices.values()) {
    if (connected) device.lastSeq = null;   // tin lỡ trong lúc trang mất kết nối không phải do thiết bị
    renderState(device);
  }
}

function loadSettings() {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(STORAGE_KEY)); } catch { /* bị chặn hoặc hỏng: dùng config.js */ }
  return { url: config.MQTT_URL, username: config.USERNAME, password: config.PASSWORD, ...saved };
}

function saveSettings(settings) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
  } catch {
    log("Trình duyệt không cho lưu cài đặt, lần sau phải nhập lại", true);
  }
}

function urlProblem(url) {
  if (url.includes("DIEN_DIA_CHI_BROKER")) return "chưa điền địa chỉ broker, mở Cài đặt kết nối";
  let protocol;
  try { ({ protocol } = new URL(url)); } catch { return "địa chỉ broker không hợp lệ"; }
  if (protocol !== "wss:" && protocol !== "ws:") return "địa chỉ broker phải bắt đầu bằng wss://";
  if (protocol === "ws:" && location.protocol === "https:") return "trang https chỉ kết nối được tới wss://";
  return null;
}

function connect({ url, username, password }) {
  client?.end(true);
  client = null;
  const problem = urlProblem(url);
  if (problem) {
    showConnection("bad", "Lỗi", problem);
    log(`Lỗi kết nối: ${problem}`, true);
    $("settings").open = true;
    return;
  }

  showConnection("wait", "Đang kết nối");
  const c = client = mqtt.connect(url, {
    protocolVersion: 5,                   // để broker báo được lý do ngắt
    clientId: `dashboard-${crypto.getRandomValues(new Uint32Array(2)).join("-")}`,
    username: username || undefined,
    password: password || undefined,
    connectTimeout: 10000,
    reconnectPeriod: RETRY_MS,
    resubscribe: false,                   // đã subscribe lại trong "connect"
    queueQoSZero: false,                  // không để dành lệnh gửi lúc mất kết nối
  });
  let reason = "";
  let logged = "";
  let refused = false;                    // bị broker từ chối thì mqtt.js không tự thử lại
  const on = (event, handler) => c.on(event, (...args) => { if (c === client) handler(...args); });

  on("connect", () => {
    reason = logged = "";
    showConnection("ok", "Đã kết nối");
    log("Đã kết nối broker");
    for (const topic of TOPICS) {
      c.subscribe(topic, { qos: topic.startsWith("sensor/") ? 0 : 1 }, (error) => {
        if (error && c === client && c.connected) log(`Không subscribe được ${topic}: ${error.message}`, true);
      });
    }
  });
  on("disconnect", (packet) => { reason = REASONS[packet.reasonCode] ?? `broker ngắt, mã ${packet.reasonCode}`; });
  on("error", (error) => {
    refused = error.code >= 128;
    reason = REASONS[error.code] ?? error.message;
  });
  on("close", () => {
    reason ||= connected ? "mất kết nối" : "không mở được WebSocket tới broker (sai địa chỉ, sai cổng hoặc mất mạng)";
    showConnection("bad", "Lỗi", reason + (refused ? "" : `. Tự thử lại sau ${RETRY_MS / 1000} giây`));
    if (reason !== logged) log(`Lỗi kết nối: ${reason}`, true);   // thử lại thất bại y như cũ thì không ghi thêm
    logged = reason;
  });
  on("reconnect", () => {
    showConnection("wait", "Đang kết nối lại", reason && `lần trước: ${reason}`);
    reason = "";
  });
  on("message", (topic, payload) => onMessage(topic, payload.toString()));
  publish = (payload) => c.publish("cloud/cmd", payload, { qos: 0 });   // QoS 0: lệnh không bị gửi lại muộn
}

/* ---------- tin nhắn ---------- */

const devices = new Map();
const system = new Map();     // "gateway" | "edge/<máy>" → payload
let commands = null;
let metaText = null;

function onMessage(topic, text) {
  const slash = topic.indexOf("/");
  const kind = topic.slice(0, slash), name = topic.slice(slash + 1);
  if (topic === "meta/commands") return onMeta(text);
  if (kind === "status") return onStatus(name, text);
  let data;
  try { data = JSON.parse(text); } catch { return; }
  if (typeof data !== "object" || data === null) return;
  const device = getDevice(name);
  device.seen = { ts: data.ts, port: data.port };
  device.dirty = true;
  if (kind === "ack") onAck(device, data);
  else if (kind === "sensor") onSensor(device, data);
}

function onStatus(name, text) {
  if (name === "gateway" || name.startsWith("edge/")) {
    if (system.get(name) === text) return;
    if (text === "") system.delete(name); else system.set(name, text);   // payload rỗng = xóa tin retain
    log(`${systemLabel(name)}: ${systemState(name, text)[1]}`, systemState(name, text)[0] === "bad");
    renderSystem();
    for (const device of devices.values()) renderState(device);
    return;
  }
  const device = getDevice(name);
  if (device.status === text) return;
  device.status = text;
  log(`${name}: ${text || "không còn trạng thái"}`, text === "offline");
  renderState(device);
}

function onSensor(device, data) {
  device.err = data.err;
  if (Number.isInteger(data.seq)) {
    device.lost += lostBetween(device.lastSeq, data.seq);
    device.lastSeq = data.seq;
  }
  const entries = numericFields(data);
  if (!entries.length) return;
  for (const [field, value] of entries) device.latest.set(field, value);
  const t = Date.parse(data.ts) / 1000;
  device.series.add(Number.isNaN(t) ? Date.now() / 1000 : t, entries);
}

function onAck(device, data) {
  const failed = data.err !== undefined;
  log(`${device.name} xác nhận ${data.ack}${failed ? `, lỗi: ${data.err}` : ""}`, failed);
  device.pending.get(data.ack)?.(failed ? "bad" : "ok", failed ? `Thiết bị báo lỗi: ${data.err}` : "Đã thực hiện");
}

function onMeta(text) {
  if (text === metaText) return;    // tin retain gửi lại khi kết nối lại: giữ nguyên chữ đang gõ
  metaText = text;
  const meta = parseMeta(text);
  commands = meta.commands ?? null;
  const notice = $("meta-notice");
  notice.hidden = commands !== null;
  if (!commands) {
    notice.textContent = `Danh sách lệnh trên Edge bị lỗi, chưa điều khiển được thiết bị: ${meta.error}`;
    log(`meta/commands lỗi: ${meta.error}`, true);
  }
  for (const name of Object.keys(commands ?? {})) getDevice(name);
  for (const device of devices.values()) renderControls(device);
}

/* ---------- hệ thống ---------- */

const systemLabel = (name) => (name === "gateway" ? "Gateway (reader)" : `Edge ${name.slice(5)}`);

function systemState(name, text) {
  if (name === "gateway") return [text === "online" ? "ok" : "bad", text || "không rõ"];
  if (text === "1") return ["ok", "đã nối Cloud"];
  if (text === "0") return ["bad", "mất kết nối Cloud"];
  return ["", text || "không rõ"];
}

function renderSystem() {
  const items = [...system].sort(([a], [b]) => a.localeCompare(b)).map(([name, text]) => {
    const [state, label] = systemState(name, text);
    const badge = el("span", { className: "state", textContent: label });
    badge.dataset.state = state;
    return el("li", {}, el("span", { textContent: systemLabel(name) }), badge);
  });
  $("system").replaceChildren(...(items.length ? items : [el("li", { className: "empty", textContent: "Chưa nhận được trạng thái" })]));
}

/* ---------- thẻ thiết bị ---------- */

function getDevice(name) {
  let device = devices.get(name);
  if (device) return device;
  const ui = {
    badge: el("span", { className: "state" }),
    seen: el("p", { className: "meta", textContent: "Chưa có dữ liệu" }),
    err: el("p", { className: "err", hidden: true }),
    lost: el("p", { className: "lost", hidden: true }),
    fields: el("div", { className: "fields" }),
    controls: el("div"),
  };
  ui.card = el("article", { className: "device" },
    el("div", { className: "device-head" }, el("h3", { textContent: name }), ui.badge),
    ui.seen, ui.err, ui.lost, ui.fields, ui.controls);
  device = {
    name, ui, status: undefined, seen: null, err: undefined, dirty: false,
    lastSeq: null, lost: 0, latest: new Map(), series: new Series(), charts: new Map(),
    pending: new Map(),     // tên lệnh → hàm kết thúc chờ
  };
  devices.set(name, device);
  $("devices").querySelector(".empty")?.remove();
  const next = [...devices.keys()].sort()[[...devices.keys()].sort().indexOf(name) + 1];
  $("devices").insertBefore(ui.card, next ? devices.get(next).ui.card : null);
  renderControls(device);
  return device;
}

// giống api: gateway không online thì status của thiết bị có thể đã cũ
const isOnline = (device) => connected && device.status === "online" && system.get("gateway") === "online";

function renderState(device) {
  const online = isOnline(device);
  const unknown = !connected || device.status === undefined;
  device.ui.badge.dataset.state = online ? "ok" : unknown ? "" : "bad";
  device.ui.badge.textContent = online ? "online" : unknown ? "không rõ" : "offline";
  for (const button of device.ui.controls.querySelectorAll("button")) {
    button.disabled = !online || device.pending.has(button.dataset.cmd);
    button.title = online ? "" : "Thiết bị không online";
  }
}

const formatNumber = (v) => String(Number(v.toPrecision(7)));
const formatTime = (t) => new Date(t * 1000).toLocaleTimeString("vi-VN", { hour12: false });

function renderData(device) {
  const { ui, seen, series } = device;
  const time = Date.parse(seen.ts);
  ui.seen.textContent = [
    Number.isNaN(time) ? "Không rõ thời điểm" : `Dữ liệu cuối ${new Date(time).toLocaleString("vi-VN", { hour12: false })}`,
    seen.port && `cổng ${seen.port}`,
  ].filter(Boolean).join(", ");
  ui.err.hidden = device.err === undefined;
  ui.err.textContent = `Lỗi: ${device.err}`;
  ui.lost.hidden = device.lost === 0;
  ui.lost.textContent = `Mất ${device.lost} dòng (seq bị nhảy)`;
  for (const [field, value] of device.latest) {
    let chart = device.charts.get(field);
    if (!chart) {
      chart = createChart(field);
      device.charts.set(field, chart);
      ui.card.classList.toggle("wide", device.charts.size > 2);
      ui.fields.append(chart.node);
      chart.start();
    }
    chart.update(value, [series.times, series.fields.get(field) ?? []]);
  }
}

function createChart(field) {
  const value = el("span", { className: "value" });
  const at = el("span", { className: "at" });
  const box = el("div", { className: "chart", role: "img", ariaLabel: `Biểu đồ ${field}, 5 phút gần nhất` });
  const node = el("div", { className: "field" },
    el("div", { className: "field-head" }, el("span", { className: "name", textContent: field }), value, at), box);
  let plot, latest;

  function readout() {      // rê chuột hoặc chạm vào biểu đồ: hiện giá trị tại điểm đó
    const i = plot.cursor.idx;
    const v = i == null ? null : plot.data[1][i];
    value.textContent = formatNumber(v ?? latest);
    at.textContent = v == null ? "" : `lúc ${formatTime(plot.data[0][i])}`;
  }
  const axis = { stroke: "#a3b1c6", grid: { stroke: "#334155", width: 1 }, ticks: { show: false }, font: "12px system-ui" };
  return {
    node,
    start() {
      plot = new uPlot({
        width: box.clientWidth || 240,
        height: 120,
        legend: { show: false },
        cursor: { y: false, drag: { setScale: false } },
        scales: { x: { range: (_, min, max) => [max - WINDOW_S, max] } },
        axes: [
          { ...axis, size: 24, space: 70, values: (_, ticks) => ticks.map((t) => formatTime(t).slice(0, 5)), incrs: [60, 120, 300] },
          { ...axis, size: 52, space: 28 },
        ],
        series: [{}, { stroke: "#38bdf8", width: 1.5, spanGaps: true, points: { show: false } }],
        hooks: { setCursor: [() => latest !== undefined && readout()] },
      }, [[], []], box);
      new ResizeObserver(() => box.clientWidth && plot.setSize({ width: box.clientWidth, height: 120 })).observe(box);
    },
    update(v, data) {
      latest = v;
      plot.setData(data);
      readout();
    },
  };
}

/* ---------- bảng điều khiển ---------- */

function renderControls(device) {
  for (const finish of [...device.pending.values()]) finish("", "");
  const list = Object.entries(commands?.[device.name] ?? {});
  device.ui.controls.replaceChildren(...list.map(([cmd, params]) => createCommand(device, cmd, params ?? {})));
  renderState(device);
}

let nextId = 0;

function createCommand(device, cmd, params) {
  const inputs = Object.entries(params).map(([name, rule]) => {
    const id = `p${nextId++}`;
    const input = el("input", { id, type: rule.type === "int" ? "number" : "text", autocomplete: "off" });
    if (rule.type === "int") {
      input.step = 1;
      if (rule.min !== undefined) input.min = rule.min;
      if (rule.max !== undefined) input.max = rule.max;
      input.value = rule.min ?? 0;
    }
    const error = el("span", { id: `${id}-error`, className: "error", hidden: true });
    input.setAttribute("aria-describedby", `${id}-hint ${id}-error`);
    const check = () => {
      // ô number trả chuỗi rỗng khi chữ gõ vào không phải số
      const result = checkParam(input.value, rule);
      error.hidden = !result.error;
      error.textContent = result.error ?? "";
      input.setAttribute("aria-invalid", String(Boolean(result.error)));
      return result;
    };
    input.addEventListener("input", check);
    const node = el("div", {}, el("label", { htmlFor: id, textContent: name }), input,
      el("span", { id: `${id}-hint`, className: "hint", textContent: describeRule(rule) }), error);
    return { name, input, check, node };
  });

  const button = el("button", { type: "submit", textContent: inputs.length ? "Gửi" : cmd });
  button.dataset.cmd = cmd;
  const result = el("span", { className: "result", role: "status" });
  const form = el("form", { className: "command", noValidate: true, ariaLabel: `Lệnh ${cmd} của ${device.name}` });
  if (inputs.length) {
    button.ariaLabel = `Gửi lệnh ${cmd}`;
    form.append(el("h4", { textContent: cmd }), el("div", { className: "params" }, ...inputs.map((i) => i.node)));
  }
  form.append(el("div", { className: "send" }, button, result));

  const show = (state, text) => { result.dataset.state = state; result.textContent = text; };
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const checked = inputs.map((i) => ({ ...i, ...i.check() }));
    const invalid = checked.find((i) => i.error);
    if (invalid) {
      show("", "");
      invalid.input.focus();
      return;
    }
    if (!isOnline(device) || device.pending.has(cmd)) return;   // Enter vẫn có thể gọi tới đây

    const payload = JSON.stringify({ dev: device.name, cmd, ...Object.fromEntries(checked.map((i) => [i.name, i.value])) });
    const finish = (state, text) => {
      clearTimeout(timer);
      device.pending.delete(cmd);
      show(state, text);
      renderState(device);
    };
    const timer = setTimeout(() => {
      finish("bad", "Không nhận được xác nhận");
      log(`${device.name}: không nhận được xác nhận lệnh ${cmd}`, true);
    }, ACK_TIMEOUT_MS);
    device.pending.set(cmd, finish);
    show("wait", "Đang chờ xác nhận");
    renderState(device);
    log(`Đã gửi ${payload}`);
    publish(payload);
  });
  return form;
}

/* ---------- khởi động ---------- */

setInterval(() => {      // gộp cập nhật: cảm biến nhanh không làm nghẽn trang
  if (document.hidden) return;
  for (const device of devices.values()) {
    if (!device.dirty) continue;
    device.dirty = false;
    renderData(device);
  }
}, 500);

if (DEMO) {
  $("reconnect").hidden = $("settings").hidden = true;
  showConnection("ok", "Chế độ demo", "dữ liệu giả lập, không kết nối broker");
  const { startDemo } = await import("./demo.js");
  publish = startDemo(onMessage);
} else {
  const form = $("settings-form");
  let settings = loadSettings();
  for (const name of ["url", "username", "password"]) form.elements[name].value = settings[name];
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    settings = Object.fromEntries(new FormData(form));
    settings.url = settings.url.trim();
    saveSettings(settings);
    $("settings").open = false;
    connect(settings);
  });
  $("reconnect").addEventListener("click", () => connect(settings));
  connect(settings);
}
