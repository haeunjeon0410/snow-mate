// 영상 번호 읽기(extension/videoid.js) 시험. 실행: node tests/videoid_check.js
let failed = 0;
const eq = (got, want, msg) => { const g = JSON.stringify(got), w = JSON.stringify(want); if (g !== w) { failed++; console.log("FAIL", msg, "\n  ->", g, "\n  기대", w); } };

const store = {};
global.localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
let calls = [];
global.fetch = async (url) => {
  calls.push(url);
  await new Promise((r) => setTimeout(r, 5));
  const id = url.endsWith("id=100") ? "abcDEF123" : null;
  return { text: async () => (id ? `<iframe src="https://cmaker.sookmyung.ac.kr/em/${id}?x=1">` : "<html>없음</html>") };
};

(async () => {
  const V = require("../extension/videoid.js");
  const [a, b] = await Promise.all([V.resolve("100"), V.resolve("100")]);
  eq([a, b], ["abcDEF123", "abcDEF123"], "영상 번호를 읽는다");
  eq(calls.length, 1, "같은 번호를 동시에 물어도 보기 페이지는 한 번만 연다");
  eq(await V.resolve("100"), "abcDEF123", "기억해 둔 번호");
  eq(calls.length, 1, "기억에 있으면 다시 열지 않는다");
  eq(V.cached("100"), "abcDEF123", "cached는 기억만 본다");
  eq(JSON.parse(store["snowmate-cmid-video"]), { "100": "abcDEF123" }, "이 브라우저에 저장한다");
  eq(await V.resolve("200"), null, "못 찾으면 null");
  eq(JSON.parse(store["snowmate-cmid-video"]), { "100": "abcDEF123" }, "찾지 못한 것은 기억하지 않는다");
  await V.resolve("200");
  eq(calls.length, 3, "못 찾은 것은 다음에 다시 시도한다");
  eq(await V.resolve("../etc"), null, "숫자가 아닌 번호는 읽지 않는다");
  eq(calls.length, 3, "잘못된 번호는 요청하지 않는다");
  if (failed) process.exit(1);
  console.log("videoid ok");
})();
