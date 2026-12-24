// Chạy: node --test tests/test_web.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { checkParam, lostBetween, numericFields, parseMeta, Series } from "../web/logic.js";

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

test("parseMeta", () => {
  assert.equal(parseMeta('{"error":"hỏng"}').error, "hỏng");
  for (const bad of ["", "{", "[]", "null", "1"]) assert.ok(parseMeta(bad).error, bad);
  assert.deepEqual(parseMeta('{"error":{"led":{}}}').commands, { error: { led: {} } });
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
