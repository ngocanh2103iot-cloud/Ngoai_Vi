// Phần không đụng tới DOM; kiểm tra bằng: node --test tests/test_web.mjs

export const WINDOW_S = 300;       // biểu đồ 5 phút
// shortcut: tối đa 5 điểm/giây (1500 điểm/5 phút), đỉnh ngắn hơn 200 ms có thể không lên biểu đồ;
// cần xem tín hiệu nhanh hơn thì đổi sang gộp min/max theo ô thời gian
export const MIN_STEP_S = 0.2;
export const STALE_S = 60;         // quá ngần này giây không có tin mới thì coi là mất liên lạc

/**
 * Trạng thái của thiết bị hoặc gateway: "online" | "waiting" | "lost" | "offline" | "unknown".
 * status: payload status/<dev> gần nhất, kể cả tin retain; freshAt: lúc nhận tin mới gần nhất (null = chưa có);
 * connectedAt: lúc trang nối được broker. Mọi mốc tính bằng giây trên cùng một đồng hồ.
 */
export function presence({ status, freshAt }, connectedAt, now) {
  if (status === "offline") return "offline";
  if (freshAt !== null && now - freshAt <= STALE_S) return "online";
  if (status !== "online" && freshAt === null) return "unknown";
  // tin retain "online" có thể đã cũ: cho reader một khoảng để gửi lại
  return status === "online" && now - connectedAt <= STALE_S ? "waiting" : "lost";
}

/** Kiểm tra giá trị nhập (chuỗi) theo quy tắc của meta/commands. Trả {value} hoặc {error}. */
export function checkParam(text, rule) {
  if (rule.type === "int") {
    const value = Number(text);
    if (text.trim() === "" || !Number.isSafeInteger(value)) return { error: "Cần nhập số nguyên" };
    if (value < rule.min || value > rule.max) return { error: `Ngoài khoảng cho phép (${describeRule(rule)})` };
    return { value };
  }
  const length = [...text].length;   // đếm ký tự như Python, không phải đơn vị UTF-16
  if (length > rule.max_len) return { error: `Dài ${length} ký tự, tối đa ${rule.max_len}` };
  if (rule.ascii && !/^[\x20-\x7e]*$/.test(text)) return { error: "Chỉ dùng ký tự ASCII (không dấu tiếng Việt)" };
  return { value: text };
}

export function describeRule(rule) {
  if (rule.type === "int") {
    if (rule.min !== undefined && rule.max !== undefined) return `${rule.min} đến ${rule.max}`;
    if (rule.min !== undefined) return `từ ${rule.min}`;
    if (rule.max !== undefined) return `tối đa ${rule.max}`;
    return "số nguyên";
  }
  return [rule.max_len !== undefined && `tối đa ${rule.max_len} ký tự`, rule.ascii && "ASCII"]
    .filter(Boolean).join(", ") || "chuỗi";
}

/** Số dòng mất giữa hai seq; seq lùi hoặc lặp lại (ESP khởi động lại, tin trùng) không tính là mất. */
export function lostBetween(previous, seq) {
  return previous !== null && seq > previous + 1 ? seq - previous - 1 : 0;
}

/** Mọi trường số của một tin sensor, trừ seq. */
export function numericFields(data) {
  return Object.entries(data).filter(([name, v]) => name !== "seq" && typeof v === "number");
}

/** Số chữ số thập phân cần để hiện v (tối đa 6). */
export function decimals(v) {
  const text = String(Number(v.toPrecision(7)));
  return text.includes("e") ? 0 : Math.min(text.split(".")[1]?.length ?? 0, 6);
}

/** Hiện số với ít nhất `digits` chữ số thập phân, để 25 và 24.6 thẳng hàng. */
export function formatNumber(v, digits) {
  const text = String(Number(v.toPrecision(7)));
  return text.includes("e") ? text : v.toFixed(Math.max(digits, decimals(v)));
}

export function formatAge(seconds) {
  if (seconds < 60) return `${Math.floor(seconds)} giây`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)} phút`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} giờ`;
  return `${Math.floor(seconds / 86400)} ngày`;
}

/** Tham số chỉ có hai giá trị (0/1): hiện hai nút thay cho ô số. */
export const isBinary = (rule) => rule.type === "int" && rule.max - rule.min === 1;

const OTA_LABELS = {
  downloading: "Đang tải firmware", verifying: "Đang kiểm tra file", backup: "Đang sao lưu bản cũ",
  flashing: "Đang ghi, không rút cáp", rebooting: "Đã ghi xong, chờ thiết bị online lại",
  done: "Đã cập nhật xong", rolled_back: "Đã quay lại bản cũ", failed: "Cập nhật lỗi",
};

/** Tiến trình OTA trong một tin ack/<dev>. Trả {state, text, finished}, hoặc null nếu là ack của lệnh thường. */
export function otaProgress(data) {
  if (data.ack !== undefined || !Object.hasOwn(OTA_LABELS, data.ota)) return null;
  const state = { done: "ok", rolled_back: "bad", failed: "bad" }[data.ota] ?? "wait";
  const text = `${OTA_LABELS[data.ota]} (bản ${data.version})${data.detail ? `: ${data.detail}` : ""}`;
  return { state, text, finished: state !== "wait" };
}

/** Cùng quy tắc với api. */
export const validVersion = (text) => /^[0-9][0-9A-Za-z.-]{0,31}$/.test(text);

export const MAX_FIRMWARE = 2 * 1024 * 1024;   // cùng mặc định với UPLOAD_MAX_BYTES của api
export const CHUNK_SIZE = 64 * 1024;           // base64 thành khoảng 87 KB, EMQX Serverless cho tối đa 1 MB một tin

/** Lý do không nhận file .bin, hoặc null. */
export function firmwareProblem(bytes) {
  if (bytes.length > MAX_FIRMWARE) return `File ${bytes.length} byte, tối đa ${MAX_FIRMWARE} byte`;
  if (bytes[0] !== 0xe9) return "Không phải ảnh firmware ESP (byte đầu phải là 0xE9)";
  return null;
}

export const toHex = (bytes) => Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");

/** Chia file thành các payload cho cloud/cmd; tạo từng gói khi cần. */
export function* uploadChunks({ dev, upload, sha256, bytes }, chunkSize = CHUNK_SIZE) {
  const total = Math.ceil(bytes.length / chunkSize);
  for (let seq = 0; seq < total; seq++) {
    const binary = Array.from(bytes.subarray(seq * chunkSize, (seq + 1) * chunkSize), (b) => String.fromCharCode(b)).join("");
    yield JSON.stringify({ upload, dev, seq, total, size: bytes.length, sha256, data: btoa(binary) });
  }
}

/** Đọc meta/commands. Trả {commands} hoặc {error}. */
export function parseMeta(text) {
  let data;
  try { data = JSON.parse(text); } catch { return { error: "nội dung meta/commands không phải JSON" }; }
  if (typeof data !== "object" || data === null || Array.isArray(data)) {
    return { error: "nội dung meta/commands sai cấu trúc" };
  }
  // "error" là object thì đó là một thiết bị tên error
  if (typeof data.error === "string") return { error: data.error };
  return { commands: data };
}

/** Chuỗi số liệu của một thiết bị: các trường dùng chung trục thời gian, chỉ giữ 5 phút gần nhất. */
export class Series {
  times = [];
  fields = new Map();   // tên trường → mảng cùng độ dài với times, null = tin đó không có trường này

  add(t, entries) {
    const last = this.times.at(-1);
    if (last - t > WINDOW_S) {          // đồng hồ Edge vừa được chỉnh lùi: bắt đầu lại
      this.times = [];
      for (const name of this.fields.keys()) this.fields.set(name, []);
    } else if (t - last < MIN_STEP_S) {   // quá dày, hoặc tin cũ đến muộn
      return;
    }
    this.times.push(t);
    const values = new Map(entries);
    for (const name of values.keys()) {
      if (!this.fields.has(name)) this.fields.set(name, Array(this.times.length - 1).fill(null));
    }
    for (const [name, column] of this.fields) column.push(values.get(name) ?? null);
    const expired = this.times.findIndex((x) => x >= t - WINDOW_S);
    if (expired > 0) {
      this.times.splice(0, expired);
      for (const column of this.fields.values()) column.splice(0, expired);
    }
  }
}
