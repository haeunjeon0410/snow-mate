// 단원 정리와 확인 문제를 북마크할 때 같이 저장하는 내용 (글자만). 질문창(tools.js)과 학습 기록(mylog.js)이 같이 쓴다.
(() => {
  const plain = (s) => String(s || "").replace(/\*\*/g, "");
  // 요약의 항목을 챕터별로 묶는다
  function groupPoints(d, chapters) {
    const groups = [], starts = (chapters || []).slice().sort((a, b) => a.t - b.t);
    (d.points || []).forEach((p) => {
      let k = -1; starts.forEach((c, i) => { if (c.t <= p.t + 1) k = i; });
      const key = k < 0 ? -1 : k;
      let g = groups.find((x) => x.k === key);
      if (!g) { g = { k: key, c: key < 0 ? null : starts[key], items: [] }; groups.push(g); }
      g.items.push(p);
    });
    return groups.sort((a, b) => a.k - b.k);
  }
  function summaryDetail(d, chapters) {
    if (!d) return null;
    return {
      gist: plain(d.headline),
      sections: groupPoints(d, chapters).map((g) => ({ h: g.c ? g.c.title : "", items: g.items.map((p) => plain(p.text)) })),
      terms: (d.terms || []).map((t) => `${t.ko}${t.en ? ` (${t.en})` : ""} ${t.def || ""}`.trim()),
      hints: (d.emphasis || []).map((e) => plain(e.label)),
    };
  }
  const quizDetail = (it) => ({ choices: it.choices.map(String), answer: it.answer, notes: (it.notes || []).map((x) => String(x || "").replace(/^[OX]\.\s*/, "")), why: it.why ? String(it.why) : "" });
  window.SnowmateDetail = { groupPoints, summaryDetail, quizDetail };
})();
