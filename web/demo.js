// ?demo=1: đi qua cùng onMessage với dữ liệu thật, chỉ khác nguồn tin.

const COMMANDS = {
  "demo-lcd": {
    text: { line: { type: "int", min: 0, max: 1 }, value: { type: "str", max_len: 16, ascii: true } },
    clear: {},
    backlight: { value: { type: "int", min: 0, max: 1 } },
  },
  "demo-dht": { led: { value: { type: "int", min: 0, max: 1 } } },
  "demo-soil": { pump: { value: { type: "int", min: 0, max: 1 } } },
  "demo-adc": { led: { value: { type: "int", min: 0, max: 1 } } },
};

const wave = (t, period, amplitude) => amplitude * Math.sin((2 * Math.PI * t) / period) + (Math.random() - 0.5) * amplitude * 0.2;
const round = (v, digits) => Number(v.toFixed(digits));

const SENSORS = [
  { dev: "demo-dht", port: "ttyUSB0", every: 2,
    read: (t) => ({ temp: round(24 + wave(t, 240, 1.5), 1), hum: round(65 + wave(t, 180, 4), 1), fw: "1.0" }) },
  { dev: "demo-imu", port: "ttyUSB1", every: 0.5,
    read: (t) => ({
      ax: round(wave(t, 20, 0.8), 2), ay: round(wave(t, 33, 0.5), 2), az: round(9.81 + wave(t, 15, 0.2), 2),
      gx: round(wave(t, 12, 0.05), 4), gy: round(wave(t, 18, 0.03), 4), gz: round(wave(t, 25, 0.02), 4),
    }) },
  // máy Edge đã rớt: chỉ còn số liệu cũ và tin retain
  { dev: "demo-soil", port: "ttyUSB0", every: 5, stoppedAgo: 90, read: (t) => ({ moisture: round(41 + wave(t, 200, 3), 1) }) },
];

/** Bắt đầu giả lập; trả hàm nhận lệnh thay cho publish vào cloud/cmd. */
export function startDemo(onMessage) {
  const send = (topic, data, retained = false) =>
    onMessage(topic, typeof data === "string" ? data : JSON.stringify(data), retained);

  const refresh = () => {                                         // như reader: gửi lại "online" mỗi 20 giây
    for (const name of ["gateway", "demo-dht", "demo-imu", "demo-lcd"]) send(`status/${name}`, "online");
  };
  refresh();
  setInterval(refresh, 20000);
  send("status/demo-soil", "online", true);
  send("status/edge/demo-pi", "1");
  send("status/edge/demo-bbb", "0");
  send("status/demo-adc", "offline", true);
  send("meta/commands", COMMANDS);

  const now = Date.now() / 1000;
  for (const { dev, port, every, read, stoppedAgo = 0 } of SENSORS) {
    let seq = 0;
    const tick = (t) => {
      seq += seq === 40 ? 4 : 1;                                  // một lần nhảy seq: mất 3 dòng
      const values = seq % 30 === 0 && dev === "demo-dht" ? { err: "read_fail" } : read(t);
      send(`sensor/${dev}`, { dev, seq, ...values, ts: new Date(t * 1000).toISOString(), port }, stoppedAgo > 0);
    };
    for (let t = now - 300; t < now - stoppedAgo; t += every) tick(t);         // có sẵn 5 phút để xem biểu đồ
    if (!stoppedAgo) setInterval(() => tick(Date.now() / 1000), every * 1000);
  }

  return (payload) => {
    const { dev, cmd, value, ota: release, upload, seq, total, sha256 } = JSON.parse(payload);
    if (upload && seq === 0) send(`ack/${dev}`, { ota: "uploading", upload, detail: "" });
    if (upload && seq < total - 1) return;
    const ota = upload ? `upload-${sha256.slice(0, 8)}` : release;
    if (ota) {                                                    // bản "9" để xem trường hợp quay lại bản cũ
      const steps = ["downloading", "verifying", "backup", "flashing", "rebooting", ota === "9" ? "rolled_back" : "done"];
      steps.forEach((step, i) => setTimeout(() => send(`ack/${dev}`, { ota: step, version: ota, detail: "" }), 1000 * (i + 1)));
      return;
    }
    if (value === "timeout") return;                              // gõ "timeout" / "err" để xem hai trường hợp lỗi
    const ack = { dev, ack: cmd, ts: new Date().toISOString(), port: "ttyUSB2" };
    if (value === "err") ack.err = "demo_fail";
    setTimeout(() => send(`ack/${dev}`, ack), 600);
  };
}
