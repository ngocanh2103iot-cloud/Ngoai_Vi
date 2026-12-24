// Chạy: node --test tests/test_web.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { checkParam, CHUNK_SIZE, decimals, firmwareProblem, formatAge, formatNumber, isBinary, lostBetween, MAX_FIRMWARE, numericFields, otaProgress, parseMeta, presence, Series, toHex, uploadChunks, validVersion } from "../web/logic.js";

test("checkParam giống api", () => {
  const int = { type: "int", min: 0, max: 1 }, str = { type: "str", max_len: 3, ascii: true };
  assert.deepEqual(checkParam("1", int), { value: 1 });
  for (const bad of ["", " ", "2", "-1", "0.5", "x"]) assert.ok(checkParam(bad, int).error, bad);
  assert.deepEqual(checkParam(" ~", str), { value: " ~" });
  for (const bad of ["abcd", "độ", "a\n"]) assert.ok(checkParam(bad, str).error, bad);
  assert.deepEqual(checkParam("😀😀😀", { type: "str", max_len: 3 }), { value: "😀😀😀" });
  assert.deepEqual(checkParam("-99", { type: "int" }), { value: -99 });
});

test("seq", () => {
  assert.equal(lostBetween(null, 50), 0);
  assert.equal(lostBetween(5, 6), 0);
  assert.equal(lostBetween(5, 9), 3);
  assert.equal(lostBetween(5, 5), 0);
  assert.equal(lostBetween(900, 0), 0);
});

test("numericFields bỏ seq và trường không phải số", () => {
  assert.deepEqual(numericFields({ dev: "a", seq: 1, temp: 2.5, err: "x", port: "p" }), [["temp", 2.5]]);
});

test("định dạng số và thời gian", () => {
  assert.deepEqual([25, 24.6, -0.0334, 0.1 + 0.2].map(decimals), [0, 1, 4, 1]);
  assert.equal(formatNumber(25, 1), "25.0");
  assert.equal(formatNumber(24.65, 1), "24.65");
  assert.equal(formatNumber(1e-9, 2), "1e-9");
  assert.deepEqual([5, 90, 7200, 200000].map(formatAge), ["5 giây", "1 phút", "2 giờ", "2 ngày"]);
});

test("isBinary", () => {
  assert.ok(isBinary({ type: "int", min: 0, max: 1 }));
  for (const rule of [{ type: "int", min: 0, max: 2 }, { type: "int" }, { type: "str", max_len: 1 }]) assert.ok(!isBinary(rule));
});

test("parseMeta", () => {
  assert.equal(parseMeta('{"error":"hỏng"}').error, "hỏng");
  for (const bad of ["", "{", "[]", "null", "1"]) assert.ok(parseMeta(bad).error, bad);
  assert.deepEqual(parseMeta('{"error":{"led":{}}}').commands, { error: { led: {} } });
});

test("presence: tin retain chờ rồi mất liên lạc, tin mới thì online", () => {
  const T0 = 1000;                                    // lúc trang nối được broker
  const dev = { status: "online", freshAt: null };    // chỉ có tin retain
  assert.equal(presence(dev, T0, T0), "waiting");
  assert.equal(presence(dev, T0, T0 + 60), "waiting");
  assert.equal(presence(dev, T0, T0 + 60.1), "lost");

  dev.freshAt = T0 + 20;                              // tin mới đầu tiên
  assert.equal(presence(dev, T0, T0 + 20), "online");
  assert.equal(presence(dev, T0, T0 + 80), "online");
  assert.equal(presence(dev, T0, T0 + 80.1), "lost");
  dev.freshAt = T0 + 90;                              // có tin lại
  assert.equal(presence(dev, T0, T0 + 91), "online");

  assert.equal(presence(dev, T0 + 500, T0 + 510), "waiting");   // trang nối lại sau khi mất mạng lâu
  assert.equal(presence({ ...dev, status: "offline" }, T0, T0 + 91), "offline");
  assert.equal(presence({ status: undefined, freshAt: null }, T0, T0 + 500), "unknown");
  assert.equal(presence({ status: undefined, freshAt: T0 }, T0, T0 + 1), "online");   // chỉ có sensor/
  assert.equal(presence({ status: undefined, freshAt: T0 }, T0, T0 + 61), "lost");
});

test("Series giới hạn bộ nhớ, giữ đủ 5 phút, các cột cùng độ dài", () => {
  const s = new Series();
  for (let i = 0; i < 100000; i++) s.add(i / 100, [["a", i], ...(i > 50000 ? [["b", i]] : [])]);
  assert.ok(s.times.length <= 1501);
  assert.ok(s.times.at(-1) - s.times[0] > 299);
  for (const column of s.fields.values()) assert.equal(column.length, s.times.length);
  const n = s.times.length;
  s.add(s.times.at(-1) - 10, [["a", 0]]);      // tin đến muộn
  assert.equal(s.times.length, n);
  s.add(1, [["a", 7]]);                         // đồng hồ lùi xa
  assert.deepEqual([s.times, s.fields.get("a"), s.fields.get("b")], [[1], [7], [null]]);
});


test("otaProgress", () => {
  assert.deepEqual(otaProgress({ ota: "flashing", version: "1.1", detail: "" }),
    { state: "wait", text: "Đang ghi, không rút cáp (bản 1.1)", finished: false });
  assert.deepEqual(otaProgress({ ota: "failed", version: "1.1", detail: "sai sha256" }),
    { state: "bad", text: "Cập nhật lỗi (bản 1.1): sai sha256", finished: true });
  assert.equal(otaProgress({ ota: "done", version: "1.1" }).state, "ok");
  assert.ok(otaProgress({ ota: "rolled_back", version: "1.1" }).finished);
  for (const other of [{ ack: "led" }, { ack: "led", ota: "done" }, { ota: "constructor" }, {}]) assert.equal(otaProgress(other), null);
});

test("validVersion giống api", () => {
  for (const ok of ["1.1", "2", "1.0-rc1"]) assert.ok(validVersion(ok), ok);
  for (const bad of ["", "v1", "1/2", "1 1", "1".repeat(33)]) assert.ok(!validVersion(bad), bad);
});

test("uploadChunks: ghép lại đúng file, đủ trường, vừa giới hạn tin của broker", () => {
  const bytes = Uint8Array.from({ length: 2 * CHUNK_SIZE + 5 }, (_, i) => i * 7);
  const texts = [...uploadChunks({ dev: "a", upload: "id", sha256: "s", bytes })];
  const packets = texts.map((t) => JSON.parse(t));
  assert.deepEqual(packets.map(({ data, ...rest }) => rest),
    [0, 1, 2].map((seq) => ({ upload: "id", dev: "a", seq, total: 3, size: bytes.length, sha256: "s" })));
  assert.deepEqual(Buffer.concat(packets.map((p) => Buffer.from(p.data, "base64"))), Buffer.from(bytes));
  assert.ok(texts.every((t) => t.length < 100_000));
  assert.equal([...uploadChunks({ bytes: bytes.subarray(0, 8) }, 4)].length, 2);     // chia hết: không có gói rỗng
  assert.ok(MAX_FIRMWARE / CHUNK_SIZE <= 256);        // Chunk.total của api
});

test("firmwareProblem", () => {
  assert.equal(firmwareProblem(Uint8Array.of(0xe9, 1)), null);
  for (const bad of [[], [0x7f, 0xe9], [0]]) assert.match(firmwareProblem(Uint8Array.from(bad)), /0xE9/);
  const big = new Uint8Array(MAX_FIRMWARE + 1).fill(0xe9);
  assert.match(firmwareProblem(big), /tối đa/);
  assert.equal(firmwareProblem(big.subarray(1)), null);
});

test("toHex", () => assert.equal(toHex(Uint8Array.of(0, 15, 255)), "000fff"));
