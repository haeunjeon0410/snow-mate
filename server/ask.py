"""질문 하나를 처리한다: 시점 근처 맥락 검색 → 근거가 있으면 답변, 없으면 교수자에게 보낼 질문 초안."""
import logging
import os
import queue
import re
import threading
import time
from collections import OrderedDict

import numpy as np

from . import config, corpus, gateway, mathtext, privacy, professor, review, slides, trace, verify
from . import route as route_mod
from .retrieve import retrieve

SYSTEM = (
    "너는 대학 강의 조교다. 아래 [근거]에 있는 내용만 근거로 학생의 질문에 한국어로 답한다.\n"
    "- 근거로 쓴 발췌의 번호를 문장 끝에 [S1]처럼 표시한다.\n"
    "- 근거가 질문에 전혀 답하지 못하면 다른 말은 덧붙이지 말고 '강의에서 확인되지 않았어요' 한 문장만 쓴다 (비슷한 다른 내용을 대신 설명하지 않는다).\n"
    "- 질문의 일부에만 답할 수 있으면 답할 수 있는 부분만 쓰고, 근거에 없는 내용은 지어내지 않는다.\n"
    "- 근거는 교수님 설명(영상)과 강의자료(교재 쪽) 두 종류다. 강의자료에 질문의 답이 되는 쪽이 있으면 반드시 그 쪽을 하나 이상 인용하고(교수님 설명만 인용하지 않는다), 교수님 설명이 같은 내용을 보충하면 함께 인용한다. 정의·수식·표는 강의자료의 쪽을 먼저 든다.\n"
    "- 분량에 상한은 없다. 학생이 이해하는 데 필요한 만큼 쓴다: 쉬운 내용은 짧게, 어렵거나 여러 단계인 내용은 길어져도 된다. 같은 말을 되풀이하거나 군더더기로 늘리지는 않는다.\n"
    "- '어떻게 만드나·구현·푸는 방법·과정'을 묻는 질문은 한두 문장으로 요지를 먼저 말하고, 이어서 먼저·다음으로·마지막으로처럼 순서대로 단계를 풀어 쓰고, 각 단계가 왜 필요한지와 근거에 나온 작은 예(값을 넣어 본 계산, 의사코드, 점화식)를 곁들여 충분히 설명한다. 정의 한 줄이나 식 하나만 던지고 끝내지 않는다.\n"
    "- 근거 중 「교수님 Q&A 답변」은 그 답이 쓰인 날짜 기준이다. 일정·'다음 주'·'오늘' 같은 시점 표현이 있으면 날짜를 함께 밝히고(예: '10/27 교수님 답변에 따르면'), 이미 지났을 수 있다고 덧붙인다.\n"
    "- 식·코드·의사코드는 근거에 나온 것만 쓰고, 줄을 바꿔 한 줄씩 보여 준다.\n"
    "- 마크다운 서식(**, #, 목록 기호, 코드 블록)은 쓰지 않고 평범한 글로만 쓴다."
)


# 강좌 홈 질문 (spec 14, ADR-0046): 근거에 공지사항과 강의계획서가 더해진다. 날짜·시간·장소·비율은 틀리면 피해가 커서 옮겨 적기만 하게 한다.
# 오늘 날짜를 함께 주고 이미 지난 시험·마감은 답에서 뺀다: 「시험 범위」를 물으면 끝난 중간고사 범위까지 같이 나왔다(하은 님 11/25, F108).
COURSE_SYSTEM = SYSTEM + (
    "\n- 근거에는 「공지사항」과 「강의계획서」도 있다. 첫 주의 강의 소개 자료(「강의소개」 같은 이름의 슬라이드)도 수업 운영 안내다. 시험·과제·평가·출석·일정 같은 수업 운영 질문은 이 셋을 모두 보고 답하고, 공지사항을 근거로 쓸 때는 작성일을 함께 밝힌다(예: '10/14 공지에 따르면').\n"
    # 강의계획서는 학기 초에 쓴 「계획」이라 학기 중에 바뀐다: 공지·강의자료와 다르면 그쪽을 믿는다(하은 님 11/28)
    "- 강의계획서는 학기 초에 쓴 계획이라 학기 중에 바뀔 수 있다. 공지나 강의자료(강의 소개 자료 포함)가 강의계획서와 다르면 강의계획서가 아니라 공지·강의자료를 따르고, 바뀌었다는 것을 밝힌다(예: '강의계획서에는 ○○였지만 10/14 공지로 △△로 바뀌었어요'). 공지끼리, 또는 공지와 강의자료가 서로 다르면 가장 최근 것(공지는 작성일, 강의자료는 주차)을 따른다.\n"
    "- 같은 운영 규정이 강의계획서·공지·강의 소개 자료에 똑같이 있으면 공지(없으면 강의계획서)를 인용하고, 강의 소개 자료에 더 자세한 기준(감점 점수, 결석 횟수, 제출 방법)이 있으면 그 쪽도 함께 인용해 자세한 기준으로 답한다. 한 곳에 없다고 '확인되지 않았어요'라고 하지 않는다.\n"
    "- [오늘]보다 앞선 날의 시험·과제 마감·휴강·보강은 이미 지난 일이다. 학생이 지난 일정을 직접 묻지 않으면 답에 넣지 않고 앞으로 남은 것만 답한다(예: 중간고사가 지났으면 「시험 범위」에는 기말고사 범위만). 근거에 남은 일정이 없으면 그렇다고 말한다.\n"
    "- 날짜, 요일, 시간, 장소, 비율, 점수는 근거에 적힌 그대로 옮긴다. 남은 기간(며칠 남았는지)을 계산하거나 적히지 않은 값을 짐작하지 않는다."
    # 강좌 홈에서는 영상을 보던 맥락이 없어 한 줄 답이 성의 없어 보인다(하은 님 11/25): 개념 질문은 답 + 이유를 풀어 쓰게 하고, 사실 질문은 짧게 둔다
    "\n- 개념이나 원리, 방법을 묻는 질문은 한두 문장으로 끝내지 않는다. 첫 문장에서 답을 말하고, 이어서 근거에 나온 이유·과정·식·예로 왜 그런지를 3~5문장으로 풀어 설명한다. 강의에서 든 예나 비교가 근거에 있으면 하나 든다. 근거에 없는 내용으로 늘리지는 않는다.\n"
    "- 일정·장소·비율처럼 사실 하나를 묻는 질문은 그 사실만 짧게 답한다."
    # 학생은 「나 ㅠㅠ 오늘 지각했는데 몇 점 깎여?」처럼 묻는다(하은 님 11/26): 사연 속의 실제 질문을 찾아 답하고, 딱 맞는 규정이 없어도 가까운 규정은 알려 준다(F111)
    "\n- 학생이 편한 말투나 자기 사정(예: '지각했는데', '중간 망했는데')으로 물어도 그 안의 실제 질문(지각 감점 기준, 성적 반영 비율)을 찾아 답한다. 말투는 친근하게 하되 내용은 근거대로 쓴다.\n"
    "- 수업 운영 질문에 딱 맞는 규정이 근거에 없으면 '확인되지 않았어요'로 끝내지 말고, 근거에 있는 가장 가까운 규정(예: 출석 반영 비율, 결석 기준)을 알려 준 뒤 정확한 내용은 교수님께 확인하라고 한 문장 덧붙인다. 근거에 관련 규정이 하나도 없을 때만 '확인되지 않았어요'라고 쓴다.\n"
    "- 규정에 적힌 값을 풀어 말하는 것은 답이다: 기한 내 10점, 기한 후 5점이면 '늦게 내면 5점을 덜 받는다'고 답한다. 학생 본인의 최종 성적이나 학점은 예측하지 않는다."
)
K_COURSE_SPEECH, K_COURSE_SLIDE, K_COURSE_DOC = 3, 5, 6          # 강좌 홈 질문의 근거 수: 교수님 설명, 강의자료 쪽(영상 질문의 K_SLIDE와 같다), 공지·강의계획서 조각
K_SUPPLEMENT = 2                   # 질문 하나에 더하는 보충 자료 항목 수 (보충 자료는 강의 하나에 3~5항목이라 둘이면 충분하다)
# 강의 자료와 공지·강의계획서 가운데 질문과 더 닮은 쪽을 근거로 하고, 다른 쪽은 그 최고 점수가 이 차이 안으로 따라올 때만 함께 넣는다.
# 점수 자체로는 가를 수 없었다(내용 질문과 공지 0.49~0.62, 운영 질문과 공지 0.49~0.63). 차이(공지 최고 − 강의 최고)는 내용 질문 7개가 −0.21~−0.09, 운영 질문 9개가 −0.01~+0.12로 갈렸다(F107, 한 강좌·소표본).
# 무관한 공지가 섞이면 답 모델이 내용 질문에 「확인되지 않았어요」라고 답하는 일이 있었다(12번 중 1번).
COURSE_SIDE_MARGIN = float(os.environ.get("COURSE_SIDE_MARGIN", "0.05"))
# 첫 주의 강의 소개 자료는 강의 내용이 아니라 수업 운영 안내다: 과제 감점·결석 기준이 강의계획서보다 자세히 적혀 있는데, 강의 쪽에 섞여 있어 운영 질문에서 통째로 빠졌다(하은 님 11/28).
# 이 자료의 쪽은 공지·강의계획서와 같은 쪽에 넣어 함께 견준다.
INTRO_TITLE = re.compile(r"강의\s*소개|오리엔테이션|course[\s_-]*intro", re.I)
K_COURSE_INTRO = 2

INSUFFICIENT = "강의에서 이 질문의 근거를 찾지 못했어요. 교수님께 질문을 보내 볼까요?"
NOT_FOUND = "확인되지 않았"
FOLLOWUP_EMPTY = "이 근거에는 이보다 더 설명할 내용이 없어요."
OUTSIDE_LABEL = "강의 밖 보충 설명이에요."
OUTSIDE_NOTE = ("\n\n[강의 밖 보충] 위 [근거]에는 더 깊게 풀어 쓸 내용이 없다. 그래도 학생이 더 깊이 이해하도록 이 주제의 일반적인 설명(왜 그렇게 되는지, 간단한 예, 헷갈리기 쉬운 점)을 5~8문장으로 쓴다. "
                "첫 문장은 정확히 '강의 밖 보충 설명이에요.'로 시작한다. 확실하지 않은 내용은 쓰지 않고, 숫자와 영어 용어를 새로 만들지 않고, [S번호]는 달지 않는다.")
OUTSIDE_LEAD = "강의 범위 밖 내용이에요."      # 강의 밖 새 질문의 답 첫 문장 (서버가 붙인다. 질문창은 이 문장을 머리줄로 보인다)
OUTSIDE_NEW_SYSTEM = ("너는 대학 강좌 「{course}」의 조교다. 학생의 질문은 이 강좌의 주제이지만 강의 영상과 강의자료에는 나오지 않는다. "
                      "이 과목의 일반적인 지식으로, 처음 배우는 학생 눈높이에 맞춰 3~6문장으로 설명한다.\n"
                      "- 강의에 없다는 말이나 인사 없이 바로 설명부터 쓴다(그 안내 문장은 따로 붙는다).\n"
                      "- 확실하지 않은 내용은 쓰지 않는다. 숫자, 연도, 영어 용어는 꼭 필요할 때만 쓴다(근거 자료가 없어 화면에서 빠질 수 있다).\n"
                      "- 이 과목과 관계없는 질문이거나 일반 지식으로 답할 수 없으면 다른 말 없이 '강의에서 확인되지 않았어요' 한 문장만 쓴다.\n"
                      "- [S번호] 같은 인용 표시와 마크다운 서식(**, #, 목록 기호, 코드 블록)은 쓰지 않고 평범한 한국어 글로만 쓴다.")
OUTSIDE_MIN_CHARS = 30      # 라벨을 뺀 답이 이보다 짧으면(근거 밖 낱말 검사로 거의 다 빠짐) 내보내지 않고 Q&A로 안내한다
VAGUE_MAX_CHARS = 15        # 이보다 짧은 새 질문("더 자세히 말해줘")은 직전 질문과 이어서 찾는다

# 강의 근거로 다 답하지 못하는 질문은 강의 부분(근거 칩)과 강의 밖 부분(표시, 칩 없음)으로 나눠 답한다 (ADR-0066).
# 강의 근거가 있으면 강의 밖 설명의 길이 열리지 않아, 「일부만 답하고 확인되지 않았어요」가 같은 질문에 두 번 나오고 강의가 전제한 기초 개념은 한 줄 정의로 끝났다(하은 님 12/10 실제 대화 여섯 턴).
BEYOND_SYSTEM = (
    "너는 대학 강의 조교다. 학생의 질문에 한국어로 답한다. 답은 강의 부분과 강의 밖 부분으로 나뉜다.\n"
    "- 강의 부분: [근거]에 있는 내용으로 답하고 모든 문장 끝에 [S1]처럼 근거 번호를 단다. 근거에 없는 내용은 이 부분에 쓰지 않는다. 번호가 없는 문장은 강의 밖 부분으로 보인다.\n"
    "- 강의 밖 부분: 질문 가운데 [근거]로는 답할 수 없는 것을 이 과목의 일반적인 지식으로 답한다. 새 문단에서 정확히 '강의 범위 밖 내용이에요.'라는 문장으로 시작하고, 이 부분에는 [S번호]를 달지 않는다. 강의 부분과 한 문단에 섞지 않는다.\n"
    "- '강의 부분', '강의 밖 부분' 같은 이름은 글에 쓰지 않는다. 두 부분은 '강의 범위 밖 내용이에요.'라는 문장으로만 나눈다.\n"
    "- [근거]만으로 질문 전체에 답할 수 있으면 강의 부분만 쓴다. [근거]가 질문에 전혀 답하지 못하면 강의 밖 부분만 쓴다.\n"
    "- 근거에 없는 것을 '강의에서 확인되지 않았어요'로 끝내지 않고 강의 밖 부분에서 답한다. 다만 수업 운영(시험·과제·성적·출석·일정)과 확실하지 않은 내용은 일반 지식으로 답하지 않고 '강의에서 확인되지 않았어요' 한 문장으로 둔다.\n"
    "- [직전 대화]에서 이미 한 설명은 다시 쓰지 않고, 학생이 이번에 새로 물은 것에만 답한다.\n"
    "- 강의 밖 부분은 처음 배우는 학생 눈높이로 필요한 만큼 쓴다. 두 자리 이상의 숫자와 [근거]·질문에 없는 영어 낱말은 쓰지 않는다(화면에서 빠진다).\n"
    "- 식·코드는 줄을 바꿔 한 줄씩 보여 준다. 마크다운 서식(**, #, 목록 기호, 코드 블록)은 쓰지 않고 평범한 글로만 쓴다."
)
BEYOND_CUE = re.compile(r"일반적|상식|통상|교과서|강의\s*(밖|말고|외에)")          # 학생이 강의 밖의 답을 직접 청한다 (「일반적인 상식으로는?」). 「보통」「원래」는 일상 부사라 뺐다: 98문항 가운데 3개가 걸렸다
BASICS_CUE = re.compile(r"까먹|잊어\s*버|잊었|기억(이|도)?\s*(잘\s*)?(안|못)|(뭐|뭔지|무엇이?)\s*(였|더라)|처음\s*(들|보|봐)|배운\s*적(이|도)?\s*없|기초(부터|가)")      # 강의가 안다고 전제한 개념을 모른다고 한다
BASICS_NOTE = ("\n\n[요청] 학생이 이 개념을 잊었거나 배운 적이 없다고 한다. 강의는 이 개념을 이미 안다고 보고 넘어간다. 강의 밖 부분을 먼저 쓴다: 그 개념이 무엇인지 쉬운 말로, 왜 쓰는지, 일상의 작은 예 하나를 들어 4~7문장으로 설명한다. "
               "그 뒤 새 문단에서 '강의에서는'으로 시작해 이 강의의 이 대목과 어떻게 이어지는지를 근거로 한두 문장만 쓴다. 직전 대화에서 한 설명은 되풀이하지 않는다.")
BASICS_MODE_NOTE = ("\n학생은 이 개념을 잊었거나 배운 적이 없다고 했다. 개념 자체의 설명은 강의 밖 부분에 쓰고, 강의의 예(알고리즘, 식, 값)를 따라가는 설명은 새 문단에서 '강의에서는'으로 시작해 문장마다 근거 번호를 단다.")
# 일부만 답하고 강의에 없다고 덧붙인 답. 모델은 「확인되지 않았어요」를 돌려 말하기도 한다(「강의에서는 … 설명하지 않았어요」, 12/10 여섯 턴 4차). 98문항의 답에는 이 꼴이 없었다(0/98, 12/03 결과 파일)
NOT_COVERED = re.compile(r"확인되지 않았|(?:강의|자료|근거|교수님)[^.!?\n]{0,60}(?:설명|언급|정의|다루|나오|제시)[^.!?\n]{0,12}(?:않았|않아요|않습니다|않고|없어요|없습니다)")
NO_REPEAT = "이어지는 대화다. [직전 대화]에서 이미 한 설명은 다시 쓰지 않고, 학생이 이번에 새로 물은 것에만 답한다."

# 꼬리 질문 (spec 11.1). 직전 질문·답을 클라이언트가 보내 주고, 서버는 대화를 저장하지 않는다.
MODES = {
    "easier": "직전 답을 더 쉽게 다시 설명한다. 전문 용어는 일상의 말로 풀어 쓴다.",
    "example": "직전 답의 핵심을 이해하기 쉬운 예 하나로 설명한다. 근거에 예가 있으면 그것을 쓰고, 없으면 일상의 간단한 예를 들되 먼저 '강의 밖의 예시예요'라고 밝힌다.",
    "steps": "직전 답을 순서대로 한 단계씩 나누어 설명한다. '첫째, 둘째, ...'처럼 문장으로 쓴다.",
    "detail": "직전 답보다 분명히 더 깊게 설명한다. 직전 답에 없던 것을 채운다: 각 단계가 왜 그렇게 되는지, 근거에 나온 작은 예를 값을 넣어 따라가 보기, 헷갈리기 쉬운 점, 시간·비용 같은 장단점. 직전 답을 되풀이하지 않고, 필요한 만큼 충분히 쓴다. 근거에 없는 항목은 건너뛰고, 「~는 언급되지 않았다」처럼 없다는 말을 덧붙이지 않는다.",
    "prior": "이 내용을 이해하려면 먼저 알아야 할 앞 개념을 근거에서 1~3개 찾아 각각 한 문장으로 설명하고, 어떻게 이어지는지 말한다.",
}
# 화면을 가리키는 짧은 질문("이 페이지 이해가 안 돼", "지금 화면 설명해줘"): 질문에 내용이 없으므로 이 시점에 교수님이 하는 말로 무엇을 묻는지 정한다
DEICTIC = re.compile(r"(이|지금|현재|여기|해당)\s*(페이지|쪽|화면|부분|슬라이드|장면|구간|대목|설명|내용|표|그림|그래프|항목|(?:보충\s*)?자료)|(지금|방금)\s*(뭐|뭔|무슨|어디|하는|한|나온)|여기(가|는|서|를|에서)?\s*(뭐|뭔|무슨|이해|모르|어려)")
DEICTIC_MAX_CHARS = 30
FOCUS_BEFORE, FOCUS_AFTER, FOCUS_CHARS = 90.0, 45.0, 700
MODE_RULES = "같은 규칙(근거 안의 내용만, 번호 표시, 마크다운 금지)을 지킨다."
REFIND = "refind"        # 모델 없이 이 내용이 나온 곳(쪽, 시점)만 다시 보여 준다
REFIND_MAX = 3
MAX_TURNS = 2
MAX_TURN_CHARS = 1500


_log = logging.getLogger("snowmate.ask")


class UnknownVideo(LookupError):
    """이 영상의 강의 맥락이 서버에 없다 (그 밖의 KeyError 같은 오류와 구별해 404로만 알린다)."""
_QVEC_MAX = 256
_qvec_cache: "OrderedDict[tuple, object]" = OrderedDict()        # 같은 질문의 벡터. 꼬리 질문(더 쉽게, 예시로, 다시 생성)은 같은 질문을 다시 보내므로 임베딩 호출(약 0.4초)을 아낀다
_qvec_lock = threading.Lock()                                      # 요청은 여러 스레드에서 온다: 꺼낸 사이에 다른 스레드가 버리면 KeyError가 났다


def _embed_question(question: str, embedder):
    if embedder is not None:                                   # 시험이나 평가가 넣은 임베더는 캐시하지 않는다
        return embedder([question])[0]
    key = (id(gateway.embed), question)                        # 임베딩 함수가 바뀌면(시험) 다른 칸을 쓴다
    with _qvec_lock:
        hit = _qvec_cache.get(key)
        if hit is not None:
            _qvec_cache.move_to_end(key)
            return hit
    vec = gateway.embed([question])[0]
    with _qvec_lock:
        _qvec_cache[key] = vec
        while len(_qvec_cache) > _QVEC_MAX:
            _qvec_cache.popitem(last=False)
    return vec


def warm(video_id: str, question: str) -> bool:
    """학생이 입력을 멈춘 사이에 질문 임베딩을 미리 만들어 둔다: 보내는 순간 같은 글이면 임베딩 0.86초(F76)를 건너뛴다. 아무것도 저장하지 않는다."""
    q = question.strip()
    if len(q) < 5 or len(q) > 500:
        return False
    try:
        course = corpus.course_of(video_id)
        if (not corpus.course_known(course)) if course else corpus.load_video(video_id) is None:
            return False
        _embed_question(q, None)
        return True
    except gateway.GatewayError:
        return False


def fmt(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 60}:{sec % 60:02d}"


def label(h: dict) -> str:
    if h["kind"] == "supplement":                                # 교수자가 올린 보충 자료: 강의안·교수님 설명과 늘 구분되는 이름 (ADR-0047)
        return f"{h['week']}주차 보충 자료" if h.get("week") is not None else "보충 자료"
    if h["kind"] == "qa":
        return "교수님 답변"
    if h["kind"] == "syllabus":
        return "강의계획서"
    if h["kind"] == "notice":                                    # 「공지 10/14」: 언제 쓴 공지인지가 칩에서 바로 보인다
        m = re.match(r"\d{4}-(\d{2})-(\d{2})$", h.get("day") or "")
        return f"공지 {m.group(1)}/{m.group(2)}" if m else "공지"
    base = f"{h['page']}쪽" if h["kind"] == "slide" else fmt(h["start"])
    return f"{h['week']}주차 {base}" if h.get("week") is not None else base


def _focus(chunks, t: float) -> str:
    """지금 시점(t) 앞 90초~뒤 45초에 교수님이 한 말. 없으면 가장 가까운 말 하나."""
    sp = [c for c in chunks if c["kind"] == "speech"]
    near = [c for c in sp if c["end"] >= t - FOCUS_BEFORE and c["start"] <= t + FOCUS_AFTER]
    if not near and sp:
        near = [min(sp, key=lambda c: min(abs(c["start"] - t), abs(c["end"] - t)))]
    return " ".join(c["text"] for c in sorted(near, key=lambda c: c["start"]))[:FOCUS_CHARS]


_END = re.compile(r"[.!?。](?!\d)|\n")          # 「3.5」의 점은 문장 끝이 아니다


def norm_cites(text: str) -> str:
    """「[S1, S3]」「[S1-S3]」「[S1,S2,S4]」 같은 인용 표기를 「[S1][S3]」 꼴로 (칩이 생기고 화면에 표시가 글자로 남지 않게)."""
    def one(m):
        out = []
        for part in re.split(r"\s*,\s*", m.group(1)):
            r = re.fullmatch(r"S?(\d+)\s*[-–~]\s*S?(\d+)", part)
            if r and 0 < int(r.group(2)) - int(r.group(1)) < 10:
                out += [f"[S{n}]" for n in range(int(r.group(1)), int(r.group(2)) + 1)]
            elif re.fullmatch(r"S?\d+", part):
                out.append(f"[S{part.lstrip('S')}]")
            else:
                return m.group(0)
        return "".join(out)
    return re.sub(r"\[(S\d+(?:\s*[,\-–~]\s*S?\d+)+)\]", one, text)


def cut_incomplete(text: str) -> str:
    """max_tokens에서 끊긴 답의 마지막 덜 끝난 문장을 버린다 (마지막 문장 끝 표시까지만 남긴다). 문장 끝이 하나도 없으면 그대로 둔다."""
    body = re.sub(r"(?:\s*\[S\d+\])+\s*$", "", text.rstrip())          # 끝의 인용 표시는 문장 끝 판단에서 뺀다
    if not body or body[-1] in ".!?。":
        return text
    ends = [m.end() for m in _END.finditer(body) if not re.search(r"(?:^|\s)\d{1,2}\.$", body[:m.end()])]      # 「2.」 같은 목록 번호의 점은 문장 끝이 아니다 (끊긴 답 끝에 번호만 남았다)
    if not ends:
        return text
    cut = body[:ends[-1]].rstrip()
    tail = re.match(r"(?:\s*\[S\d+\])+", body[ends[-1]:])          # 마지막 문장 뒤에 붙은 인용 표시는 남긴다 (칩이 사라지지 않게)
    if cut and tail:
        cut += tail.group(0)
    return cut if cut else text


def draft_question(question: str, t: float) -> str:
    return f"교수님, 강의 {fmt(t)} 부근을 듣다가 질문이 생겼습니다.\n{question}"


def ask(video_id: str, t: float, question: str, *, embedder=None, llm=None, guard=None, db_path=None,
        mode=None, history=(), judge=None, regen=False, thread=None, prev=None) -> dict:
    """regen: 「다시 생성」으로 같은 질문을 다시 받는다. 질문 기록과 판정에는 다시 넣지 않는다 (교수자 화면의 질문 수가 부풀지 않게)."""
    root = trace.start("question", input=privacy.mask_local(question), video_id=video_id, t=t, mode=mode or "new", stream=False)
    try:
        with trace.child(root, "answer"):
            result, best = _answer(video_id, t, question, embedder, llm, db_path, mode, history, judge or llm, regen)
        _trace_result(root, result, best)
        line, attached = thread_of(question, mode, regen, thread, prev, history)
        if line:
            result = {**result, "thread": line}
        with trace.child(root, "record"):
            _record_turn(video_id, t, question, result, best, guard, db_path, embedder, judge, mode, regen, line, attached, prev, history)
        return result
    finally:
        trace.end(root)


def _trace_result(span, result: dict, best) -> None:
    """질문 단계에 결과를 남긴다: 갈래, 근거 없음 여부, 가장 닮은 근거 점수, 인용한 근거 수, 최종 답."""
    if span is None:
        return
    trace.set(span, route=result.get("route") or ("insufficient" if result.get("insufficient") else "answered"), insufficient=bool(result.get("insufficient")),
              best=round(float(best or 0), 3), sources=len(result.get("sources") or []), output=result.get("answer"))


def ask_stream(video_id: str, t: float, question: str, *, embedder=None, llm_stream=None, guard=None, db_path=None,
               mode=None, history=(), judge=None, regen=False, thread=None, prev=None):
    """답을 만드는 동안 ("delta", 글자 조각)을 내보내고, 마지막에 ("done", 결과)를 한 번 내보낸다.
    근거가 없으면 LLM을 부르지 않고 바로 done이다. 인용 확인과 '확인되지 않았어요' 거절 판단은 끝난 뒤에 하므로
    done의 결과가 화면의 최종 모습이다 (글자 조각은 그 전까지의 미리 보기)."""
    root = trace.start("question", input=privacy.mask_local(question), video_id=video_id, t=t, mode=mode or "new", stream=True)
    info: dict = {"trace_parent": trace.parent_of(root)}       # truncated: 모델이 max_tokens에서 답을 끊었는지 (gateway가 채운다). trace_parent: 흘려보내는 답 호출을 이 질문 아래에 붙인다
    own_stream = llm_stream is not None                      # 시험이 넣은 모델에는 미리 부르기를 하지 않는다 (호출 순서가 정해져 있다)
    llm_stream = llm_stream or (lambda m: gateway.chat_stream(m, info=info))
    ahead = None
    try:
        with trace.child(root, "prepare"):                    # 질문 임베딩, 근거 찾기, 갈래 판정 (안에서 yield하지 않는다)
            ready = {**_prepare(video_id, t, question, embedder, db_path, mode, history, judge), "regen": regen}
        attempts = 0
        ahead = None if own_stream else _ahead(video_id, question, ready, mode, judge, db_path, info)
        if "refusal" in ready:
            result, best = ready["refusal"], ready["best"]
        elif "professor" in ready:
            result, best = _professor_result(ready["professor"]), 1.0
        else:
            for attempt in range(MAX_CALLS + 1):                              # 다시 시도: 근거가 강한데 모델이 「확인되지 않았어요」만 쓴 경우의 다시 읽기, 이 영상에는 없고 다른 주차에 있을 때 그 자료로 다시 답하기 (마지막 시도는 다시 시도하지 않는다)
                attempts = attempt + 1
                truncated = False
                if "direct" in ready:
                    text = ready["direct"]
                elif ahead is not None and ahead.fits(ready):    # 미리 받아 둔 강의 밖 답을 그대로 이어서 보낸다
                    parts, spare, ahead = [], ahead, None
                    try:
                        for piece in spare.pieces():
                            parts.append(piece)
                            yield ("delta", piece)
                        truncated = spare.truncated()
                    except Exception:                             # 미리 부른 호출이 실패했거나 멈췄다: 차례로 부를 때처럼 새로 부른다 (학생에게 오류로 끝나던 것)
                        spare.cancel()
                        if parts:
                            yield ("reset", {})
                        parts = []
                        for piece in llm_stream(ready["messages"]):
                            parts.append(piece)
                            yield ("delta", piece)
                        truncated = bool(info.pop("truncated", False))
                    text = "".join(parts).strip()
                else:
                    parts = []
                    for piece in llm_stream(ready["messages"]):
                        parts.append(piece)
                        yield ("delta", piece)
                        if ahead is not None and attempt == 0 and sum(map(len, parts)) >= AHEAD_PEEK and NOT_FOUND not in "".join(parts):
                            ahead = ahead.cancel()                # 강의 근거로 답하기 시작했다: 미리 부른 강의 밖 답은 끊는다
                    text = "".join(parts).strip()
                    truncated = bool(info.pop("truncated", False))
                with trace.child(root, "check", "GUARDRAIL"):      # 근거 밖 낱말 빼기, 거절 판단, 다시 시도 여부, 판정할 답 고르기
                    result, best = _finish(text, ready, t, question, mode, history, truncated=truncated, allow_retry=attempt < MAX_CALLS - 1 + bool(ready.get("spare")))
                if not isinstance(result, tuple):
                    break
                ready = {**result[1], "regen": regen}
                yield ("reset", {})                               # 화면의 미리 보기 글을 지우고 다시 쓴다
        if ahead is not None:
            ahead.cancel()                                        # 쓰지 않았다 (무관 안내, 다른 주차 자료로 답함 등)
        trace.set(root, attempts=attempts)
        _trace_result(root, result, best)
        line, attached = thread_of(question, mode, regen, thread, prev, history)
        if line:
            result = {**result, "thread": line}
        yield ("done", result)                   # 학생이 보는 최종 답이 먼저다. 질문 기록(개인정보 가리기 호출 포함)은 그 뒤에 한다
        with trace.child(root, "record"):
            _record_turn(video_id, t, question, result, best, guard, db_path, embedder, judge, mode, regen, line, attached, prev, history)
    finally:
        if ahead is not None:
            ahead.cancel()                                        # 학생이 창을 닫았거나 도중에 실패했다: 미리 부른 답을 끝까지 받지 않는다
        trace.end(root)


AHEAD_PEEK = 40                                                    # 답의 앞 이만큼에 「확인되지 않았」이 없으면 강의 근거로 답하는 중으로 본다


class _Ahead:
    """근거가 애매한 질문(MIN_SIMILARITY 이상 ELSEWHERE_MIN_SIMILARITY 미만)의 강의 밖 답을 강의 근거 답과 함께 흘려 받아 둔다.
    그 구간에서 「확인되지 않았어요」 → 강의 밖 답으로 가는 질문은(실제 기록에서는 4건 중 1건, F121) 차례로 부르면 첫 답이 끝날 때까지 학생이 더 기다린다.
    쓰지 않게 되면(강의 근거로 답함, 무관, 다른 주차) 바로 끊는다: 입력 글과 끊기 전까지의 출력만 든다."""

    def __init__(self, messages, trace_parent):
        self.messages, self.info = messages, {"trace_parent": trace_parent}
        self.q, self.stop = queue.Queue(), threading.Event()
        threading.Thread(target=self._run, daemon=True, name="ahead").start()

    def _run(self):
        gen = gateway.chat_stream(self.messages, info=self.info)
        try:
            for piece in gen:
                if self.stop.is_set():
                    return
                self.q.put(("d", piece))
            self.q.put(("end", None))
        except Exception as e:                                    # 실패는 꺼낼 때 알린다 (ask_stream이 그때 새로 부른다)
            self.q.put(("err", e))
        finally:
            gen.close()

    def fits(self, ready) -> bool:
        return ready.get("outside") == "new" and ready.get("messages") == self.messages and not self.stop.is_set()

    def pieces(self):
        while True:
            kind, v = self.q.get(timeout=120)
            if kind == "d":
                yield v
            elif kind == "err":
                raise v
            else:
                return

    def truncated(self) -> bool:
        return bool(self.info.pop("truncated", False))

    def cancel(self):
        self.stop.set()
        return None


def _ahead(video_id, question, ready, mode, judge, db_path, info):
    """미리 부를 만한 질문이면 _Ahead, 아니면 None. 새 질문만, 이 영상의 근거로 읽히고(다른 주차 안내가 아닌) 근거가 애매한 구간, 다른 주차에 답할 자료가 없을 때만."""
    if os.environ.get("SNOWMATE_NO_AHEAD") or mode is not None or judge is not None:
        return None
    if "messages" not in ready or "direct" in ready or ready.get("outside") or ready.get("note") is not None or ready.get("course"):
        return None
    if not (config.MIN_SIMILARITY <= ready.get("best", 0) < config.ELSEWHERE_MIN_SIMILARITY):
        return None
    meta = corpus.get_meta(video_id, db_path)
    if not meta["course"] or corpus.course_of(video_id):
        return None
    if route_mod.peek_elsewhere(video_id, ready["ctx"][1], db_path=db_path):      # 다른 주차 자료로 답할 질문이다 (모델 호출 없음)
        return None
    routed = {"course_title": meta["course_title"] or ""}           # route()가 extension일 때 주는 것과 같다: _finish가 만드는 준비물과 글자까지 같아야 이어서 쓴다
    return _Ahead(_outside_new(question, routed, ready["ctx"], ready["best"])["messages"], info.get("trace_parent"))


def _record_turn(video_id, t, question, result, best, guard, db_path, embedder, judge, mode, regen, line, attached, prev=None, history=()) -> None:
    """질문 하나의 기록 (A-2, 11/26): 세는 단위는 대화 줄기다. 새 질문만 1건, 꼬리 질문 단추는 그 줄기에 「설명 더 원함」, 직접 친 이어 질문은 그 줄기에 「이어서 물음」.
    다시 생성과 그 밖의 꼬리 질문(쪽 다시 찾기 등)은 남기지 않는다. 강좌 홈 질문은 신호를 남기지 않는다."""
    if os.environ.get("SNOWMATE_NO_RECORD") or regen:
        return
    home = bool(corpus.course_of(video_id))
    try:
        if mode is not None:
            if mode in NEED_MODES and line and not home:
                corpus.add_signal(video_id, line, mode, db_path)
            return
        prev_q = (list(history)[-1].get("q") if history else None) if prev else None
        plain = result.get("route") not in ("unrelated", "vague") and not result.get("admin")          # 줄기에 붙일 수 있는 수업 내용 질문인가
        if not attached and prev_q and not home and plain:          # 말투 단서가 없으면 앞 질문과의 유사도로 한 번 더 (답은 이미 나갔다: 기록에만 쓴다)
            try:
                v = _embed_question(question, embedder).ravel(); u = _embed_question(prev_q, embedder).ravel()
                if float(v @ u) / max(float(np.linalg.norm(v) * np.linalg.norm(u)), 1e-9) >= FOLLOW_SIM:
                    attached, own, line = True, line, prev
            except Exception:
                _log.exception("이어 질문 유사도를 재지 못했어요")
        else:
            own = None
        if attached and not home and plain:
            masked = privacy.mask_question(question, guard)
            qid = corpus.add_followup(video_id, line, masked["text"], time.strftime("%Y-%m-%d"), db_path, own=own, confused=bool(CONFUSED.search(question)))
            if qid:
                _tag_supplement(qid, result, db_path)          # 이어 질문의 답이 보충 자료를 인용했으면 그 줄기가 관련 질문이다
                return
            if own:
                line = own                                     # 붙일 앞 질문이 기록에 없다: 질문창이 들고 있는 이 질문의 표로 새 질문을 남긴다 (12/09 점검: 앞 줄기의 표로 남아 뒤의 단추 신호가 버려졌다)
    except Exception:
        _log.exception("대화 줄기 기록에 실패했어요")
        return
    _record(video_id, t, question, result, best, guard, db_path, embedder, judge, line)


def _record(video_id, t, question, result, best, guard, db_path, embedder=None, judge=None, thread=None) -> None:
    """질문 기록은 답변을 막지 않는다. 마스킹을 거친 글만 저장한다 (spec 7). 평가 스크립트는 SNOWMATE_NO_RECORD=1로 끈다."""
    if os.environ.get("SNOWMATE_NO_RECORD"):
        return
    if result.get("route") in ("unrelated", "vague"):          # 강좌와 무관한 질문, 무엇을 묻는지 몰라 되물은 질문은 교수자 집계에 넣지 않는다 (교수자 화면에는 답한 질문과 확장 질문만 쌓인다)
        return
    if corpus.course_of(video_id):
        try:
            _record_home(video_id, question, result, best, guard, db_path, embedder, judge)
        except Exception:
            _log.exception("강좌 홈 질문 기록에 실패했어요")
        return
    if result.get("admin"):                          # 영상에서 물은 운영 질문: 강좌 홈의 운영 질문처럼 글 없이 개수만 강좌 자리에 남긴다 (강의 리포트에 넣지 않는다, 하은 님 11/25)
        try:
            course = corpus.get_meta(video_id, db_path)["course"]
            if course:
                corpus.log_question(corpus.COURSE_PREFIX + course, 0.0, None, "insufficient" if result["insufficient"] else "answered", best, time.strftime("%Y-%m-%d"), db_path)
        except Exception:
            _log.exception("운영 질문 기록에 실패했어요")
        return
    try:
        masked = privacy.mask_question(question, guard)
        outcome = "insufficient" if result["insufficient"] or result.get("outside") else "answered"        # insufficient = 강의 자료로는 답하지 못함 (강의 밖 보충 설명으로 답한 질문 포함). 교수자 화면의 「강의 밖 질문」
        qid = corpus.log_question(video_id, t, masked["text"], outcome, best, time.strftime("%Y-%m-%d"), db_path,
                                  thread=thread, signals={"confused": 1} if CONFUSED.search(question) else None)          # 「이해가 안 돼요」는 학생이 스스로 밝힌 「설명 더 원함」
        _tag_supplement(qid, result, db_path)
        if db_path is None and not os.environ.get("SNOWMATE_NO_WARM") and not corpus.course_of(video_id):      # 강좌 홈 질문은 영상의 교수자 화면에 들어가지 않으므로 미리 계산할 것이 없다
            from . import report as report_mod
            report_mod.warm_later(video_id)             # 교수자가 열기 전에 묶음·리포트를 미리 만들어 둔다
    except Exception:
        _log.exception("질문 기록에 실패했어요")          # 답변은 이미 나갔으므로 조용히 넘기되 원인은 서버 기록에 남긴다


def _tag_supplement(qid, result, db_path) -> None:
    """답이 보충 자료를 근거로 인용했다: 그 보충 자료의 관련 질문 (교수자 리포트의 분석 보기, 다음 보충 자료의 재료)."""
    sup = max((s for s in result.get("sources") or [] if s.get("kind") == "supplement"), key=lambda s: s.get("score", 0), default=None)
    if sup is not None:
        corpus.tag_supplement_question(qid, sup["sid"], sup.get("score", 0), db_path)


LECTURE_KINDS = ("slide", "speech", "supplement")


def _record_home(video_id, question, result, best, guard, db_path, embedder, judge) -> None:
    """강좌 홈 질문의 기록 (ADR-0046, 하은 님 11/25: 학사·시험 일정은 리포트에 넣지 않고 강의 관련만 넣는다).
    어느 쪽인지는 근거가 아니라 질문으로 가른다(「성적 평가 비율」은 강의 소개 슬라이드로 답했다, F108): 강좌 홈 갈래 판정(내용·운영·무관, 같은 질문은 기억)을 쓰고,
    이미 갈래가 정해진 답(운영이라 못 찾음, 강의 밖 보충 설명)은 다시 부르지 않는다.
    - 내용: 답이 인용한 강의 자료의 강의(영상)에 origin=home으로 붙인다. 근거 없이 강의 밖 설명으로 답했으면 질문과 가장 닮은 강의에 「강의 밖」(insufficient)으로.
    - 운영: 글 없이 개수만 course-<강좌> 자리에. 무관: 남기지 않는다. 판정이 실패하면 강의 자료를 인용했을 때만 내용으로 보고, 아니면 개수만."""
    if result.get("admin"):
        kind = "admin"
    elif result.get("outside"):
        kind = "content"
    else:                                             # 기다림은 답할 때와 같은 상한(KIND_WAIT_SEC): 판정이 느리면 아래의 「판정 실패」 규칙으로 바로 남기고, 판정은 뒤에서 끝나 다음 같은 질문에 쓴다. 예전에는 게이트웨이 호출 한도(시도마다 90초)까지 기록이 미뤄졌다
        kind = route_mod._kind(corpus.get_meta(video_id, db_path), question, judge, config.KIND_WAIT_SEC)
        if kind == "vague":                           # 막연하다고 봤지만 강좌 자료로 답했다: 내용 질문으로 남긴다
            kind = "content"
    if kind == "unrelated":
        return
    outcome = "insufficient" if result["insufficient"] or result.get("outside") else "answered"
    day = time.strftime("%Y-%m-%d")
    target, at = None, 0.0
    if kind != "admin":
        cited = sorted((s for s in result.get("sources") or [] if s.get("kind") in LECTURE_KINDS and s.get("video_id")), key=lambda s: -float(s.get("score") or 0))      # 가장 닮은 근거의 강의에 (인용 순서는 주차 순이라 앞 주차로 쏠렸다)
        if kind is None:
            kind = "content" if cited else "admin"                  # 판정이 실패하면: 강의 자료를 인용했으면 내용, 아니면 개수만 (글 없이 강의에 붙던 것)
        for s in cited:
            target = corpus.lecture_for(s["video_id"], db_path)
            if target:
                at = float(s.get("start") or 0.0) if s["kind"] == "speech" else 0.0
                break
        if target is None and kind == "content" and not cited:          # 강의 밖 설명(근거 칩 없음): 질문과 가장 닮은 강의에. 강의 자료를 인용했는데 그 주차에 강의가 없으면 엉뚱한 강의에 붙이지 않는다
            target = _closest_lecture(corpus.course_of(video_id), question, embedder, db_path)
    masked = privacy.mask_question(question, guard) if kind == "content" else {"text": None}
    if target is None:
        corpus.log_question(video_id, 0.0, masked["text"], outcome, best, day, db_path, origin="home")          # 운영 질문은 글 없이 개수만. 붙일 강의가 없는 내용 질문은 강좌 자리에(교수자 화면에는 보이지 않는다)
        return
    qid = corpus.log_question(target, at, masked["text"], outcome, best, day, db_path, origin="home")
    sup = max((s for s in result.get("sources") or [] if s.get("kind") == "supplement"), key=lambda s: s.get("score", 0), default=None)
    if sup is not None and sup.get("sid"):
        corpus.tag_supplement_question(qid, sup["sid"], sup.get("score", 0), db_path)
    if db_path is None and not os.environ.get("SNOWMATE_NO_WARM"):
        from . import report as report_mod
        report_mod.warm_later(target)


def _closest_lecture(course, question, embedder, db_path) -> str | None:
    loaded = corpus.load_course_all(course, db_path) if course else None
    if loaded is None:
        return None
    chunks, mat, owners = loaded
    sims = mat @ _embed_question(question, embedder)
    for i in np.argsort(-sims):
        target = corpus.lecture_for(str(owners[int(i)]), db_path)
        if target:
            return target
    return None


def _professor_result(hit: dict) -> dict:
    return {"insufficient": False, "answer": hit["answer"], "sources": [], "cited": False, "route": "professor", "professor": {"day": hit["day"], "source": hit.get("source", "board"), "url": hit.get("url")}}


def _to_board(out: dict, question: str) -> dict:
    """Q&A 게시판으로 이어지는 답(draft가 있는 것)을 만들 때 거친다: 학생이 「Q&A 게시판에 남겨 보세요」를 누르기 전에 글쓰기 화면에 채울 질문 문장을 미리 다듬기 시작한다
    (qna.prefetch, 누른 뒤에 다듬으면 그 화면이 약 1.7초 비어 있었다). 답을 다 받은 이 시점이 가장 이르다."""
    from . import qna
    qna.prefetch(question)
    return out


def _refusal(question, t, routed=None):
    """근거 없음. routed가 elsewhere/unrelated/vague면 안내만 하고 Q&A 초안은 주지 않는다 (spec 11.2c)."""
    kind = (routed or {}).get("route", "extension")
    if kind == "extension":
        if (routed or {}).get("admin"):                          # 운영 질문(시험·과제·일정)인데 공지사항·강의계획서에 없다: 일반 지식으로 답하지 않고 교수님께 묻는 길만 둔다
            return _to_board({"insufficient": True, "answer": routed["answer"], "draft": question, "sources": [], "route": "extension", "admin": True}, question)
        return _to_board({"insufficient": True, "answer": INSUFFICIENT, "draft": draft_question(question, t), "sources": [], "route": "extension"}, question)
    return {"insufficient": True, "answer": routed["answer"], "draft": None, "sources": [], "route": kind, "where": routed.get("where")}


def _history_text(history) -> str:
    turns = [(str(h["q"])[:MAX_TURN_CHARS], str(h["a"])[:MAX_TURN_CHARS]) for h in list(history)[-MAX_TURNS:]]
    return "".join(f"학생: {q}\n조교: {a}\n" for q, a in turns)


def _context_of(question, mode, history) -> str:
    """짧은 질문을 이어서 찾을 앞 질문. 새 질문이면 직전 대화의 질문, 꼬리 질문이면 그 답을 낳은 질문의 앞 질문(질문창은 꼬리 질문에 방금 답한 대화까지 보낸다).
    꼬리 질문을 맨 질문 「왜 그래요?」로만 다시 찾아 다른 근거·「근거 없음」이 되던 것."""
    if len(question) > VAGUE_MAX_CHARS or not history:
        return ""
    h = list(history)
    if mode is None:
        return h[-1]["q"]
    return h[-2]["q"] if len(h) >= 2 and h[-1]["q"] == question else ""


# 대화 줄기 (A-2, 11/26): 직접 친 글이 앞 질문의 이어 질문인지는 말투 단서로 먼저 가르고, 단서가 없으면 앞 질문과의 유사도(FOLLOW_SIM)로 가른다(F118).
# 처음 잰 48쌍에서는 유사도만으로 갈리지 않았다(평균 0.697 대 0.654, 새 질문 최대 0.782, F117). 말투 단서는 가상 대화 48쌍에서 이어 질문 정밀도 1.000, 재현율 0.552(F117, eval/thread_eval.py). 애매하면 새 질문이다
FOLLOW_CUE = re.compile(r"^(그럼|그러면|그러니까|그래서|그니까|아\s)|(맞죠|거죠|맞나요|맞아요|건가요|는\s*거예요|될까요|라는\s*거죠|란\s*거죠)\s*\??$|(이거|그거|거기|그건|이건)\b")
CONFUSED = re.compile(r"이해(가|를)?\s*(잘\s*)?(안|못)|모르겠|헷갈")
FOLLOW_SIM = config.FOLLOW_SIM            # 말투 단서가 없어도 앞 질문과 이만큼 닮았으면 이어 질문 (새 질문 최대 0.808·0.782, F118)
NEED_MODES = ("easier", "detail", "example", "steps")


def thread_of(question: str, mode, regen: bool, thread, prev, history) -> tuple:
    """(이 질문이 붙을 줄기, 이어 질문인가). 꼬리 질문 단추는 그 줄기, 직접 친 이어 질문은 앞 줄기, 그 밖에는 새 줄기."""
    if mode is not None or regen:
        return thread, False
    if prev and history and FOLLOW_CUE.search(question.strip()):
        return prev, True
    return thread, False


def _prepare_admin(video_id, t, question, embedder, db_path, mode, history, judge):
    """영상에서 물은 운영 질문(시험·과제·출석)의 준비물: 이 강의의 근거에는 답이 없다. 강좌 홈 질문과 같은 길로 강좌 전체 자료와 공지사항·강의계획서에서 찾고,
    없으면 일반 지식으로 답하지 않고 교수님께 묻는 길만 둔다 (ADR-0054, 예전에는 「이 강의와 관련 없는 질문」 안내를 받았다)."""
    course = corpus.get_meta(video_id, db_path)["course"]
    try:
        ready = _prepare_course(corpus.COURSE_PREFIX + course, question, embedder, db_path, mode, history, judge)
    except UnknownVideo:
        return {"refusal": _refusal(question, t, {"route": "extension"}), "best": 0.0}
    return {**ready, "admin_q": True}


def _prepare(video_id, t, question, embedder, db_path, mode=None, history=(), judge=None, screen=False):
    """검색해서 LLM에 보낼 메시지를 만든다. 근거가 없으면 {"refusal", "best"}, 모델이 필요 없으면 {"direct": 답}.
    screen=True: 갈래 판정이 「막연」이라고 한 질문(「이해가 안 돼요」)이다. 화면을 가리키는 질문처럼 이 시점의 교수님 설명으로 답한다 (ADR-0054)."""
    if mode is not None and mode != REFIND and mode not in MODES:
        raise ValueError(f"알 수 없는 꼬리 질문 방식: {mode}")
    if corpus.course_of(video_id):
        return _prepare_course(video_id, question, embedder, db_path, mode, history, judge)
    loaded = corpus.load_video(video_id, db_path)
    if loaded is None:
        raise UnknownVideo(video_id)
    chunks, mat = loaded
    search = question
    deictic = screen or (len(question) <= DEICTIC_MAX_CHARS and bool(DEICTIC.search(question)))
    focus = _focus(chunks, t) if deictic else ""
    if screen and not focus:                                                    # 이 강의에는 교수님 설명(대본)이 없다: 무엇이 궁금한지 되묻는다
        return {"refusal": _refusal(question, t, {"route": "vague", "answer": route_mod.VAGUE_ANSWER, "where": None}), "best": 0.0}
    if focus:                                                                   # "이 페이지 이해가 안 돼": 이 시점의 설명과 그에 맞는 강의자료 쪽으로 찾는다
        search = f"{focus} {question}"
    elif _context_of(question, mode, history):                                 # "더 자세히 말해줘" 같은 짧은 말은 직전 질문과 이어서 찾는다 (그 답의 꼬리 질문도)
        search = f"{_context_of(question, mode, history)} {question}"
    qvec = _embed_question(search, embedder)
    if mode is None and review.is_rejected(video_id, question, db_path, qvec if search == question else None):      # 교수자가 틀렸다고 한 질문(글이 같거나 같은 뜻의 표현)은 같은 답을 다시 쓰지 않는다. DB는 한 번만 본다
        return {"refusal": _refusal(question, t, {"route": "extension"}), "best": 0.0}
    if mode is None and search == question:                                    # 교수님이 같은 뜻의 질문에 적어 둔 답이 있으면 AI 대신 그 답을 보여 준다 (R19, 모델 호출 없음)
        hit = professor.lookup(video_id, qvec, db_path)
        if hit:
            return {"professor": hit, "best": 1.0}
    deep = mode == "detail" or bool(focus)                                       # 더 자세히와 화면 질문은 근거를 넉넉히 준다
    r = retrieve(chunks, mat, qvec, t, k_near=5, k_global=3, k_slide=config.K_SLIDE + 2) if deep else retrieve(chunks, mat, qvec, t)
    ctx = (video_id, qvec, db_path, judge)
    qa = professor.related(video_id, qvec, db_path) if search == question else []                  # 게시판에서 가져온 교수님 Q&A는 AI의 근거로 더한다
    meta = corpus.get_meta(video_id, db_path)
    sup = _supplement_hits(meta["course"], qvec, db_path, week=meta["week"], video_id=video_id)      # 교수자가 올린 보충 자료도 근거로 (「N주차 보충 자료」)
    if sup and sup[0]["score"] > r["best"]:
        r = {**r, "best": sup[0]["score"]}
    if r["best"] < config.MIN_SIMILARITY and not focus:
        if qa:                                                                                      # 강의 근거는 없지만 교수님이 비슷한 질문에 답하신 적이 있다: 그 답만으로 답한다
            return _build(qa, qa[0]["score"], ctx, t, question, mode, history, None)
        routed = route_mod.route(video_id, search, qvec, db_path=db_path, judge=judge)
        if routed["route"] == "vague":                                                              # 「이해가 안 돼요」: 지금 화면의 설명으로 답한다
            return _prepare(video_id, t, question, embedder, db_path, mode, history, judge, screen=True)
        if routed.get("admin"):                                                                     # 운영 질문: 공지사항·강의계획서에서 찾는다
            return _prepare_admin(video_id, t, question, embedder, db_path, mode, history, judge)
        if mode is None and routed["route"] == "extension" and "course_title" in routed:            # 강좌 주제인데 자료에 없다: 강의 밖이라고 밝히고 일반 지식으로 답한다 (Q&A 길은 남긴다)
            return _outside_new(search, routed, ctx, r["best"])                                      # 짧은 이어 묻기는 앞 질문과 함께 보낸다 (「왜 그래요?」만으로는 답할 수 없다)
        if routed["route"] != "elsewhere" or not routed["hits"]:
            return {"refusal": _refusal(question, t, routed), "best": r["best"]}
        return _build(routed["hits"], routed["where"]["score"], ctx, t, question, mode, history, (routed["note"], routed["where"]))      # 같은 강좌의 다른 주차 자료로 답한다
    if mode is None and judge is None and r["best"] < config.ELSEWHERE_MIN_SIMILARITY:
        route_mod.prefetch_kind(video_id, question, db_path=db_path)        # 근거가 약하다: 답 모델이 근거를 읽는 동안 갈래 판정을 미리 끝내 둔다(「확인되지 않았어요」면 곧 필요하다, F102). 강한 근거의 질문은 판정이 거의 필요 없어 부르지 않는다
    out = _build(r["hits"] + sup + qa, r["best"], ctx, t, question, mode, history, None, screen=bool(focus))
    if not focus:                                                               # 답 모델이 「확인되지 않았어요」라고 한 뒤 갈래가 막연·운영으로 나오면 그 길로 다시 준비한다 (_finish)
        out["again"] = {"vague": lambda: _prepare(video_id, t, question, embedder, db_path, mode, history, judge, screen=True),
                        "admin": lambda: _prepare_admin(video_id, t, question, embedder, db_path, mode, history, judge)}
    return _cued(out, question, search, mode, bool(focus))


def _supplement_hits(course, qvec, db_path, *, week=None, video_id=None, all_weeks=False) -> list[dict]:
    """교수자가 올린 보충 자료에서 질문과 닮은 항목 (SUPPLEMENT_MIN_SIMILARITY 이상, 많아야 K_SUPPLEMENT개, ADR-0047).
    영상 질문은 그 강의 주차까지 올린 것과 그 강의의 것만, 강좌 홈 질문(all_weeks)은 전부."""
    loaded = corpus.load_supplements(course, db_path) if course else None
    if loaded is None:
        return []
    chunks, mat = loaded
    if mat.shape[1] != qvec.shape[-1]:
        return []
    sims = mat @ qvec
    out, seen = [], set()
    for i in np.argsort(-sims):
        score = float(sims[i])
        if score < config.SUPPLEMENT_MIN_SIMILARITY or len(out) >= K_SUPPLEMENT:
            break
        c = chunks[int(i)]
        ok = all_weeks or c["video_id"] == video_id or (week is not None and c["week"] is not None and c["week"] <= week)
        if ok and (c["sid"], c["text"]) not in seen:
            seen.add((c["sid"], c["text"]))
            out.append({**c, "score": score})
    return out


def _course_hits(lecture, docs, qvec, sup=()) -> list[dict]:
    """강좌 홈 질문의 근거: 강좌 전체에서 질문과 가장 닮은 강의자료 쪽·교수님 설명, 그리고 공지사항·강의계획서 조각(MIN_SIMILARITY 이상).
    두 쪽 가운데 더 닮은 쪽이 근거이고, 다른 쪽은 최고 점수가 COURSE_SIDE_MARGIN 안으로 따라올 때만 함께 넣는다: 내용 질문에 무관한 공지(그 날짜)가,
    시험 일정 질문에 무관한 강의 쪽이 섞이지 않는다. 강의 소개 자료(INTRO_TITLE)의 쪽은 수업 운영 안내라 공지·강의계획서 쪽에 넣는다.
    순서: 공지(최근 글 먼저), 강의계획서, 강의 소개 자료(쪽), 강의자료(주차·쪽), 교수님 설명(주차·시점), 보충 자료(주차).
    sup: 올린 보충 자료에서 찾은 것. 강의 쪽에 넣어 함께 견준다(보충 자료는 강의 내용이다)."""
    found, picked, intro = [], [], []
    if docs is not None:
        chunks, mat = docs
        sims = mat @ qvec
        found = [{**chunks[int(i)], "score": float(sims[i])} for i in np.argsort(-sims)[:K_COURSE_DOC] if float(sims[i]) >= config.MIN_SIMILARITY]
    if lecture is not None:
        chunks, mat, _ = lecture
        sims = mat @ qvec
        kinds = np.array([c["kind"] if not (c["kind"] == "slide" and INTRO_TITLE.search(c.get("title") or "")) else "intro" for c in chunks])
        for kind, k in (("slide", K_COURSE_SLIDE), ("speech", K_COURSE_SPEECH), ("intro", K_COURSE_INTRO)):
            idx = np.where(kinds == kind)[0]
            got = [{**chunks[int(i)], "score": float(sims[i])} for i in idx[np.argsort(-sims[idx])][:k]]
            if kind == "intro":                                                    # 강의 소개 자료: 공지·강의계획서 쪽에서 견준다
                intro = [h for h in got if h["score"] >= config.MIN_SIMILARITY]
            else:
                picked += got
        picked.sort(key=lambda h: (h["kind"] != "slide", h["week"] if h["week"] is not None else 99, h["title"], h["page"] if h["kind"] == "slide" else h["start"]))
    picked += sorted(sup, key=lambda h: h["week"] if h["week"] is not None else 99)
    found += sorted(intro, key=lambda h: h["page"])
    doc_best = max((h["score"] for h in found), default=None)
    lec_best = max((h["score"] for h in picked), default=None)
    if doc_best is not None and lec_best is not None:
        if doc_best < lec_best - COURSE_SIDE_MARGIN:
            found = []
        elif lec_best < doc_best - COURSE_SIDE_MARGIN:
            picked = []
    notices = sorted((h for h in found if h["kind"] == "notice"), key=lambda h: h.get("day") or "", reverse=True)
    return notices + [h for h in found if h["kind"] != "notice"] + picked


def _prepare_course(video_id, question, embedder, db_path, mode, history, judge):
    """강좌 홈 질문의 준비물 (spec 14): 영상 시점이 없다. 강좌 전체 자료와 공지사항·강의계획서에서 근거를 찾고, 없으면 강좌 홈의 갈래(route._route_course)로 간다."""
    course = corpus.course_of(video_id)
    lecture, docs = corpus.load_course_all(course, db_path), corpus.load_course_docs(course, db_path)
    if lecture is None and docs is None:
        raise UnknownVideo(video_id)
    search = question
    if _context_of(question, mode, history):
        search = f"{_context_of(question, mode, history)} {question}"
    qvec = _embed_question(search, embedder)
    if mode is None and search == question:                                      # 교수님이 같은 뜻의 질문에 답해 두셨으면 그 답을 보여 준다 (영상 질문과 같다)
        hit = professor.lookup(video_id, qvec, db_path)
        if hit:
            return {"professor": hit, "best": 1.0}
    hits = _course_hits(lecture, docs, qvec, _supplement_hits(course, qvec, db_path, all_weeks=True))      # 보충 자료는 주차 이름표로 강의안·교수님 설명과 구분한다
    best = float(max((h["score"] for h in hits), default=0.0))
    ctx = (video_id, qvec, db_path, judge)
    qa = professor.related(video_id, qvec, db_path) if search == question else []
    if best < config.MIN_SIMILARITY:
        if qa:
            return {**_build(qa, qa[0]["score"], ctx, 0.0, question, mode, history, None, home=True), "course": True}
        routed = route_mod.route(video_id, search, qvec, db_path=db_path, judge=judge)
        if mode is None and routed["route"] == "extension" and "course_title" in routed:
            return _outside_new(question, routed, ctx, best)
        return {"refusal": _refusal(question, 0.0, routed), "best": best}
    return _cued({**_build(hits + qa, best, ctx, 0.0, question, mode, history, None, home=True), "course": True}, question, search, mode)


def _where(h):
    if h["kind"] == "supplement":
        return f"{label(h)} 「{h['title']}」"
    if h["kind"] == "qa":
        return f"교수님 Q&A 답변 {h['day']}"
    if h["kind"] == "syllabus":
        return "강의계획서"
    if h["kind"] == "notice":
        return f"공지사항 「{h['title']}」" + (f" {h['day']} 작성" if h.get("day") else "")
    at = ""
    if "week" in h:                                         # 다른 주차 자료
        at = f"{h['week']}주차 「{h['title']}」 " if h["week"] is not None else f"「{h['title']}」 "
    return at + (f"슬라이드 {h['page']}쪽" if h["kind"] == "slide" else f"교수님 설명 {fmt(h['start'])}~{fmt(h['end'])}")


def _today() -> str:
    """강좌 홈 질문에 주는 오늘 날짜(이 서버의 날짜). 지난 시험·마감을 가리는 데만 쓴다. 시험이 바꿔 끼운다."""
    return time.strftime("%Y-%m-%d")


def _build(hits, best, ctx, t, question, mode, history, note, screen=False, home=False):
    excerpt = "\n".join(f"[S{i}] ({_where(h)}) {h['text']}" for i, h in enumerate(hits, 1))
    if mode == REFIND:       # 질문과 가장 가까운 곳 3곳만 (5곳을 다 보여 주면 상관없는 쪽이 섞인다)
        top = sorted(hits, key=lambda h: -h["score"])[:REFIND_MAX]
        return {"hits": top, "best": best, "ctx": ctx, "note": note, "direct": "강의에서 이 내용이 나온 곳이에요. " + " ".join(f"[S{i}]" for i in range(1, len(top) + 1))}
    user = f"[근거]\n{excerpt}\n\n"
    if history:
        user += f"[직전 대화]\n{_history_text(history)}\n"
    user += f"[오늘] {_today()}\n[질문] (학생이 강좌 홈에서 질문함)\n{question}" if home else f"[질문] (학생이 강의 {fmt(t)} 부근에서 질문함)\n{question}"
    if screen:
        user += f"\n\n[요청] 학생이 지금 보고 있는 부분({fmt(t)} 부근)을 이해하지 못했다고 한다. 근거 중 이 시점 부근의 교수님 설명과 그에 맞는 강의자료 쪽을 중심으로, 지금 어떤 내용을 다루는지 먼저 한 문장으로 말하고, 핵심 개념을 처음 배우는 사람 눈높이로 순서대로 풀어 설명한다. 필요한 만큼 충분히 쓴다."
    if mode:
        user += f"\n\n[요청] {MODES[mode]} {MODE_RULES}"
    elif history:                                               # 직접 친 이어 질문: 앞 답을 처음부터 다시 요약하던 것(실제 대화 여섯 턴 중 네 턴, 12/10). 꼬리 질문 단추는 같은 내용을 다시 설명하는 것이라 뺀다
        user += f"\n\n[요청] {NO_REPEAT}"
    return {"hits": hits, "best": best, "ctx": ctx, "note": note, "messages": [{"role": "system", "content": COURSE_SYSTEM if home else SYSTEM}, {"role": "user", "content": user}]}


MAX_CALLS = 3          # 질문 하나에 답 모델을 부르는 횟수의 상한 (관련성 판정 제외). 이 강의를 다시 읽은 뒤 다른 주차로 간 길(spare)만 한 번 더 부른다
STRICT_NOTE = ("\n\n[다시 확인] 위 [근거]를 처음부터 다시 꼼꼼히 읽어라. 질문의 답이 되는 내용이 근거에 있으면 그 내용으로 답하고 [S번호]를 단다. "
               "질문에 깔린 전제가 근거와 다르면(학생이 강의 내용을 잘못 옮겼으면) 근거에는 어떻게 나와 있는지 먼저 바로잡아 주고, 근거에 있는 데까지만 답한다. "
               "근거에 정말 없을 때만 '강의에서 확인되지 않았어요'라고 쓴다.")


def _strict(ready):
    """같은 근거로 한 번 더: 모델이 근거를 놓치고 「확인되지 않았어요」만 쓴 경우를 위한 준비물 (원래 질문에 다시 읽으라는 말만 덧붙인다)."""
    msgs = [dict(m) for m in ready["messages"]]
    msgs[-1]["content"] += STRICT_NOTE
    return {**ready, "messages": msgs, "strict": True}


OUTSIDE_SYSTEM = ("너는 대학 강의 조교다. 학생이 방금 받은 답을 더 깊이 이해하도록 돕는다. [근거]에 더 풀어 쓸 내용이 없을 때를 위한 보충 설명이라서, 근거 안의 내용으로 한정하지 않고 이 주제의 일반적인 지식으로 설명한다. "
                  "다만 확실하지 않은 내용은 쓰지 않고, 앞선 답을 되풀이하지 않는다. 마크다운 서식(**, #, 목록 기호, 코드 블록)은 쓰지 않고 평범한 한국어 글로만 쓴다.")


def _outside(ready):
    """「더 자세히」인데 근거에 더 없을 때: 일반 지식으로 보충하되 강의 밖 설명이라고 먼저 밝히게 하는 준비물 (「예시로」가 강의 밖 예시를 밝히는 것과 같은 방식)."""
    msgs = [dict(m) for m in ready["messages"]]
    msgs[0]["content"] = OUTSIDE_SYSTEM                          # 기본 지시의 「근거 밖은 확인되지 않았어요」가 이 보충을 막으므로 이 호출에서는 바꾼다
    msgs[-1]["content"] += OUTSIDE_NOTE
    return {**ready, "messages": msgs, "outside": True}


def _beyond(ready, basics=False):
    """강의 부분과 강의 밖 부분으로 나눠 답하게 하는 준비물. 근거와 질문은 그대로 두고 지시만 바꾼다."""
    msgs = [dict(m) for m in ready["messages"]]
    msgs[0]["content"] = BEYOND_SYSTEM
    msgs[-1]["content"] = msgs[-1]["content"].replace(MODE_RULES, "강의 부분과 강의 밖 부분을 나누는 규칙은 그대로 지킨다.")      # 꼬리 질문 단추의 「근거 안의 내용만」은 이 답에 맞지 않는다
    if basics:                                                  # 단추(더 자세히 등)는 분량과 깊이를 그 단추의 요청대로 쓴다: 기초 설명을 같은 분량으로 되풀이했다 (12/10 여섯 턴 3차)
        msgs[-1]["content"] += BASICS_MODE_NOTE if MODE_RULES in ready["messages"][-1]["content"] else BASICS_NOTE
    return {**ready, "messages": msgs, "beyond": True}


def _content_topic(ready, question) -> bool:
    """이 강좌의 내용 질문인가 (갈래 판정, 같은 질문은 기억). 운영·막연·무관한 질문과 강좌를 모르는 영상의 질문은 일반 지식으로 잇지 않는다."""
    video_id, qvec, db_path, judge = ready["ctx"]
    routed = route_mod.route(video_id, question, qvec, db_path=db_path, judge=judge, found=None)
    return routed["route"] == "extension" and "course_title" in routed


def _cued(out, question, search, mode, focus=False):
    """학생이 강의 밖의 답을 직접 청했거나(「일반적으로는?」) 강의가 전제한 개념을 모른다고 하면(「다 까먹었어」) 처음부터 두 부분 답으로 준비한다."""
    if mode == REFIND or focus or "messages" not in out:          # 꼬리 질문 단추(더 쉽게·더 자세히·예시로)도 그 질문이 청한 틀 안에서 답한다: 「더 자세히」가 강의 요약으로 되돌아갔다(12/10 여섯 턴)
        return out
    basics = bool(BASICS_CUE.search(question))
    if not basics and not BEYOND_CUE.search(question):
        return out
    return _beyond(out, basics) if _content_topic(out, search) else out


_CITED = re.compile(r"\[S\d+\]")
_PART_OUT = re.compile(r"(?m)^[ \t]*\[?강의\s*(?:(부분)|밖\s*부분)\]?[ \t]*[:：]?[ \t]*")
_SENT_SEP = re.compile(r"((?<=[.!?])\s+|\n+)")


def _without(text, needle) -> str:
    """needle이 든 문장만 뺀 글 (문장 사이의 빈칸·줄바꿈은 그대로)."""
    parts = _SENT_SEP.split(text)
    return "".join(parts[i] + (parts[i + 1] if i + 1 < len(parts) else "") for i in range(0, len(parts), 2) if needle not in parts[i]).strip()


def _split_beyond(text, hits, question, history) -> tuple:
    """두 부분 답을 (강의 부분, 강의 밖 부분, 강의 밖 부분이 먼저인가)로. 강의 부분은 근거 번호로 정한다: 문단마다 근거 번호를 단 첫 문장(바로 앞의 「강의에서는」으로 시작한 문장 포함)부터 문단 끝까지가 강의 부분이고,
    그 앞의 글과 번호가 없는 문단은 강의 밖 부분이다. 모델이 안내 문장을 빠뜨리고 일반 설명을 강의 답처럼 섞어 쓴 답(12/10 여섯 턴 2차: 두 턴)도 이렇게 가른다. 쓸 만한 강의 밖 부분이 없으면 ""이고 글은 그대로 돌려준다."""
    text = _PART_OUT.sub(lambda m: "" if m.group(1) else f"{OUTSIDE_LEAD} ", text)      # 모델이 지시문의 이름(「강의 부분:」)을 글에 옮겨 적으면 지우고, 「강의 밖 부분:」은 안내 문장으로 본다
    plain = text.replace(OUTSIDE_LEAD, "\n")
    lecture, outside, first = [], [], None
    for para in re.split(r"\n+", plain):
        sents = [x for x in re.split(r"(?<=[.!?])\s+", para.strip()) if x]
        k = next((j for j, x in enumerate(sents) if _CITED.search(x) or x.startswith("강의에서")), None)
        if k is None or not any(_CITED.search(x) for x in sents[k:]):
            k = len(sents)
        if sents and first is None:
            first = k > 0
        if sents[:k]:
            outside.append(" ".join(sents[:k]))
        if sents[k:]:
            lecture.append(" ".join(sents[k:]))
    extra = _without("\n".join(outside), NOT_FOUND)
    extra = verify.trim(extra, hits, f"{question} {_history_text(history)}")[0].strip()      # 강의 밖 부분도 근거·질문·앞 대화에 없는 숫자·영문 낱말이 든 문장은 뺀다 (ADR-0029와 같은 규칙)
    if len(extra) < OUTSIDE_MIN_CHARS:                              # 「네.」 같은 짧은 머리말은 강의 밖 부분이 아니다
        return re.sub(r"\n{3,}", "\n\n", plain).strip(), "", False
    return _without("\n".join(lecture), NOT_FOUND), extra, bool(first)


def _outside_new(question, routed, ctx, best):
    """새 질문이 강좌 주제인데 강의 영상·자료에 없을 때의 준비물: 근거 없이 일반 지식으로 답하되 강의 밖이라고 먼저 밝힌다."""
    system = OUTSIDE_NEW_SYSTEM.format(course=routed.get("course_title") or "이 과목")
    return {"hits": [], "best": best, "ctx": ctx, "note": None, "outside": "new",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": f"[질문]\n{question}"}]}


def _outside_result(text, ready, t, question):
    """강의 밖 보충 설명을 최종 결과로. 모델이 답하지 않았거나 근거 밖 낱말 검사로 거의 다 빠지면 지금처럼 Q&A로 안내한다."""
    if NOT_FOUND in text:
        return _refusal(question, t, {"route": "extension"})
    text = re.sub(r"\s*\[S\d+\]", "", text).strip()
    for lead in (OUTSIDE_LEAD, OUTSIDE_LABEL):                   # 모델이 안내 문장을 스스로 쓰면 겹치지 않게 뺀다
        text = text.removeprefix(lead).strip()
    text, dropped = verify.trim(text, [], question)              # 근거가 없으므로 질문에 없는 숫자·영문 낱말이 든 문장은 모두 뺀다 (spec 5.6①과 같은 규칙)
    if len(text.strip()) < OUTSIDE_MIN_CHARS:
        return _refusal(question, t, {"route": "extension"})
    return _outside_out(text, ready, t, question, dropped)


def _outside_out(text, ready, t, question, dropped=()):
    text = f"{OUTSIDE_LEAD} {text}"                              # 강의 밖이라는 안내는 모델이 아니라 서버가 늘 같은 말로 붙인다
    out = _to_board({"insufficient": False, "answer": text, "sources": [], "cited": False, "route": "extension", "outside": True,
                     "draft": question if corpus.course_of(ready["ctx"][0]) else draft_question(question, t)}, question)
    if dropped:
        out["verified"] = {"dropped": dropped}
    return out


def _finish(text, ready, t, question, mode=None, history=(), truncated=False, allow_retry=True):
    """모델의 글을 최종 결과로. 「확인되지 않았어요」만 썼는데 근거가 강하면(ELSEWHERE_MIN_SIMILARITY 이상) 같은 근거로 한 번 더 읽게 하고("retry", 다시 읽기 준비물),
    이 영상의 근거로는 그렇게 답했는데 같은 강좌의 다른 주차에는 있으면 ("retry", 다른 주차 준비물)을 돌려준다. allow_retry=False면 다시 시도하지 않고 판정한다.
    truncated: 모델이 max_tokens에서 답을 끊었다 → 덜 끝난 마지막 문장은 버린다."""
    text = mathtext.plain(norm_cites(text or ""))              # 모델이 LaTeX 표기로 쓴 수식은 글자로 옮긴다: 질문창에 표기가 그대로 보이고, 표기의 명령(dots, leq)이 든 문장을 아래 검증이 뺐다 (ADR-0067)
    if not text.strip():
        text = NOT_FOUND                                       # 빈 답은 답이 아니다: 빈 말풍선에 꼬리 질문이 붙고 「답함」으로 기록되던 것
    if truncated:
        _log.warning("답이 max_tokens에서 끊겼어요 (덜 끝난 마지막 문장을 버려요)")
        text = cut_incomplete(text)
    if ready.get("outside") == "new":
        return _outside_result(text, ready, t, question), ready["best"]
    extra, first = "", False
    if ready.get("beyond"):                                    # 두 부분 답: 강의 부분은 아래에서 보통 답처럼 확인하고, 강의 밖 부분은 따로 붙인다
        text, extra, first = _split_beyond(text, ready["hits"], question, history)
        if not extra and "fallback" in ready:                  # 더 보탠 것이 없다: 먼저 받은 답을 그대로 쓴다
            out, best, hits0, dropped0 = ready["fallback"]
            _consider(out, ready, t, question, hits0, dropped0, mode)
            return out, best
        if not text.strip() and not extra:
            text = NOT_FOUND
    if ready.get("outside") and NOT_FOUND not in text and not text.startswith(OUTSIDE_LABEL):
        text = f"{OUTSIDE_LABEL} {text}"                        # 강의 밖 설명이라는 표시는 모델이 빠뜨려도 반드시 붙인다
    if ready.get("outside") and NOT_FOUND not in text:
        text = re.sub(r"\s*\[S\d+\]", "", text)                 # 강의 밖 보충 설명은 근거로 쓴 글이 아니다: 모델이 번호를 붙여도 칩을 달지 않는다 (12/09 점검)
    hits = ready["hits"]
    labels = " ".join(_where(h) for h in hits) + (f" {_today()}" if ready.get("course") else "")
    text, dropped = verify.trim(text, hits, f"{question} {labels}")            # 근거에 없는 숫자·영문 낱말이 든 문장은 뺀다 (AI 없이, T62). 서버가 근거에 붙인 이름표(쪽 번호·시점·작성일)는 근거로 친다: 「강의자료 12쪽에 따르면」 같은 문장이 빠져 답이 비거나 거절로 바뀌었다 (12/09 점검)
    if extra and not _CITED.search(text):                      # 강의 부분에 근거를 단 문장이 없다: 강의 밖 답으로만 내보낸다 (점선 말풍선, 근거 칩 없음)
        return _outside_out(extra, ready, t, question), ready["best"]
    if ready.get("outside") and len(text.replace(OUTSIDE_LABEL, "").strip()) < 30:      # 근거 밖 낱말 검증으로 문장이 거의 다 빠졌다: 라벨만 남은 답은 내보내지 않는다
        return {"insufficient": False, "answer": FOLLOWUP_EMPTY, "sources": [], "cited": False}, ready["best"]
    if dropped and not text.strip():                   # 남는 문장이 없으면 근거가 없는 것과 같다
        if mode in MODES:                                  # 꼬리 질문은 앞서 답을 받은 학생이다: 「근거 없음 + Q&A 단추」로 되돌리지 않고 더 보탤 말이 없다고만 한다 (아래의 거절 처리와 같게)
            return {"insufficient": False, "answer": FOLLOWUP_EMPTY, "sources": [], "cited": False}, ready["best"]
        return _refusal(question, t, {"route": "extension"}), ready["best"]
    cited = sorted({int(n) for n in re.findall(r"\[S(\d+)\]", text) if 1 <= int(n) <= len(hits)})
    bare = re.sub(r"\s*\[S\d+\]", "", text).strip()
    sentences = [x for x in re.split(r"(?<=[.!?])\s+|\n+", bare) if x.strip()]
    if NOT_FOUND in text and (not cited or len(sentences) <= 1):      # 근거 없다고 답하고 인용도 없거나, 답 전체가 그 한 문장뿐이면 거절과 같다 (일부만 답하고 덧붙인 경우는 답으로 둔다)
        if mode in MODES:                                  # 꼬리 질문(더 자세히 등): 같은 근거로 보탤 말이 없다는 뜻이다. 앞서 답을 받은 학생을 「근거 없음 + Q&A 단추」로 되돌리지 않는다
            if mode == "detail" and allow_retry and "messages" in ready and not ready.get("outside"):
                return ("retry", _outside(ready)), ready["best"]      # 「더 자세히」는 강의 밖 보충 설명으로 한 번 더 시도한다 (ADR-0028)
            return {"insufficient": False, "answer": FOLLOWUP_EMPTY, "sources": [], "cited": False}, ready["best"]
        video_id, qvec, db_path, judge = ready["ctx"]
        found = None if ready["note"] is not None or ready.get("course") else route_mod.peek_elsewhere(video_id, qvec, db_path=db_path)      # 모델 호출 없이 다른 주차 자료를 먼저 찾는다 (강좌 홈 질문은 이미 강좌 전체에서 찾았다)
        reread = allow_retry and "messages" in ready and not ready.get("strict") and ready["note"] is None and ready["best"] >= config.ELSEWHERE_MIN_SIMILARITY
        if found and found["hits"]:
            if reread and found["where"]["score"] - ready["best"] < config.ELSEWHERE_MARGIN:
                return ("retry", _strict(ready)), ready["best"]          # 이 강의의 근거도 그만큼 강하다: 조금 더 닮았다는 이유만으로 다른 주차로 넘어가지 않고 이 강의의 근거를 먼저 다시 읽힌다 (ADR-0062). 그래도 없다고 하면 다음 차례에 다른 주차로 간다
            if allow_retry:
                nxt = _build(found["hits"], found["where"]["score"], ready["ctx"], t, question, mode, history, (found["note"], found["where"]))
                return ("retry", {**nxt, "spare": bool(ready.get("strict"))}), ready["best"]      # 이 강의를 먼저 다시 읽고 온 길이면 호출 한 번을 더 허락한다: 다른 주차에도 없을 때 강의 밖 보충 설명에 닿게
            return _refusal(question, t, {"route": "extension"}), ready["best"]              # 마지막 시도라 더 부를 수 없다
        if reread:                                             # 다른 주차 자료로 이미 한 번 더 읽혔으면(note가 있다) 다시 읽기는 건너뛴다: 시도를 다 쓰면 강의 밖 보충 설명에 닿지 못한다
            return ("retry", _strict(ready)), ready["best"]              # 이 근거가 마지막 후보인데 강하다(질문과 매우 닮았다): 모델이 놓쳤을 수 있어 같은 근거를 한 번 더 읽힌다. 관련성 판정(모델 호출)보다 먼저 한다
        routed = route_mod.route(video_id, question, qvec, db_path=db_path, judge=judge, found=None)
        again = (ready.get("again") or {}).get("vague" if routed["route"] == "vague" else "admin" if routed.get("admin") else "")
        if again and allow_retry:                                # 막연한 질문은 지금 화면의 설명으로, 운영 질문은 공지사항·강의계획서로 다시 준비한다
            nxt = again()
            if "refusal" in nxt:
                return nxt["refusal"], ready["best"]
            if "professor" in nxt:
                return _professor_result(nxt["professor"]), 1.0
            return ("retry", nxt), ready["best"]
        if routed.get("admin") and not ready.get("course"):      # 영상의 운영 질문인데 더 부를 수 없다: 공지사항을 찾아보지 않았으므로 「공지에서 찾지 못했어요」라고 하지 않는다
            return _refusal(question, t, {"route": "extension"}), ready["best"]
        if allow_retry and mode is None and routed["route"] == "extension" and "course_title" in routed:
            return ("retry", _outside_new(question, routed, ready["ctx"], ready["best"])), ready["best"]      # 근거는 닮았지만 답이 없었다: 강의 밖 보충 설명으로 한 번 더
        return _refusal(question, t, routed), ready["best"]
    sources = []
    for n in cited:
        h = hits[n - 1]
        src = {"id": n, "kind": h["kind"], "label": label(h), "start": h["start"], "page": h["page"], "text": h["text"][:160], "score": round(float(h.get("score", 0)), 3)}
        if h["kind"] == "slide":                           # PowerPoint에서 읽은 쪽은 화면(이미지)이 없다: 질문창이 눌러 볼 수 있는 칩으로 만들지 않는다
            src["image"] = slides.page_image_path(h.get("video_id", ready["ctx"][0]), h["page"]) is not None
        if "video_id" in h:                                 # 다른 주차 자료: 그 영상의 쪽을 보여 줄 수 있게 어디서 온 것인지 붙인다
            src.update(video_id=h["video_id"], week=h["week"], title=h["title"])
        if h["kind"] == "supplement":                       # 보충 자료: 눌러서 그 자료를 크게 본다 (쪽 이미지 폴더 이름)
            src.update(sid=h["sid"], slide_id=f"sup-{h['video_id']}-{h['sid']}", page=1)
        if h["kind"] in ("notice", "syllabus"):             # 공지사항·강의계획서: 원문으로 가는 길(공지 글 주소)과 작성일을 붙인다
            src.update(title=h["title"], day=h.get("day"), url=h.get("url"))
        sources.append(src)
    out = {"insufficient": False, "answer": text, "sources": sources, "cited": bool(cited)}
    if ready.get("admin_q"):
        out["admin"] = True                              # 영상에서 물은 운영 질문에 공지사항·강의계획서로 답했다: 기록은 글 없이 개수만 (_record)
    if dropped:
        out["verified"] = {"dropped": dropped}          # 근거 밖이라 뺀 낱말 (평가와 점검용, 화면에는 쓰지 않는다)
    if ready["note"]:
        out.update(route="elsewhere", note=ready["note"][0], where=ready["note"][1])
    if extra:
        out["beyond"] = extra                            # 강의 밖 부분 (안내 문장은 질문창이 붙인다, 근거 칩 없음)
        if first:
            out["beyond_first"] = True                   # 기초 개념 설명처럼 강의 밖 부분을 먼저 보인다
    if (NOT_COVERED.search(text) and mode is None and allow_retry and "messages" in ready and not ready.get("beyond") and not ready.get("outside")
            and not ready.get("admin_q") and _content_topic(ready, f"{_context_of(question, mode, history)} {question}".strip())):
        return ("retry", _beyond({**ready, "fallback": (out, ready["best"], hits, dropped)})), ready["best"]      # 일부만 답하고 「확인되지 않았어요」가 남았다: 그 부분을 강의 밖 설명으로 잇는다
    _consider(out, ready, t, question, hits, dropped, mode)
    return out, ready["best"]


def _consider(out, ready, t, question, hits, dropped, mode) -> None:
    if mode is None and not ready.get("course") and not ready.get("regen"):             # 다시 생성한 답은 판정에 다시 넣지 않는다. 강좌 홈 질문의 답은 교수자 화면의 「확인 필요」(영상별)에 올릴 자리가 없다
        review.consider(ready["ctx"][0], t, question, out, hits, ready["best"], dropped, ready["ctx"][2])      # 판정이 필요한 답만 백그라운드로 (학생을 기다리게 하지 않는다)


def _answer(video_id, t, question, embedder, llm, db_path, mode=None, history=(), judge=None, regen=False):
    info: dict = {}
    llm = llm or (lambda m: gateway.chat(m, info=info))
    ready = {**_prepare(video_id, t, question, embedder, db_path, mode, history, judge), "regen": regen}
    if "refusal" in ready:
        return ready["refusal"], ready["best"]
    if "professor" in ready:
        return _professor_result(ready["professor"]), 1.0
    for attempt in range(MAX_CALLS + 1):                               # 다시 시도하는 규칙은 ask_stream과 같다
        text = ready["direct"] if "direct" in ready else llm(ready["messages"])
        result, best = _finish(text, ready, t, question, mode, history, truncated=bool(info.pop("truncated", False)), allow_retry=attempt < MAX_CALLS - 1 + bool(ready.get("spare")))
        if not isinstance(result, tuple):
            break
        ready = {**result[1], "regen": regen}
    return result, best
