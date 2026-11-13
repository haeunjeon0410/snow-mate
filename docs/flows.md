# 06. 흐름도

Mermaid로 작성 (GitHub에서 바로 렌더링). 구현 세부는 아키텍처 ADR 이후 갱신.

## 6-1. 학생: 질문 한 번의 흐름 (R1~R5)
```mermaid
flowchart TD
    A[학생이 영상 시청 중 막힘] --> B[영상 위 ? 버튼 클릭]
    B --> C[질문 입력]
    C --> D[확장이 재생 시점·콘텐츠 ID 수집]
    D --> E[서버로 전송]
    E --> F{개인정보 포함?}
    F -- 있음 --> G[마스킹 후 진행]
    F -- 없음 --> H[강의 맥락 검색: 시점 전후]
    G --> H
    H --> I[LLM이 근거와 함께 답변 + 확신도]
    I --> J{근거 충분한가}
    J -- 예 --> K[답변 + 인용 시점 표시]
    J -- 아니오 --> L[교수자에게 묻기 제안 + 질문 초안]
    K --> M[(익명 질문 로그 저장)]
    L --> M
    K --> N[꼬리 질문: 더 쉽게 / 예시 / 한 단계씩]
    N --> H
```

## 6-2. 교수자: 질문이 인사이트가 되는 흐름 (R6~R9)
```mermaid
flowchart TD
    A[(익명 질문 로그)] --> B[구간별 질문 수 집계]
    A --> C[질문 분류·묶음]
    B --> D[히트맵: 질문 몰린 구간]
    C --> E[질문 묶음 + 대표 질문]
    D --> F[개선 제안]
    E --> F
    F --> G[주간 리포트]
    L[교수자에게 온 질문 초안] --> H[대시보드 목록]
```

## 6-3. 시스템 시퀀스 (잠정, 확장 + 서버 구조 가정)
```mermaid
sequenceDiagram
    participant S as 학생
    participant X as 확장(cmaker iframe)
    participant V as 질의응답 서버
    participant R as 강의 맥락 저장소
    participant L as LLM (SNOWCHAT/게이트웨이)
    S->>X: 질문 입력
    X->>X: 현재 재생 시점 읽기 (video.currentTime)
    X->>V: 질문, 콘텐츠ID, 시점
    V->>V: 개인정보 마스킹
    V->>R: 시점 전후 맥락 조회
    R-->>V: 슬라이드·자막 조각
    V->>L: 질문 + 맥락 + 근거 형식 지시
    L-->>V: 답변, 근거 ID, 확신도
    V->>V: 근거 검증, 확신도 판정
    V-->>X: 답변 + 인용 시점 or 교수자 연결 제안
    V->>V: 익명 로그 저장 (강의, 시점, 질문, 분류)
    X-->>S: 표시
```

## 6-4. 구성도 (ADR 0001~0004 반영)
```mermaid
flowchart LR
    subgraph Browser[학생 브라우저]
        P[cmaker 플레이어 iframe] --- X[SNOW:MATE 확장]
    end
    subgraph Local[개발자 PC: FastAPI 서버]
        API[질의응답 API]
        CORP[(SQLite: 청크 + 임베딩 + 익명 질문 로그)]
        DASH[교수자 대시보드 정적 페이지]
        PRE[영상 전처리: STT + 화면 OCR]
    end
    subgraph GW[SNOWCHAT API Gateway]
        CHAT[chat]
        EMB[embeddings / rerank]
        DEC[decisions]
        GRD[guard]
        STT[audio transcriptions]
    end
    X -->|질문 + 시점 + 콘텐츠ID| API
    API --> GRD
    API --> EMB
    API --> CHAT
    API --> DEC
    API --> CORP
    PRE --> STT
    PRE --> CHAT
    PRE --> CORP
    DASH --> CORP
```
