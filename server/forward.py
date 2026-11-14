"""교수님께 질문 전달 (spec 11.2). 학생이 초안을 고치고 [전달]을 눌렀을 때만 쌓는다.
개인정보는 저장 전에 가린다. 가릴 수 없으면 저장하지 않고 실패로 알린다 (질문 기록은 글 없이 남기지만, 전달은 글이 곧 내용이라 못 하면 못 한다)."""
import time

from . import corpus, privacy


class MaskingUnavailable(RuntimeError):
    pass


def forward(video_id: str, t: float, text: str, *, guard=None, db_path=None) -> str:
    masked = privacy.mask_question(text, guard)
    if not masked["guard_ok"] or not masked["text"]:
        raise MaskingUnavailable("개인정보를 가리지 못했어요")
    corpus.add_forward(video_id, t, masked["text"], time.strftime("%Y-%m-%d"), db_path)
    return masked["text"]
