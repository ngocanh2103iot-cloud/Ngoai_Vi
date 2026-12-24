import * as config from "./config.js";
import {
  checkParam, CHUNK_SIZE, decimals, describeRule, firmwareProblem, formatAge, formatNumber, isBinary, lostBetween,
  MAX_FIRMWARE, numericFields, otaProgress, parseMeta, presence, Series, STALE_S, toHex, uploadChunks, WINDOW_S,
} from "./logic.js";

const { mqtt, uPlot } = window;
const DEMO = new URLSearchParams(location.search).get("demo") === "1";
const TOPICS = ["sensor/#", "status/#", "ack/#", "meta/commands"];
const STORAGE_KEY = "ngoai-vi-dashboard";
const ACK_TIMEOUT_MS = 5000;
const OTA_START_MS = 45000;      // api kiểm tra file + reader nhả cổng, rồi mới có tin đầu tiên
const OTA_STEP_MS = 330000;      // dài hơn OTA_HOLD_MAX_S mặc định của reader
const UPLOAD_MS = 120000;        // bằng UPLOAD_TIMEOUT_S mặc định của api
const UPLOAD_ACCEPT_MS = 10000;  // api phải nhận phiên trong ngần này, rồi mới gửi các gói còn lại
const UPLOAD_GAP_MS = 150;       // EMQX Serverless cho mỗi client gửi tối đa 10 tin/giây
const RETRY_MS = 5000;
const LOG_SIZE = 50;
const REASONS = {   // mã lý do MQTT 5
  133: "Client ID không hợp lệ",
  134: "sai tên đăng nhập hoặc mật khẩu",
  135: "tài khoản không được phép kết nối",
  137: "broker đang quá tải",
  142: "phiên bị thay thế vì có kết nối khác trùng Client ID (Session taken over, mã 142)",
};

const STATES = {   // trạng thái → [màu, chữ]
  online: ["ok", "online"],
  waiting: ["wait", "đang chờ"],
  lost: ["bad", "mất liên lạc"],
  offline: ["bad", "offline"],
  unknown: ["", "không rõ"],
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
let connectedAt = 0;
let publish = null;    // (payload, qos = 0) → gửi vào cloud/cmd; QoS 1 thì Promise xong khi broker đã nhận

function showConnection(state, text, reason = "") {
  $("conn").dataset.state = state;
  $("conn-state").textContent = text;
  $("conn-reason").textContent = reason;
  connected = state === "ok";
  if (connected) {
    connectedAt = now();
    for (const device of devices.values()) device.lastSeq = null;   // tin lỡ lúc trang mất kết nối không phải do thiết bị
  }
  renderPresence();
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
    $("settings").scrollIntoView();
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
  on("message", (topic, payload, packet) => onMessage(topic, payload.toString(), packet.retain));
  // QoS 0 cho lệnh: không bị gửi lại muộn. QoS 1 cho gói file
  publish = (payload, qos = 0) => new Promise((resolve, reject) => {
    c.publish("cloud/cmd", payload, { qos }, (error) => (error && qos ? reject(error) : resolve()));
  });
}

/* ---------- tin nhắn ---------- */

const devices = new Map();
const gateway = { name: "Gateway (reader)", status: undefined, freshAt: null, state: "unknown" };
const edges = new Map();      // tên máy → payload của status/edge/<máy>
let commands = null;
let metaText = null;

const now = () => performance.now() / 1000;

/** retained: tin cũ broker lưu lại, gửi ngay sau khi subscribe; không chứng tỏ thiết bị còn sống. */
function onMessage(topic, text, retained) {
  const slash = topic.indexOf("/");
  const kind = topic.slice(0, slash), name = topic.slice(slash + 1);
  if (topic === "meta/commands") return onMeta(text);
  if (kind === "status") return onStatus(name, text, retained);
  let data;
  try { data = JSON.parse(text); } catch { return; }
  if (typeof data !== "object" || data === null) return;
  const device = getDevice(name);
  if (kind === "ack" && (data.upload !== undefined || data.ota === "rejected")) return device.ota.uploadReply(data);
  const progress = kind === "ack" ? otaProgress(data) : null;
  if (progress) return device.ota.show(progress);
  device.seen = { ts: data.ts, port: data.port };
  device.dirty = true;
  if (kind === "ack") onAck(device, data);
  else if (kind === "sensor") {
    onSensor(device, data);
    if (!retained) device.freshAt = now();
    renderState(device);
  }
}

function onStatus(name, text, retained) {
  if (name.startsWith("edge/")) {
    const edge = name.slice(5);
    if (edges.get(edge) === text) return;
    if (text === "") edges.delete(edge); else edges.set(edge, text);   // payload rỗng = xóa tin retain
    log(`Edge ${edge}: ${edgeState(text)[1]}`, edgeState(text)[0] === "bad");
    renderSystem();
    return;
  }
  const target = name === "gateway" ? gateway : getDevice(name);
  target.status = text || undefined;
  if (!text) target.freshAt = null;
  else if (text === "online" && !retained) target.freshAt = now();
  renderPresence();
}

function onSensor(device, data) {
  device.err = data.err;
  if (typeof data.fw === "string") device.fw = data.fw;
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

function edgeState(text) {
  if (text === "1") return ["ok", "đã nối Cloud"];
  if (text === "0") return ["bad", "mất kết nối Cloud"];
  return ["", text || "không rõ"];
}

function renderSystem() {
  const rows = [...edges].sort(([a], [b]) => a.localeCompare(b)).map(([name, text]) => [`Edge ${name}`, edgeState(text)]);
  if (gateway.status !== undefined) rows.unshift([gateway.name, STATES[gateway.state]]);
  const items = rows.map(([name, [state, label]]) => {
    const badge = el("span", { className: "state", textContent: label });
    badge.dataset.state = state;
    return el("li", {}, el("span", { textContent: name }), badge);
  });
  $("system").replaceChildren(...(items.length ? items : [el("li", { className: "empty", textContent: "Chưa nhận được trạng thái" })]));
}

/* ---------- thẻ thiết bị ---------- */

// thẻ cao thấp khác nhau: mỗi thẻ chiếm số hàng 8px vừa đủ (cộng 16px khoảng cách) để không chừa ô trống
const cardSizes = new ResizeObserver((entries) => {
  for (const { target } of entries) target.style.gridRow = `span ${Math.ceil((target.offsetHeight + 16) / 8)}`;
});

function getDevice(name) {
  let device = devices.get(name);
  if (device) return device;
  const ui = {
    badge: el("span", { className: "state" }),
    seen: el("p", { className: "meta" }),
    err: el("p", { className: "err", hidden: true }),
    lost: el("p", { className: "lost", hidden: true }),
    fields: el("div", { className: "fields" }),
    blocked: el("p", { className: "blocked", hidden: true }),
    controls: el("div"),
    ota: el("div"),
  };
  ui.card = el("article", { className: "device" },
    el("div", { className: "device-head" }, el("h3", { textContent: name }), ui.badge),
    ui.seen, ui.err, ui.lost, ui.fields, ui.blocked, ui.controls, ui.ota);
  device = {
    name, ui, status: undefined, freshAt: null, state: "unknown", seen: null, err: undefined, fw: undefined, dirty: false,
    lastSeq: null, lost: 0, latest: new Map(), series: new Series(), charts: new Map(),
    pending: new Map(),     // tên lệnh → hàm kết thúc chờ
  };
  device.ota = createOta(device);
  ui.ota.append(device.ota.node);
  devices.set(name, device);
  ui.card.dataset.name = name;
  cardSizes.observe(ui.card);
  renderControls(device);
  return device;
}

/** Tính lại trạng thái của thiết bị hoặc gateway, ghi nhật ký khi đổi. */
function updateState(target) {
  target.state = connected ? presence(target, connectedAt, now()) : "unknown";
  // reader đã tắt thì status của thiết bị không còn được cập nhật (docs/protocol.md)
  if (target !== gateway && target.state !== "unknown" && gateway.state === "offline") target.state = "offline";
  if (target.state === "unknown" || target.state === target.loggedState) return;
  target.loggedState = target.state;
  const [color, label] = STATES[target.state];
  log(`${target.name}: ${label}`, color === "bad");
}

function blockedReason(device) {
  if (!connected) return "chưa kết nối broker";
  if (gateway.state === "offline") return "gateway đang offline";
  return {
    waiting: "chỉ có trạng thái cũ lưu trên broker, đang chờ tin mới",
    lost: `mất liên lạc, quá ${STALE_S} giây không có tin mới`,
    offline: "thiết bị đang offline",
    unknown: "chưa nhận được trạng thái của thiết bị",
  }[device.state];
}

/** Đặt thẻ vào danh sách chính, hoặc vào mục gom các thiết bị không hoạt động. */
function placeCard({ ui: { card }, name, state, ota }) {
  // mất broker thì mọi thiết bị đều "không rõ"; dời thẻ thì ô đang gõ mất focus: cả hai đều để yên
  if (card.parentNode && (!connected || card.querySelector(":focus-visible"))) return;
  const active = state === "online" || state === "waiting" || ota.needsAttention();
  const list = $(active ? "devices" : "inactive-devices");
  if (card.parentNode === list) return;
  list.insertBefore(card, [...list.children].find((other) => other.dataset.name > name) ?? null);
}

function renderState(device) {
  updateState(device);
  const { card, badge, blocked, controls } = device.ui;
  [badge.dataset.state, badge.textContent] = STATES[device.state];
  card.dataset.state = badge.dataset.state;     // không online thì số liệu trên thẻ được làm mờ
  renderSeen(device);
  const online = device.state === "online";
  blocked.hidden = online || !controls.hasChildNodes();
  blocked.textContent = online ? "" : `Không gửi được lệnh: ${blockedReason(device)}`;
  for (const button of controls.querySelectorAll("button")) {
    button.disabled = !online || device.pending.has(button.dataset.cmd);
  }
  device.ota.render(online);
  placeCard(device);
}

function renderPresence() {
  const before = gateway.state;
  updateState(gateway);
  if (gateway.state !== before || gateway.status === undefined) renderSystem();
  for (const device of devices.values()) renderState(device);
  renderSummary();
}

function renderSummary() {
  const inactive = [...$("inactive-devices").children].map((card) => card.dataset.name);
  $("inactive").hidden = !inactive.length;
  $("inactive-names").textContent = `Không hoạt động (${inactive.length}): ${inactive.join(", ")}`;
  $("no-active").hidden = $("devices").hasChildNodes();
  $("no-active").textContent = inactive.length ? "Không có thiết bị nào đang hoạt động" : "Chưa có thiết bị nào";
  const states = [...devices.values()].map((device) => device.state);
  const text = Object.keys(STATES).map((state) => [states.filter((s) => s === state).length, STATES[state]])
    .filter(([count]) => count).map(([count, [color, label]]) => [`${count} ${label}`, color]);
  const key = text.join();
  if ($("summary").dataset.key === key) return;    // vùng role=status: chỉ đổi khi có thay đổi thật
  $("summary").dataset.key = key;
  $("summary").replaceChildren(...text.flatMap(([label, color]) => {
    const badge = el("span", { className: "state", textContent: label });
    badge.dataset.state = color;
    return [badge, " "];
  }));
}

function renderSeen({ ui, seen, state, fw }) {
  let text = state === "online" ? "Đang hoạt động, không gửi số liệu" : "Chưa nhận được tin nào";
  if (seen) {
    const time = Date.parse(seen.ts);
    const age = Math.max(0, (Date.now() - time) / 1000);
    text = Number.isNaN(time) ? "Không rõ thời điểm" : `Tin cuối ${new Date(time).toLocaleString("vi-VN", { hour12: false })}`;
    if (state !== "online" && !Number.isNaN(time)) text += ` (${formatAge(age)} trước)`;
    if (seen.port) text += `, cổng ${seen.port}`;
    if (fw) text += `, firmware ${fw}`;
  }
  if (ui.seen.textContent !== text) ui.seen.textContent = text;
}

const formatTime = (t) => new Date(t * 1000).toLocaleTimeString("vi-VN", { hour12: false });

function renderData(device) {
  const { ui, series } = device;
  renderSeen(device);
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
  const range = el("p", { className: "range" });
  // slider: trình đọc màn hình chuyển phím mũi tên cho trang và đọc aria-valuetext
  const box = el("div", { className: "chart", role: "slider", tabIndex: 0, ariaLabel: `Biểu đồ ${field}, 5 phút gần nhất` });
  const node = el("div", { className: "field" },
    el("div", { className: "field-head" }, el("span", { className: "name", textContent: field }), value, at), range, box);
  let plot, latest;
  let digits = 0;
  let pinned = null;        // thời điểm đang chọn bằng bàn phím

  const format = (v) => formatNumber(v, digits);
  const pointText = (i) => `${format(plot.data[1][i])} lúc ${formatTime(plot.data[0][i])}`;

  function readout() {      // rê chuột, chạm hoặc phím mũi tên: hiện giá trị tại điểm đó
    const i = plot.cursor.idx;
    const v = i == null ? null : plot.data[1][i];
    value.textContent = format(v ?? latest);
    at.textContent = v == null ? "" : `lúc ${formatTime(plot.data[0][i])}`;
  }

  function moveCursor() {
    plot.setCursor(pinned === null ? { left: -10, top: -10 } : { left: plot.valToPos(pinned, "x"), top: 0 });
  }

  function describe(i, text) {
    box.setAttribute("aria-valuemin", 0);
    box.setAttribute("aria-valuemax", Math.max(plot.data[0].length - 1, 0));
    box.setAttribute("aria-valuenow", i);
    box.setAttribute("aria-valuetext", text);
  }

  box.addEventListener("keydown", (event) => {
    const step = { ArrowLeft: -1, ArrowRight: 1, PageDown: -10, PageUp: 10, Home: -Infinity, End: Infinity }[event.key];
    const [times, values] = plot.data;
    if (event.key === "Escape") {
      pinned = null;
      moveCursor();
      return;
    }
    if (step === undefined || !times.length) return;
    event.preventDefault();
    const points = times.map((_, i) => i).filter((i) => values[i] !== null);
    if (!points.length) return;
    // chưa chọn điểm nào thì bắt đầu từ điểm mới nhất
    const from = pinned === null ? points.length : points.findIndex((i) => times[i] >= pinned);
    const i = points[Math.min(Math.max(from + step, 0), points.length - 1)];
    pinned = times[i];
    moveCursor();
    describe(i, pointText(i));
  });
  box.addEventListener("blur", () => { pinned = null; moveCursor(); });

  const axis = { stroke: "#a3b1c6", grid: { stroke: "#334155", width: 1 }, ticks: { show: false }, font: "12px system-ui" };
  const size = () => ({ width: box.clientWidth || 240, height: box.clientHeight || 120 });
  return {
    node,
    start() {
      plot = new uPlot({
        ...size(),
        legend: { show: false },
        padding: [8, 18, 0, 0],    // đủ chỗ cho nửa nhãn giờ ở mép phải
        cursor: { y: false, drag: { setScale: false } },
        scales: { x: { range: (_, min, max) => [max - WINDOW_S, max] } },
        axes: [
          { ...axis, size: 24, space: 70, values: (_, ticks) => ticks.map((t) => formatTime(t).slice(0, 5)), incrs: [60, 120, 300] },
          { ...axis, size: 42, space: 24 },
        ],
        series: [{}, { stroke: "#38bdf8", width: 1.5, spanGaps: true, points: { show: false } }],
        hooks: { setCursor: [() => latest !== undefined && readout()] },
      }, [[], []], box);
      new ResizeObserver(() => box.clientWidth && plot.setSize(size())).observe(box);
    },
    update(v, data) {
      latest = v;
      digits = Math.max(digits, decimals(v));
      plot.setData(data);
      if (pinned !== null) {
        if (pinned < data[0][0]) pinned = data[0][0];   // điểm đang chọn đã trôi khỏi cửa sổ 5 phút
        moveCursor();
      }
      readout();
      const values = data[1].filter((x) => x !== null);
      if (!values.length) return;
      const low = format(values.reduce((a, b) => Math.min(a, b))), high = format(values.reduce((a, b) => Math.max(a, b)));
      range.textContent = `thấp ${low}, cao ${high}`;
      // đang focus thì không đổi, tránh trình đọc màn hình đọc liên tục
      if (document.activeElement !== box) describe(data[0].length - 1, `mới nhất ${format(v)}, thấp nhất ${low}, cao nhất ${high}`);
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

/** Ô nhập của một tham số: {name, node, input, check}. check() trả {value} hoặc {error}. */
function createParam(name, rule) {
  const id = `p${nextId++}`;
  if (isBinary(rule)) {
    const radios = [rule.min, rule.max].map((value, i) => el("input", { type: "radio", name: id, value, checked: i === 0 }));
    const node = el("fieldset", {}, el("legend", { textContent: name }), el("div", { className: "choices" },
      ...radios.map((radio) => el("label", {}, radio, el("span", { textContent: radio.value })))));
    return { name, node, input: radios[0], check: () => ({ value: Number(radios.find((radio) => radio.checked).value) }) };
  }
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
  return { name, node, input, check };
}

function createCommand(device, cmd, params) {
  const entries = Object.entries(params);
  const result = el("span", { className: "result", role: "status" });
  const show = (state, text) => { result.dataset.state = state; result.textContent = text; };
  const createButton = (props) => {
    const button = el("button", { type: "submit", ...props });
    button.dataset.cmd = cmd;
    return button;
  };

  function send(values, prefix = "") {
    renderState(device);        // tính lại ngay lúc gửi, không đợi nhịp cập nhật
    if (device.state !== "online" || device.pending.has(cmd)) return;   // Enter vẫn có thể gọi tới đây
    const payload = JSON.stringify({ dev: device.name, cmd, ...values });
    const finish = (state, text) => {
      clearTimeout(timer);
      device.pending.delete(cmd);
      show(state, text && prefix + text);
      renderState(device);
    };
    const timer = setTimeout(() => {
      finish("bad", "Không nhận được xác nhận");
      log(`${device.name}: không nhận được xác nhận lệnh ${cmd}`, true);
    }, ACK_TIMEOUT_MS);
    device.pending.set(cmd, finish);
    show("wait", `${prefix}Đang chờ xác nhận`);
    renderState(device);
    log(`Đã gửi ${payload}`);
    publish(payload);
  }

  const form = el("form", { className: "command", noValidate: true, ariaLabel: `Lệnh ${cmd} của ${device.name}` });

  if (entries.length === 1 && isBinary(entries[0][1])) {      // bật/tắt: bấm là gửi
    const [name, rule] = entries[0];
    form.append(el("h4", { textContent: cmd }), el("div", { className: "send" },
      el("span", { className: "hint", textContent: name }),
      ...[rule.min, rule.max].map((value) => createButton({ value, textContent: value, ariaLabel: `Gửi ${cmd}, ${name} bằng ${value}` })),
      result));
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const value = Number(event.submitter.value);
      send({ [name]: value }, `${name} = ${value}: `);
    });
    return form;
  }

  const inputs = entries.map(([name, rule]) => createParam(name, rule));
  if (inputs.length) {
    form.append(el("h4", { textContent: cmd }), el("div", { className: "params" }, ...inputs.map((i) => i.node)));
  }
  form.append(el("div", { className: "send" },
    createButton(inputs.length ? { textContent: "Gửi", ariaLabel: `Gửi lệnh ${cmd}` } : { textContent: cmd }), result));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const checked = inputs.map((i) => ({ ...i, ...i.check() }));
    const invalid = checked.find((i) => i.error);
    if (invalid) {
      show("", "");
      invalid.input.focus();
      return;
    }
    send(Object.fromEntries(checked.map((i) => [i.name, i.value])));
  });
  return form;
}

/* ---------- cập nhật firmware ---------- */

/** Mục cập nhật firmware của một thiết bị: {node, show, uploadReply, render, needsAttention}. */
function createOta(device) {
  const id = `ota${nextId++}`;
  const fileInput = el("input", { id: `${id}-file`, type: "file", accept: ".bin" });
  const fileInfo = el("p", { id: `${id}-info`, className: "hint", role: "status",
    textContent: `Chỉ ảnh ứng dụng ESP, tối đa ${MAX_FIRMWARE / 1024 / 1024} MB` });
  fileInput.setAttribute("aria-describedby", fileInfo.id);
  const confirm = el("input", { id: `${id}-confirm`, type: "text", autocomplete: "off", autocapitalize: "none", spellcheck: false });
  const fileButton = el("button", { type: "submit", textContent: "Nạp file", ariaLabel: `Nạp file .bin vào ${device.name}` });
  const fileForm = el("form", { className: "command", noValidate: true, ariaLabel: `Nạp file .bin vào ${device.name}` },
    el("h4", { textContent: "Nạp file .bin" }),
    el("div", {}, el("label", { htmlFor: fileInput.id, textContent: "File firmware" }), fileInput, fileInfo),
    el("div", {}, el("label", { htmlFor: confirm.id, textContent: `Gõ lại ${device.name} để xác nhận` }), confirm),
    el("div", { className: "send" }, fileButton));

  const bar = el("progress", { max: 1, hidden: true, ariaLabel: "Tiến trình gửi file" });
  const result = el("p", { className: "result", role: "status" });
  const node = el("details", { className: "ota" }, el("summary", { textContent: "Cập nhật firmware" }), fileForm, bar, result);
  let timer = null;         // khác null: đang chờ tin tiến trình kế tiếp
  let firmware = null;      // {name, bytes, sha256} đã kiểm tra
  let session = null;       // phiên đang gửi file: {id, accept, abort, sent}

  function show({ state, text, finished }, timeout = OTA_STEP_MS) {
    clearTimeout(timer);
    timer = finished ? null : setTimeout(() => show({ state: "bad", text: "Không nhận được kết quả", finished: true }), timeout);
    session = null;         // có tiến trình nạp nghĩa là Edge đã nhận đủ file
    bar.hidden = true;
    node.open = true;       // tiến trình có thể do nơi khác gửi (curl), vẫn hiện ra
    result.dataset.state = state;
    result.textContent = text;
    log(`${device.name}, OTA: ${text}`, state === "bad");
    renderState(device);
  }

  async function readFirmware(file) {
    if (file.size > MAX_FIRMWARE) throw new Error(`File ${file.size} byte, tối đa ${MAX_FIRMWARE} byte`);   // khỏi đọc file lớn
    const bytes = new Uint8Array(await file.arrayBuffer());
    const problem = firmwareProblem(bytes);
    if (problem) throw new Error(problem);
    if (!window.crypto.subtle) throw new Error("Trình duyệt chỉ tính được sha256 trên trang https hoặc localhost");
    return { name: file.name, bytes, sha256: toHex(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes))) };
  }

  fileInput.addEventListener("change", async () => {
    const [file] = fileInput.files;
    firmware = null;
    confirm.value = "";
    let text = "", bad = false;
    if (file) {
      try {
        const read = await readFirmware(file);
        if (fileInput.files[0] !== file) return;      // đã chọn file khác trong lúc đọc
        firmware = read;
        text = `${read.name}, ${read.bytes.length} byte, sha256 ${read.sha256}`;
      } catch (error) {
        if (fileInput.files[0] !== file) return;
        [text, bad] = [error.message, true];
      }
    }
    fileInfo.textContent = text;
    fileInfo.classList.toggle("bad", bad);
    fileInput.setAttribute("aria-invalid", String(bad));
    renderState(device);
  });
  confirm.addEventListener("input", () => renderState(device));

  fileForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    renderState(device);
    if (fileButton.disabled) return;
    const { name, bytes, sha256 } = firmware;
    const upload = toHex(crypto.getRandomValues(new Uint8Array(16)));
    const total = Math.ceil(bytes.length / CHUNK_SIZE);
    show({ state: "wait", text: `Đang gửi ${name}`, finished: false }, UPLOAD_MS);
    confirm.value = "";
    const current = session = { id: upload };
    const accepted = new Promise((resolve) => { current.accept = resolve; });
    const aborted = new Promise((_, reject) => { current.abort = (reason) => reject(new Error(reason)); });
    aborted.catch(() => {});      // có thể bị hủy lúc không ai đang chờ
    bar.value = 0;
    bar.hidden = false;
    let sent = 0;
    try {
      for (const payload of uploadChunks({ dev: device.name, upload, sha256, bytes })) {
        const gap = new Promise((resolve) => setTimeout(resolve, UPLOAD_GAP_MS));
        await Promise.race([publish(payload, 1), aborted]);
        if (sent === 0) {
          const late = setTimeout(() => current.abort("Máy Edge không nhận file: api chưa chạy hoặc là bản cũ"), UPLOAD_ACCEPT_MS);
          await Promise.race([accepted, aborted]).finally(() => clearTimeout(late));
        }
        await Promise.race([gap, aborted]);
        if (session !== current) return;              // đã sang bước nạp hoặc hết giờ
        sent += 1;
        bar.value = sent / total;
        result.textContent = `Đang gửi ${name}: ${sent}/${total} gói`;
      }
      show({ state: "wait", text: `Đã gửi xong ${name}, chờ máy Edge nạp`, finished: false }, OTA_START_MS);
      current.sent = true;
      session = current;      // api vẫn có thể từ chối sau khi ghép (sai sha256)
      await aborted;
    } catch (error) {
      if (session === current) show({ state: "bad", text: `Không gửi được file: ${error.message}`, finished: true });
    }
  });

  /** Tin của api về phiên upload; của phiên khác (trình duyệt khác) thì bỏ qua. */
  function uploadReply({ ota, upload, detail }) {
    if (upload === undefined) return log(`${device.name}, OTA bị từ chối: ${detail}`, true);   // lệnh OTA kiểu cũ
    if (session?.id !== upload) return;
    if (ota === "uploading") session.accept();
    if (ota === "rejected") session.abort(detail);
  }

  function render(online) {
    const busy = !online || timer !== null;
    fileButton.disabled = busy || firmware === null || confirm.value !== device.name;
    fileInput.disabled = confirm.disabled = timer !== null;
    if (session && !session.sent && !connected) session.abort("mất kết nối broker");
  }
  // đang nạp thì ESP offline tạm thời, nạp lỗi thì phải thấy lý do: không cất thẻ đi
  const needsAttention = () => timer !== null || result.dataset.state === "bad";
  return { node, show, uploadReply, render, needsAttention };
}

/* ---------- khởi động ---------- */

setInterval(renderPresence, 1000);     // quá hạn thì không có tin nào báo, phải tự tính lại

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
  connectedAt -= STALE_S - 10;          // thiết bị chỉ có tin retain: "đang chờ" 10 giây rồi "mất liên lạc"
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
