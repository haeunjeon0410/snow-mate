"""Q&A 게시판에 남기는 질문 글의 틀. 학생이 질문창에 쓴 말투(구어체)를 그대로 올리면 게시판 글로는 어색해서,
질문 한 문장만 정중한 문어체로 다듬고(모델), 인사와 맺음말은 정해진 틀로 붙인다(코드). 모델을 쓸 수 없으면 원문을 그대로 쓴다."""
from . import corpus, gateway

POLISH_SYSTEM = (
    "너는 대학 강의 Q&A 게시판에 올릴 질문 문장을 다듬는다. 학생이 질문창에 편하게 쓴 말을 교수님께 쓰는 글의 문장으로 바꾼다.\n"
    "규칙: 뜻을 바꾸거나 새 내용을 더하지 않는다. 한두 문장, 정중한 문어체(~인가요?, ~궁금합니다)로 쓴다. "
    "인사말, 맺음말, 따옴표, 마크다운을 쓰지 않는다. 전문 용어와 영어 약어는 그대로 둔다. 이미 정중하면 거의 그대로 둔다. 다듬은 문장만 출력한다."
)
MAX_QUESTION = 300


def polish(question: str, chat=None) -> str:
    """구어체 질문을 게시판용 문장으로. 실패하거나 결과가 이상하면 원문(공백만 정리)을 돌려준다."""
    original = " ".join(question.split())
    chat = chat or gateway.chat
    try:
        out = " ".join(chat([{"role": "system", "content": POLISH_SYSTEM}, {"role": "user", "content": original}], max_tokens=200).split()).strip("\"'“” ")
    except gateway.GatewayError:
        return original
    if not out or len(out) > MAX_QUESTION or len(out) > 3 * max(len(original), 20):
        return original
    return out


def fmt_time(sec: float) -> str:
    s = max(0, int(sec))
    return f"{s // 60}:{s % 60:02d}"


def compose(video_id: str, t: float, question: str, chat=None, db_path=None) -> dict:
    """반환: {"subject": 제목, "paragraphs": [본문 문단]}. 실명 게시판이라 이름은 쓰지 않는다 (작성자는 게시판이 표시한다)."""
    title = (corpus.material_status(video_id, db_path).get("title") or "").strip()
    when = fmt_time(t)
    where = f"「{title}」 {when} 부근" if title else f"강의 {when} 부근"
    subject = f"[강의 질문] {title} {when} 부근".replace("  ", " ")[:60]
    return {
        "subject": subject,
        "paragraphs": [
            "안녕하세요, 교수님.",
            f"{where}을 듣다가 궁금한 점이 생겨 질문드립니다.",
            "[질문]",
            polish(question, chat),
            "바쁘신 중에 번거롭게 해 드려 죄송합니다. 확인해 주시면 감사하겠습니다.",
        ],
    }
