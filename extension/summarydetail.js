// 단원 정리를 북마크할 때 같이 저장하는 내용 (글자만). 질문창(tools.js)과 학습 기록(mylog.js)이 같이 쓴다.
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
      // 줄 앞 표시로 필기노트의 층을 담는다 (글자만 저장): 「## 」 개념 소제목, 「예) 」 예시, 「★ 」 교수님 강조 (피드백 7차)
      // 11/28: 챕터 시각(t)과 핵심 용어 표시(**)도 남긴다 (학습 기록의 챕터 카드와 형광펜). 예전 북마크는 둘 다 없어도 그대로 읽힌다
      sections: groupPoints(d, chapters).map((g) => ({ h: g.c ? g.c.title : "", t: g.c ? g.c.t : null, items: g.items.map((p) => (p.star ? "★ " : "") + (p.lv === 0 ? "## " : p.ex ? "예) " : "") + String(p.text || "")) })),
      terms: (d.terms || []).map((t) => ({ ko: t.ko || "", en: t.en || "", def: t.def || "" })),          // 학습 기록의 용어 카드가 이름·영어·뜻을 나눠 그린다 (11/28)
    };
  }
  window.SnowmateDetail = { groupPoints, summaryDetail };
})();
