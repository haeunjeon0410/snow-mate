"""Q&A 게시판에 남기는 질문 글의 틀. 학생이 질문창에 쓴 말투(구어체)를 그대로 올리면 게시판 글로는 어색해서,
질문 한 문장만 정중한 문어체로 다듬고(모델), 인사와 맺음말은 정해진 틀로 붙인다(코드). 모델을 쓸 수 없으면 원문을 그대로 쓴다."""
import re

from . import corpus, gateway

POLISH_SYSTEM = "\n".join([
    "너는 대학 강의 Q&A 게시판에 올릴 질문 글을 다듬는다. 학생이 질문창에 편하게 쓴 말을 받아 두 줄을 출력한다.",
    "1줄: 교수님께 쓰는 질문 문장. 뜻을 바꾸거나 새 내용을 더하지 않고, 한두 문장의 정중한 문어체(~인가요?, ~궁금합니다)로 쓴다. 이미 정중하면 거의 그대로 둔다.",
    "2줄: 게시글 제목. 질문의 핵심을 명사구로 쓰고 명사로 끝낸다(예: HPA 축의 순서, 편도체의 역할, 코르티솔 과다 분비의 영향). 20자 안쪽, '질문', '문의', '~요', '~까' 같은 말로 끝내지 않는다.",
    "인사말, 맺음말, 따옴표, 번호, 마크다운을 쓰지 않는다. 전문 용어와 영어 약어는 그대로 둔다. 두 줄만 출력한다.",
])
MAX_QUESTION = 300
MAX_HEADLINE = 30


def polish(question: str, chat=None) -> tuple[str, str]:
    """구어체 질문을 (게시판용 질문 문장, 제목 명사구)로. 실패하거나 결과가 이상하면 (원문, "")."""
    original = " ".join(question.split())
    chat = chat or gateway.chat
    try:
        raw = chat([{"role": "system", "content": POLISH_SYSTEM}, {"role": "user", "content": original}], max_tokens=200)
    except gateway.GatewayError:
        return original, ""
    lines = [" ".join(l.split()).strip("\"'“”‘’ ") for l in str(raw).splitlines() if l.strip()]
    sentence = lines[0] if lines else ""
    if not sentence or len(sentence) > MAX_QUESTION or len(sentence) > 3 * max(len(original), 20):
        return original, ""
    head = lines[1] if len(lines) > 1 else ""
    head = re.sub(r"^(제목|1줄|2줄)\s*[:：]\s*", "", head).strip()
    head = re.sub(r"\s*(관련\s*)?(질문|문의)(드립니다)?[.!]?$", "", head).strip()          # 뒤에 "관련 질문"을 우리가 붙인다
    if not head or len(head) > MAX_HEADLINE or re.search(r"(요|까|다|지)[.?!]?$", head):
        head = ""
    return sentence, head


def chapter_of(title: str) -> str:
    """영상 제목에서 "3장"·"4강"·"2주차" 같은 위치를 뽑는다 (없으면 빈 글). 게시판 제목에 학생들이 늘 쓰는 정보다."""
    m = re.search(r"(\d+)\s*(장|강|주차)", title or "")
    return f"{m.group(1)}{m.group(2)}" if m else ""


def compose(video_id: str, t: float, question: str, chat=None, db_path=None) -> dict:
    """반환: {"subject": 제목, "paragraphs": [본문 문단]}. 제목은 이 게시판에서 학생들이 쓰는 모양인 "<장> <주제> 관련 질문"이다(실제 게시판 목록 확인 11/17).
    교수님은 영상의 몇 분인지 모르므로 시각은 쓰지 않는다. 영상 제목은 PDF 파일 이름일 수 있어 본문에 쓰지 않고, 장 번호만 제목에 쓴다.
    실명 게시판이라 이름은 쓰지 않는다 (작성자는 게시판이 표시한다)."""
    title = (corpus.material_status(video_id, db_path).get("title") or "").strip()
    sentence, head = polish(question, chat)
    subject = " ".join(x for x in (chapter_of(title), head or "강의 내용", "관련 질문") if x)[:60]
    return {
        "subject": subject,
        "paragraphs": ["안녕하세요, 교수님.", "강의를 듣다가 궁금한 점이 있어 질문드립니다.", sentence, "감사합니다."],
    }
