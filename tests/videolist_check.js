// 교수자 화면 영상 목록 합치기(extension/videolist.js) 시험. 실행: node tests/videolist_check.js
const V = require("../extension/videolist.js");
let failed = 0;
const eq = (got, want, msg) => { const g = JSON.stringify(got), w = JSON.stringify(want); if (g !== w) { failed++; console.log("FAIL", msg, "\n  ->", g, "\n  기대", w); } };

const page = [{ video_id: "a", title: "1주차" }, { video_id: "b", title: "2주차" }, { video_id: "c", title: "3주차" }];
const server = [{ video_id: "c", title: "3주차 서버", questions: 5 }, { video_id: "z", title: "다른 곳", questions: 1 }];
eq(V.merge(page, server).map((v) => [v.video_id, v.ready, v.questions]), [["a", false, 0], ["b", false, 0], ["c", true, 5], ["z", true, 1]], "강좌 페이지 순서, 서버만 아는 것은 뒤에");
eq(V.merge(page, []).map((v) => v.video_id), ["a", "b", "c"], "처음 보는 과목도 영상이 모두 나온다");
eq(V.merge(page, []).every((v) => v.ready === false), true, "서버에 없으면 준비 안 됨");
eq(V.merge([], server).map((v) => v.video_id), ["c", "z"], "페이지에서 못 읽으면 서버 목록만");
eq(V.merge([{ video_id: "a", title: "x" }, { video_id: "a", title: "y" }, null, {}], null).length, 1, "중복·빈 항목은 한 번만");
eq(V.merge(page, [{ video_id: "c", title: "", questions: 2 }])[2].title, "3주차", "서버에 제목이 없으면 페이지 제목");
if (failed) { console.log(failed + "개 실패"); process.exit(1); }
console.log("OK");

// 강좌 화면 안에서는 화면에 있는 영상만: 서버에만 있는 슬라이드 자료는 드롭다운에 섞이지 않는다. 화면을 못 읽었을 때는 서버 목록을 쓴다.
eq(V.merge(page, server, { pageOnly: true }).map((v) => v.video_id), ["a", "b", "c"], "pageOnly: 서버에만 있는 영상은 뺀다");
eq(V.merge([], server, { pageOnly: true }).map((v) => v.video_id), ["c", "z"], "pageOnly여도 화면을 못 읽었으면 서버 목록");
if (failed) process.exit(1);
eq(V.merge(page, server)[2].title, "3주차", "화면 제목을 우선");
