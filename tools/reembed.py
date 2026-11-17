"""개발·운영용: 저장된 모든 청크를 다른 임베딩 모델로 다시 임베딩해 새 DB 파일에 쓴다 (모델을 바꿀 때의 이주, 그리고 모델 비교 실험).
글은 그대로이고 벡터만 바뀌므로 받아쓰기·그림 읽기 크레딧은 들지 않는다 (임베딩 비용만).
사용: python -X utf8 -m tools.reembed <새 DB 경로> <임베딩 모델>   (원본 DB는 건드리지 않는다. 쓸 때는 EMBED_MODEL=<모델> DB_PATH=<새 DB>로 서버를 켠다)"""
import shutil
import sqlite3
import sys

import numpy as np

import os
os.environ.setdefault("SNOWMATE_PURPOSE", "dev")      # 이 스크립트의 호출은 개발용 키로 (사용량을 서비스와 따로 보려고)
from server import config, gateway


def embed(model, texts, batch=64):
    out = []
    for i in range(0, len(texts), batch):
        data = gateway._post("/embeddings/", {"model": model, "input": texts[i:i + batch]})["data"]
        out += [d["embedding"] for d in sorted(data, key=lambda d: d["index"])]
    v = np.array(out, dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True).clip(min=1e-9)


def main(dst: str, model: str) -> None:
    shutil.copyfile(config.DB_PATH, dst)
    con = sqlite3.connect(dst)
    rows = con.execute("SELECT id, text FROM chunks").fetchall()
    vecs = embed(model, [r[1] for r in rows])
    con.executemany("UPDATE chunks SET embedding=? WHERE id=?", [(v.tobytes(), r[0]) for v, r in zip(vecs, rows)])
    con.commit()
    con.close()
    print(f"{len(rows)}개 청크를 {model}로 다시 임베딩해 {dst}에 썼어요 (차원 {vecs.shape[1]})")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
