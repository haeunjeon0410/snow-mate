// 영상↔강의자료 짝 맞추기 규칙(extension/pairing.js) 시험. 실행: node tests/pairing_check.js
// 사례는 실제 강좌 구조에서 가져왔다 (docs/facts.md F43, F54).
const P = require("../extension/pairing.js");
let failed = 0;
const eq = (got, want, msg) => { const g = got && got.name; if (g !== want) { failed++; console.log("FAIL", msg, "->", g, "(기대:", want + ")"); } };

// 현대인의뇌질환: 주차마다 "제N장 강의자료"와 "뇌질환 제N장"이 같은 주에 있다. 4주차에는 영상이 둘이다.
const brain = [
  { name: "강의 계획서-수정", week: 1 }, { name: "제1장 강의자료", week: 1 }, { name: "제2장 강의자료", week: 2 },
  { name: "제3장 강의자료", week: 3 }, { name: "제4장 강의자료", week: 4 }, { name: "제10장 강의자료", week: 11 }, { name: "제11장 강의자료", week: 12 },
];
eq(P.pick(brain, { name: "뇌질환 제10장", week: 11 }), "제10장 강의자료", "뇌질환 10장");
eq(P.pick(brain, { name: "뇌질환 제4장", week: 4 }), "제4장 강의자료", "뇌질환 4장");
eq(P.pick(brain, { name: "뇌발달 장애-supplement", week: 4 }), "제4장 강의자료", "같은 주의 보충 영상도 그 주의 자료");
eq(P.pick(brain, { name: "뇌질환 제1장", week: 1 }), "제1장 강의자료", "1주차에는 계획서도 있지만 장 번호가 맞는 자료");

// 알고리즘: 영상 이름은 날짜-단원-단원명(차시), PDF는 단원 단위로 차시가 공유하고 다른 주에 있을 수도 있다.
const algo = [
  { name: "1-intro", week: 1 }, { name: "2-recursion", week: 2 }, { name: "3-dynamic_programming", week: 4 },
];
eq(P.pick(algo, { name: "260915-2-recursion(1)", week: 3 }), "2-recursion", "다른 주의 PDF를 단원 이름으로");
eq(P.pick(algo, { name: "260924-3-dynamic_programming(1)", week: 4 }), "3-dynamic_programming", "같은 주");
eq(P.pick(algo, { name: "260929-3-dynamic_programming(2)", week: 5 }), "3-dynamic_programming", "2차시도 같은 PDF를 공유");

// 알고리즘 실제 구조의 어려운 사례: 같은 주에 다른 주제의 PDF가 있어도 단원 번호·이름이 맞는 앞 주의 PDF가 이긴다
const algo2 = [{ name: "1-algorithm_analysis", week: 1 }, { name: "Algorithm Programming Tutorial", week: 2 }, { name: "4-greedy", week: 7 }, { name: "Greedy 연습문제 풀이", week: 9 }];
eq(P.pick(algo2, { name: "260908-1-algorithm_analysis(2)", week: 2 }), "1-algorithm_analysis", "같은 주의 다른 주제 PDF보다 단원이 맞는 PDF");
eq(P.pick(algo2, { name: "260910-algorithm_programming", week: 2 }), "Algorithm Programming Tutorial", "번호 없는 영상은 이름이 닮은 같은 주 PDF");
eq(P.pick(algo2, { name: "261027-4-greedy(3)", week: 9 }), "4-greedy", "같은 주의 연습문제 PDF보다 단원 PDF");

// 알고리즘 NP 단원(12/10 실제 강좌): 본 자료는 13주차, 영상은 14주차이고 14주차에는 1쪽짜리 연습문제 PDF가 있다 → 본 자료
const np = [{ name: "6-NP-hardness", week: 13 }, { name: "6-NP-hardness_sample_problems", week: 14 }, { name: "Homework 4-6 review", week: 15 }];
eq(P.pick(np, { name: "261201-6-NP-hardness(1)", week: 14 }), "6-NP-hardness", "같은 주의 연습문제 PDF보다 이름이 꼭 맞는 단원 PDF");
eq(P.pick(np, { name: "261203-6-NP-hardness(2)", week: 14 }), "6-NP-hardness", "2차시도 본 자료");
eq(P.pick(np, { name: "NP-hardness sample problems 풀이", week: 14 }), "6-NP-hardness_sample_problems", "연습문제 풀이 영상은 연습문제 PDF");

// 데이터베이스 과목: 영상 "2-ER (part-1)"은 3주차인데 PDF "ER"는 2주차, 같은 3주차의 "Relational Model"이 아니다
const db = [{ name: "ER", week: 2 }, { name: "Relational Model", week: 3 }, { name: "Relational Algebra", week: 6 }];
eq(P.pick(db, { name: "2-ER (part-1)", week: 3 }), "ER", "두 글자 약어도 이름 단서");
eq(P.pick(db, { name: "relational model (part-3)", week: 5 }), "Relational Model", "주가 달라도 이름이 같은 PDF");

// 영상만 있고 자료가 없는 과목(컴퓨터그래픽스): 고르지 않는다
eq(P.pick([], { name: "CG-05.Projection(1-17)", week: 5 }), null, "PDF가 없는 강좌");

// 같은 주에 PDF가 둘이면 이름이 닮은 것
const two = [{ name: "2-recursion", week: 3 }, { name: "3-dynamic_programming", week: 3 }];
eq(P.pick(two, { name: "260915-2-recursion(1)", week: 3 }), "2-recursion", "같은 주 PDF 둘 중 단원이 맞는 것");
eq(P.pick(two, { name: "260924-3-dynamic_programming(1)", week: 3 }), "3-dynamic_programming", "같은 주 PDF 둘 중 단원이 맞는 것(2)");

// 근거가 없으면 고르지 않는다
eq(P.pick([{ name: "2-recursion", week: 2 }], { name: "특강 영상", week: 9 }), null, "다른 주이고 닮지도 않으면 고르지 않는다");
eq(P.pick([{ name: "5장 강의자료", week: 9 }], { name: "뇌질환 제6장", week: 9 }), null, "같은 주라도 번호가 다르면 고르지 않는다");
eq(P.pick([], { name: "x", week: 1 }), null, "PDF가 없다");
// 같은 주에 번호 없는 PDF 하나뿐이면 그것
eq(P.pick([{ name: "강의노트", week: 6 }], { name: "재무회계 19장 리스", week: 6 }), "강의노트", "같은 주 하나뿐인 PDF");

// 네트워크보안: 영상 "NetSec_13"은 7주차, 같은 주에 "Chapter 7"과 "Chapter 8"이 있고 이름 단서가 없다 → 고르지 않는다
const net = [{ name: "Chapter 6. 공개키 암호", week: 5 }, { name: "Chapter 7. 하이브리드암호시스템", week: 7 }, { name: "Chapter 8. 해시함수", week: 7 }];
eq(P.pick(net, { name: "NetSec_13", week: 7 }), null, "같은 주 PDF가 둘이고 이름 단서가 없으면 고르지 않는다");
eq(P.pick(net, { name: "NetSec 해시함수 정리", week: 7 }), "Chapter 8. 해시함수", "이름 단서가 있으면 같은 주 둘 중에서도 고른다 (Chapter 같은 흔한 말은 단서가 아니다)");
// 경영정보시스템: 「4주차」가 이름에 있는 영상과 「4주차 학습자료」
const mis = [{ name: "3주차 학습자료(업데이트)", week: 3 }, { name: "4주차 학습자료", week: 4 }, { name: "5주차 학습자료", week: 5 }];
eq(P.pick(mis, { name: "경영정보시스템 2026-2학기 4주차 비즈니스모델(1)", week: 4 }), "4주차 학습자료", "주차 이름이 같은 PDF");
// 「주차」·week·ch 같은 단위 낱말은 이름 단서가 아니다 (12/09 점검: 다른 주차의 「10주차 강의자료」가 같은 주차의 「ch11」을 이겼다)
eq(P.pick([{ name: "ch11", week: 11 }, { name: "10주차 강의자료", week: 10 }], { name: "11주차(1) 리스 회계", week: 11 }), "ch11", "「주차」만 겹치는 다른 주차 PDF에 지지 않는다");
eq(P.pick([{ name: "intro", week: 3 }, { name: "week4_dp", week: 4 }], { name: "Week 3 Sorting", week: 3 }), "intro", "「week」만 겹치는 다른 주차 PDF에 지지 않는다");
eq(P.pick([{ name: "11주차 과제 안내", week: 11 }, { name: "ch18_lease", week: 11 }], { name: "11주차(1) 18장 리스", week: 11 }), null, "같은 주 둘 중 「주차」만 겹치는 것을 고르지 않는다");

if (failed) { console.log(`${failed}개 실패`); process.exit(1); }
console.log("pairing ok");
