# MCP Tasks 기반 비동기 논문 분석 에이전트

arXiv에서 주제에 맞는 최신 논문을 찾고, 논문별 초록을 분석해 한국어로 정리하는 에이전트입니다.

MCP 서버의 `research_papers` 도구가 논문을 검색하고 초록을 한 편씩 분석하는 동안에도 같은 대화에서 다른 질문을 하거나 진행 상황을 확인할 수 있습니다.

`TaskManager`가 작업 완료를 확인하면 LangChain 에이전트가 논문별 분석 결과와 대화 내용을 바탕으로 최종 답변을 작성해 같은 대화에 전달합니다.

## 실행 준비

### 사전 준비 사항

- Python 3.12 이상
- uv
- 도구 호출을 지원하는 OpenAI 호환 모델 서버와 API 키
- [arXiv API](https://info.arxiv.org/help/api/user-manual.html)에 접속할 수 있는 네트워크 환경 (별도 API 키 불필요)

### 패키지 설치

```bash
uv sync
```

### 환경변수 설정

`.env.example` 파일을 `.env` 파일로 복사한 뒤 필요한 값을 입력합니다.

```bash
cp .env.example .env
```

| 환경변수 | 필수 여부 | 설명 |
| --- | --- | --- |
| `BASE_URL` | 필수 | OpenAI 호환 API의 기본 URL |
| `API_KEY` | 필수 | 모델 서버의 API 키 |
| `MODEL_NAME` | 필수 | 모델 서버에서 사용할 모델 이름 |
| `MCP_URL` | 선택 | 에이전트가 연결할 MCP 서버 주소 (기본값 `http://127.0.0.1:8000/mcp`) |
| `LANGSMITH_TRACING` | 선택 | LangSmith에 실행 기록을 전송할지 여부 (예시 파일 기본값 `false`) |

## 사용 방법

### MCP 서버 실행

```bash
uv run mcp-tasks
```

### LangGraph 개발 서버 실행

MCP 서버를 실행한 상태에서 새 터미널을 열고 다음 명령어를 실행합니다.

```bash
uv run langgraph dev
```

작업 상태를 확인하는 동안에는 LangGraph 실행 슬롯을 사용하지 않습니다. 개발 서버를 재시작하거나 코드 변경으로 서버가 다시 로드되면 진행 중이던 백그라운드 폴링은 자동으로 재개되지 않습니다.

### LangSmith Studio에서 대화하기

[LangSmith Studio](https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024)에 접속해 `agent` 그래프의 **Chat** 탭을 선택합니다. 연결 설정은 [Studio 공식 가이드](https://docs.langchain.com/langsmith/quick-start-studio)를 참고하세요.

같은 대화에서 다음과 같이 요청할 수 있습니다.

1. “기계 번역에 관한 최신 arXiv 논문 5편을 찾아서 제목과 링크를 포함해 주요 연구 동향을 비교해 줘.”
2. “파이썬 리스트와 튜플의 차이를 한 문장으로 설명해 줘.”
3. “아까 요청한 기계 번역 논문 분석은 어디까지 진행됐어?”
4. “분석이 끝나면 논문별 연구 방법과 주요 결과를 표로 정리해 줘.”

진행 상황을 물으면 에이전트가 대화에서 해당 작업 ID를 찾아 조회합니다. 여러 작업을 동시에 요청한 경우에는 작업 ID를 직접 지정할 수도 있습니다.

결과가 도착하면 “이 중에서 저자원 언어를 다룬 논문이 있어?”처럼 후속 질문을 할 수 있습니다.

## 동작 방식

에이전트는 LangChain의 `MCPAdapter`로 서버의 도구 목록을 가져오고 도구를 호출합니다. [MCP Tasks 명세](https://tasks.extensions.modelcontextprotocol.io/specification/2026-07-28/tasks)에 따라 서버가 호출마다 작업 생성 여부를 결정합니다.

- **일반 결과**는 어댑터가 LangChain 형식으로 변환합니다. 미들웨어는 이 응답을 그대로 전달합니다.
- **작업 접수 응답**(`resultType: "task"`)에는 서버의 `TasksExtension`이 생성한 작업 ID(`taskId`)와 상태(`status`)가 포함됩니다. 에이전트는 작업 시작을 안내하고 다른 요청을 처리할 수 있습니다.

현재 `MCPAdapter`의 호출 경로에서는 MCP SDK가 작업 접수 응답을 `UnexpectedClaimedResult` 예외에 담아 전달합니다. 미들웨어는 이 예외에 `ClientCreateTaskResult`가 담긴 경우에만 접수 응답을 대화 상태에 저장하고 `ToolMessage`로 모델에 전달합니다. 도구를 다시 호출하지 않습니다.

`TaskManager`는 대화 ID와 작업 ID를 기준으로 진행 중인 작업을 관리합니다. `asyncio` 백그라운드 작업에서 FastMCP의 `ToolTask.wait()`가 `tasks/get`을 주기적으로 호출합니다. 클라이언트는 전체 대기 시간에 제한을 두지 않습니다.

사용자가 진행 상황을 물으면 `get_task_status`가 상태 정보만 반환합니다. 논문 분석이 완료되면 `TaskManager`가 `tasks/get` 응답의 `result`에서 검색 구문과 논문별 분석 결과를 받습니다.

작업이 끝나면 완료 콜백이 결과를 `HumanMessage`에 담고 `add_notification_metadata()`로 출처(`mcp_task`), 작업 ID, 상태를 표시합니다. 이 메시지는 대화 기록에 저장되므로 Studio에서 사용자 메시지처럼 보일 수 있습니다.

콜백은 같은 대화에 에이전트 실행을 예약합니다. 이미 답변을 생성 중이면 해당 답변이 끝난 뒤에 실행됩니다. 에이전트는 작업 결과와 현재 대화를 바탕으로 필요한 후속 도구를 호출하고 최종 답변을 생성합니다.

```mermaid
sequenceDiagram
    participant User as 사용자
    participant Agent as 에이전트
    participant TaskManager
    participant Server as MCP 서버
    participant Arxiv as arXiv API
    participant Model as 언어 모델

    User->>Agent: 논문 검색 및 분석 요청
    Agent->>Model: 요청에 맞는 도구 선택
    Model-->>Agent: research_papers 호출 요청과 영어 검색어, 논문 수
    Agent->>Server: tools/call (research_papers)
    Server-->>Agent: 작업 ID와 접수 상태
    Agent->>TaskManager: 대화 ID와 작업 ID로 추적 등록
    Agent->>Model: 논문 분석 시작 안내 생성 요청
    Model-->>Agent: 분석 주제와 결과 전달 안내
    Agent-->>User: 논문 분석 시작 안내

    par 논문 검색 및 분석
        Server->>Arxiv: 제목 또는 초록에 검색어가 포함된 논문 검색
        Arxiv-->>Server: 최신순 논문 정보와 초록
        loop 검색된 논문마다
            Server->>Model: 논문 제목과 초록 전달
            Model-->>Server: 한국어 분석 결과
        end
    and 백그라운드 폴링
        loop 작업 진행 중
            TaskManager->>Server: tasks/get
            Server-->>TaskManager: working (현재 분석 중인 논문 번호와 전체 편수)
        end
    and 같은 대화에서 추가 요청
        User->>Agent: 다른 질문
        Agent->>Model: 답변 생성 요청
        Model-->>Agent: 답변
        Agent-->>User: 질문에 대한 답변
        opt 진행 상황 문의
            User->>Agent: 분석 진행 상황 조회
            Agent->>Agent: get_task_status(task_id)
            Agent->>Server: tasks/get (taskId)
            Server-->>Agent: 최신 작업 상태와 진행 메시지
            Agent-->>User: 진행 상황 안내
        end
    end

    TaskManager->>Server: tasks/get
    Server-->>TaskManager: completed (논문 정보와 분석 결과 포함)
    TaskManager->>Agent: 작업 결과 알림을 같은 대화에 전달
    Agent->>Model: 작업 결과를 포함한 대화 전달
    Model-->>Agent: 최종 답변 생성
    Agent-->>User: 최종 답변 전달
```

## 도구 명세

### 1. research_papers

arXiv에서 제목 또는 초록에 검색 구문이 포함된 논문을 최초 제출일이 최신인 순서로 찾습니다. 언어 모델은 각 논문의 제목과 초록을 읽고 연구 목적, 방법, 주요 결과를 한국어로 요약합니다.

| 파라미터 | 타입 | 설명 |
| --- | --- | --- |
| `query` | `string` | 에이전트가 사용자 요청에서 추출한 영어 검색 구문 |
| `max_results` | `integer` | 분석할 최대 논문 수 (기본값 5편, 허용 범위 1~10편) |

검색 구문(`query`)과 논문 목록(`papers`)을 반환합니다. 검색 결과가 없으면 `papers`는 빈 목록입니다.

각 논문에는 제목(`title`), 저자 목록(`authors`), 최초 제출일(`published`), arXiv 링크(`url`), 한국어 분석 내용(`analysis`)이 포함됩니다.

### 2. get_task_status

현재 대화에서 지정한 작업 한 건의 진행 상황을 조회합니다.

| 파라미터 | 타입 | 설명 |
| --- | --- | --- |
| `task_id` | `string` | 작업 접수 시 반환된 작업 ID |

작업 ID(`taskId`)와 상태(`status`)를 반환하고, 서버가 제공한 진행 메시지(`statusMessage`)가 있으면 함께 전달합니다. 예를 들어 `논문 초록 분석 중 (2/5)`는 검색된 논문 5편 중 두 번째 초록을 분석하고 있다는 뜻입니다. 완료된 작업을 조회해도 결과 본문은 포함되지 않습니다.
