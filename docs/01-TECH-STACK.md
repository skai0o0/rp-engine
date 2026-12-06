# 01. Tech Stack & Kiến trúc Triển khai (Local-First / Self-Host)

Tài liệu này đặc tả toàn bộ công nghệ, thư viện, kiến trúc triển khai đơn máy (`Local-First / Self-Host`) và tổ chức monorepo của **Roleplay Harness V1** (backend **Python 3.11+ FastAPI**, frontend **TypeScript Next.js**, lưu trữ **SQLite + FTS5 + sqlite-vec**). Toàn bộ lựa chọn kỹ thuật tuân theo [06-ADR.md](06-ADR.md).

---

## 1. Kiến trúc triển khai Local-First (Single-Host / Self-Host)

Toàn bộ V1 vận hành theo mô hình **Modular Monolith**: một tiến trình backend duy nhất quản lý vòng đời lượt hội thoại, mô phỏng thế giới, quyết định hành vi và lưu trữ ACID trên một tệp cơ sở dữ liệu SQLite cục bộ. Dịch vụ mặc định chỉ bind **`127.0.0.1`** cho nhu cầu cá nhân (truy cập qua localhost, SSH tunnel hoặc Tailscale), không xây hệ thống đa người dùng và **không gửi API key xuống frontend**.

```mermaid
flowchart LR
    UI["Next.js Workbench (2-Column UI + Safe SSE)"]
    API["FastAPI Server (127.0.0.1 - Uvicorn + SSE)"]
    KERNEL["RoleplayHarness Kernel (Modular Monolith - Python 3.11+)"]
    LOCALML["EmbeddingProvider (multilingual-e5-small ONNX INT8 / Google API)"]
    SQLITE["Single SQLite DB (WAL + Copy-on-Fork + FTS5 + sqlite-vec)"]
    ADAPTER["ModelAdapter + APIBudgetGuard (Max 2 LLM Calls / Generation)"]
    COG["OpenRouter OpenAI-Compatible (Cognition ModelProfile) / Mock"]
    EXP["Google AI Studio SDK (Gemma 4 31B IT or 26B A4B IT) / Mock"]

    UI -->|"REST + OpenAPI Typed Client"| API
    API -->|"Safe SSE (Stages + Validated Result)"| UI
    API --> KERNEL
    KERNEL --> LOCALML
    KERNEL --> SQLITE
    KERNEL --> ADAPTER
    ADAPTER -->|"API Call #1 (Cognition)"| COG
    ADAPTER -->|"API Call #2 (Expression)"| EXP
```

### Luồng vận hành cục bộ
1. Người dùng thao tác trên giao diện **Next.js Workbench 2 cột** (chế độ Markdown tự do có quy ước dấu phân cách hoặc **Structured RP Composer**).
2. Frontend gửi lệnh qua REST và lắng nghe **Safe SSE (`Server-Sent Events`)** để hiển thị tiến trình từng chặng (`INPUT_RECEIVED` → `COGNITION` → `SIMULATION` → `EXPRESSION` → `VALIDATION`). Lời thoại chỉ hiển thị lên khung chat **sau khi vượt qua `Validation Engine`**.
3. **FastAPI + RoleplayHarness Kernel** xử lý toàn bộ nghiệp vụ: lọc suy nghĩ riêng tư cục bộ, truy vấn đồ thị & state từ SQLite, chạy embedding/hybrid RAG, gọi tối đa 2 API LLM (qua **OpenRouter** cho model Cognition và **Google AI Studio** cho Gemma), chạy Decision Model local, kiểm duyệt tại Validation Engine rồi commit transaction.
4. Khi kiểm thử offline hoặc trong CI, cấu hình trỏ `ModelAdapter` sang **`MockAdapter`** xác định (không phát sinh chi phí API).

---

## 2. Backend Stack (Python 3.11+)

### 2.1. Core Runtime, Validation & API
| Thành phần | Công nghệ lựa chọn | Vai trò & Lý do kỹ thuật |
|---|---|---|
| Ngôn ngữ & Runtime | **Python 3.11+** | Tương thích trực tiếp `Python 3.11.2` trên máy chủ vận hành; hệ sinh thái mạnh cho ONNX, asyncio và Pydantic v2. |
| Package & Env Manager | **`uv`** + `pyproject.toml` | Cài đặt nhanh, lockfile tái lập môi trường nhất quán (`uv.lock`). |
| Web Framework & ASGI | **`FastAPI`** + **`Uvicorn`** | Hỗ trợ async I/O tốt, mặc định bind `127.0.0.1`, tự động sinh OpenAPI 3.1 chuẩn hóa contract với frontend. |
| Realtime Streaming | **Safe SSE** (`sse-starlette` hoặc `StreamingResponse`) | Stream tiến trình từng stage và kết quả đã qua `Validation Engine` về UI (không stream token thô chưa kiểm duyệt). |
| Schema & Contract-First | **`Pydantic v2`** (`strict=True` tại boundary) | Xác thực nghiêm ngặt payload đầu vào/đầu ra từ DeepSeek, Gemma và YAML configs; xuất OpenAPI JSON Schema để sinh type TypeScript qua `openapi-typescript`. |
| Cấu hình & Policies | **`PyYAML`** / **`ruamel.yaml`** | Đọc `policies/*.yaml` và `characters/*/PROFILE.yaml`, sau đó ép kiểu ngay qua Pydantic models trước khi nạp vào Kernel. |

### 2.2. Persistence & Local Hybrid RAG (1 tệp SQLite duy nhất)

Toàn bộ dữ liệu có cấu trúc, toàn văn và vector được đặt trong **một tệp SQLite duy nhất** để mọi thao tác **Snapshot, Copy-on-Fork Branching, Rollback và Knowledge ACL** bảo đảm tính nguyên tử (**ACID**) và tránh lệch trạng thái giữa DB quan hệ và Vector DB ngoài.

| Thành phần | Công nghệ lựa chọn | Chi tiết kỹ thuật |
|---|---|---|
| Relational Engine | **`SQLite 3`** (`PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;`) | Hỗ trợ đọc song song khi UI inspect state trong lúc turn xử lý; dễ backup/export thế giới bằng 1 file `.db`. |
| ORM & Migration | **`SQLAlchemy 2.x`** + **`aiosqlite`** + **`Alembic`** | Tách rõ Repository interface (`state/`, `memory/`, `session/`) để dễ kiểm thử và giữ khả năng nâng cấp lên PostgreSQL + pgvector ở V2 nếu cần. |
| Chiến lược Branching | **Copy-on-Fork trong 1 SQLite ACID Transaction** | Khi rẽ nhánh từ `S0/S1/S2`, nhân bản toàn bộ bản ghi state/memory/knowledge/belief/open_questions đang hiệu lực tới mốc fork sang `branch_id` mới. Mọi truy vấn chỉ cần lọc theo `branch_id` — cô lập nhánh tuyệt đối 100%. |
| Lexical Search | **`SQLite FTS5`** (`unicode61` / custom Vietnamese normalization) | Tìm kiếm từ khóa chính xác tên riêng, sự kiện, lịch sử hội thoại và câu hỏi truy xuất (`retrieval_questions`). |
| Vector Search | **`sqlite-vec`** | Lưu embedding ngay trong SQLite (`vec0`). `memory_index_scopes` ghi provider, model và số chiều theo nhánh/NPC. E5-small có 384 chiều. Fallback hash cục bộ có 256 chiều. |
| Hybrid Fusion | **Reciprocal Rank Fusion (`RRF`)** (code Python) | Kết hợp thứ hạng FTS5 + `sqlite-vec` theo công thức $RRF(d) = \sum \frac{1}{k + r_i(d)}$ (mặc định $k=60$). |
| Tiền lọc quyền (Mandatory ACL Pre-Filter) | SQLite Relational Filter trước khi xếp hạng | Bắt buộc tính tập hợp hợp lệ trước khi chấm tương đồng: $M_{\text{eligible}} = \{ m \in M \mid \text{canRead}(c, m) \land m.\text{branch\_id} = b_{\text{active}} \}$. Tuyệt đối **không** search vector toàn cục trên mọi nhánh rồi mới lọc. |

### 2.3. Local ML, NLP & Thuật toán mô phỏng (`0` API Call mặc định)

| Thành phần | Công nghệ lựa chọn | Chi tiết kỹ thuật |
|---|---|---|
| Embedding tiếng Việt / đa ngữ | **Mặc định:** **`intfloat/multilingual-e5-small`** quantized INT8 qua `onnxruntime` (`384-dim`, ~120 MB RAM). **Tùy chọn cấu hình:** **Google AI Studio Embedding API** (`gemini-embedding-001`) | Thiết kế gọn nhẹ cho VPS `4 vCPU · 7.7 GiB RAM · không GPU`; chạy sau interface `EmbeddingProvider` để chuyển đổi không đụng logic RAG. |
| Semantic Validator & Deferred NLI | **Vertical Slice V0.1:** Deterministic Validator (`JSON Schema`, `plan_step_id`, `speech_act`, kiểm tra `AddressMatrix` & `Knowledge ACL`). **Hậu-benchmark (tùy chọn):** **`mDeBERTa-v3`** / **`bge-reranker-v2-m3`** ONNX | Tránh ngốn RAM/độ trễ CPU ở V0.1; chỉ kích hoạt Local NLI (`semantic_classifier.enabled: true`) khi Ablation Benchmark cho thấy cần chặn thêm sycophancy bằng ML. |
| Graph & Spatial Traversal | **Pure-Python Adjacency Graph** (hoặc **`NetworkX`**) | Xử lý đường đi trên `Location Graph`, tính tầm nhìn/âm thanh qua cửa đóng/mở (`Perception Resolver`) và đồ thị quan hệ (`Social Graph`) với độ trễ dưới mili-giây; không cần Neo4j ở V1. |
| Token Budgeting | **`tiktoken`** / Tokenizer adapter theo model | Đếm token chính xác để `Context Budget Manager` cắt tỉa theo tầng ưu tiên `L0–L4` và phân bổ tỷ lệ (mặc định tham chiếu: 65% Cognition / 35% Expression). |

### 2.4. LLM Provider Layer, Bảo mật & QA

| Thành phần | Công nghệ lựa chọn | Chi tiết kỹ thuật |
|---|---|---|
| Provider Adapters (V1) | **`openai`** Python SDK + **`httpx`** (cho **OpenRouter** OpenAI-Compatible) và **`google-genai`** SDK (cho **Google AI Studio**) + **`MockAdapter`** | Bao bọc sau interface trừu tượng `ModelAdapter` (`generate_cognition`, `generate_expression`, `compile_world`), tách riêng `base_url`, `api_key`, `model_id` cho Cognition và Expression. `ModelProfile` pin model/route, capability reasoning và output mode theo [ADR-002](06-ADR.md). |
| Kiểm soát ngân sách API | **`APIBudgetGuard`** trong `kernel/` | Khóa cứng `<= 2` LLM calls cho mỗi lượt generation (`1` Cognition + `1` Expression). Ném lỗi `BudgetExceededError` nếu có plugin hoặc luồng logic cố gọi LLM lần 3 trong runtime turn. |
| Bảo mật Self-Host | Bind `127.0.0.1` + `.env` Backend-Only | Toàn bộ API keys (`OPENROUTER_API_KEY`, `GOOGLE_AI_STUDIO_API_KEY`) chỉ nạp tại backend qua `.env`; không dùng auth phức tạp cho bản cá nhân V1. |
| Logging & Trace | **`structlog`** (JSON logs) + SQLite **`Trace Recorder`** | Ghi đầy đủ snapshot đầu vào, context đã gửi cho từng LLM, điểm Utility AI, lý do từ chối hành động, lỗi validation và version prompt/policy cho từng lượt. |
| Kiểm thử & Chất lượng mã | **`pytest`**, **`pytest-asyncio`**, **`hypothesis`**, **`ruff`**, **`pyright`** (hoặc `mypy`) | Hỗ trợ unit test, property-based testing cho Transaction/Rollback & Causality, linting và type checking nghiêm ngặt. |

---

## 3. Frontend Stack (TypeScript)

Frontend chịu trách nhiệm trải nghiệm nhập vai nhóm đa chế độ và cung cấp công cụ kiểm tra/quan sát nội tại của Engine (*Inspector*) để lập trình viên hoặc người chơi tinh chỉnh thế giới.

| Thành phần | Công nghệ lựa chọn | Vai trò & Lý do |
|---|---|---|
| Framework | **`Next.js` (App Router)** + **`React 19`** + **`TypeScript` (strict)** | Phân tách sạch view chat thời gian thực, các tab Inspector, Adventure/Story renderers và Creator Studio. |
| Styling & Design System | **`Tailwind CSS`** + **`shadcn/ui`** (Radix) + **`Lucide`** + Design Tokens | Hai bảng màu & typography riêng qua CSS variables (`Adventure`: `#10151E` / `Be Vietnam Pro`; `Story`: `#211814` / `Noto Serif`), zero-asset MVP. |
| Client State | **`Zustand`** | Quản lý trạng thái giao diện thuần client: Presentation Mode (`Adventure`/`Story`), Composer mode, nhánh đang xem, reduced motion. |
| Server State & Sync | **`TanStack Query`** | Cache Read Model (`SessionView`..`GenerationView`), Branches, Trace gắn khóa theo `(session_id, branch_id, state_version, scope)` để làm mới tức thì khi rollback/đổi quyền. |
| Forms & Validation | **`React Hook Form`** + **`Zod`** | Kiểm soát form Creator Studio, ACC rule builder và Persona editor trước khi gửi Intent. |
| Zero-Drift API Client | **`openapi-typescript`** + **`openapi-fetch`** | Tự động sinh type TypeScript từ OpenAPI JSON của FastAPI, loại bỏ lệch schema giữa Python backend và Next.js frontend. |
| Visualization (tùy chọn) | **`React Flow`** | Trực quan hóa `Location Graph` (bản đồ phòng và cửa đóng/mở), `Social Graph` (xưng hô có hướng) và cây phân nhánh hội thoại (`Branch Tree`). |
| Frontend Testing | **`Vitest`** + **`Playwright`** | Unit test cho Message Renderer/Composer và E2E test cho luồng gửi tin, swipe branch, edit input. |

### Ánh xạ các module UI cho Workbench 2 Cột (theo thiết kế V1)
1. **Cột trái — Group Chat & Safe Message Renderer:** Hỗ trợ 3 chế độ hiển thị (`Classic RP`, `Novel`, `Structured`) và công tắc `Hiển thị suy nghĩ nhân vật cho người chơi` (tác động **chỉ** lên `UI Visibility`). Trong lúc chạy turn, hiển thị tiến trình từng chặng qua Safe SSE; lời thoại chỉ render **sau khi vượt qua `Validation Engine`**.
2. **Cột trái — Dual-Mode Input (`Structured RP Composer` + Free-Text):** Cho phép nhập theo các block phân kênh rõ ràng (`Hành động`, `Suy nghĩ riêng` có khóa, `Lời nói`, `OOC`) hoặc chuyển nhanh sang ô gõ Markdown tự do với quy ước chuẩn (`(...)` strip cục bộ trước 2 LLM, `*...*` = hành động/biểu cảm, `"..."` = lời nói, văn bản không dấu hiệu = `uncertain`).
3. **Cột trái — Retry / Swipe & Edit Branch Controls:** Cung cấp 5 thao tác chuẩn: `Full Retry` (mặc định nút Regenerate), `Decision Retry`, `Expression Retry` (kèm nút **1-click Expression Retry từ `S2`** khi Gemma bị Strict Abort), `Edit User Input`, `Switch Response`.
4. **Cột phải — Live State Inspector:** Theo dõi theo thời gian thực vị trí nhân vật, trạng thái vật phẩm/cửa, `World Clock`, chỉ số `Emotion / Relationship / Belief / Goal`, `Open Questions` và `Address Matrix`.
5. **Cột phải — Context & Trace Inspector:** Xem chính xác payload đã gửi cho Cognition và Expression, lý do `Semantic Firewall` chặn ứng viên, bảng điểm `Utility AI`, chẩn đoán lỗi Validation và chi phí token/API từng lượt.
6. **Native Character & World View:** Xem/chỉnh sửa trực tiếp bộ schema native (`SOUL.md`, `VOICE.md`, `PROFILE.yaml`, `BOUNDARIES.yaml`, `SKILLS/`, `worlds/*.json`). *(Tùy chọn import định dạng ngoài như SillyTavern Card V2 nếu cần sẽ tách thành plugin/script chuyển đổi độc lập sau V1, không nằm trong lõi V1.)*
7. **ACC Settings & Prompt Inspector (opt-in Advanced / Expert — Level 8):** Giao diện tùy chỉnh System Prompt mở rộng (`extensions/`), Lorebook, Author's Note, Trigger Builder, Placement, Budget và Context Inspector cục bộ (`0` LLM call, tự động redact bí mật/credentials).
8. **Dual Presentation — Adventure & Story Mode (Level 9 — Release A → B):** Từ nền Workbench 2 cột (`V0.1`), mở rộng thành 2 chế độ trải nghiệm dùng chung một Engine/Session (`Adventure Mode` RPG dashboard + `Story Mode` Visual Novel), chuyển mode không gọi LLM và nhận Read Model đã lọc ACL qua `Presentation Service + Visibility Resolver` ([10-LEVEL9-UX-UI-PRESENTATION.md](10-LEVEL9-UX-UI-PRESENTATION.md)).

---

## 4. Cấu trúc Monorepo (Ánh xạ đầy đủ 20 module lõi)

Cấu trúc thư mục hợp nhất toàn bộ **20 module** từ phác thảo cuối cùng (`RoleplayHarness/`) vào backend Python cùng phần API, Frontend và dữ liệu cục bộ:

```text
rp-engine/
├── docs/                                # Bộ tài liệu đặc tả kỹ thuật (01..10 + README)
├── data/                                # Dữ liệu runtime local (gitignored)
│   ├── db/
│   │   └── roleplay_harness.db          # Single SQLite DB (WAL + FTS5 + sqlite-vec)
│   └── cache/                           # Cache model ONNX / embedding cục bộ
├── backend/
│   ├── pyproject.toml                   # Cấu hình uv, dependencies, ruff, pyright, pytest
│   ├── alembic.ini
│   └── src/
│       ├── api/                         # FastAPI routes, Presentation Service + Visibility Resolver (Level 9 ACL), Safe SSE stream, DI
│       └── roleplay_harness/            # Modular Monolith — 20 modules chuẩn hóa
│           ├── kernel/                  # Turn lifecycle (12 stages), hooks (8), plugin registry, event bus, transaction & APIBudgetGuard
│           ├── compiler/                # World Compiler cho native Character Packs & World JSONs, question compilation
│           ├── input/                   # Syntax parser, segment extractor, entity matching, authority system, private thought filter, OOC router
│           ├── context/                 # Question engine, cognitive_knowledge_router (L7), ACC (injection_registry, trigger_evaluator, scope_resolver, conflict_resolver, prompt_compiler, context_inspector), hybrid RAG, knowledge ACL, address resolver, context budget manager (L0-L4)
│           ├── cognition/               # DeepSeek adapter, cognitive prompt builder, cognitive proposal contracts
│           ├── simulation/              # World state, location graph, spatial resolver, perception matrix, appraisal_engine (L7), action resolution, causality, world clock, DES scheduler
│           ├── decision/                # Utility AI, BDI state, goal management, boundary rules, social arbiter, conversation manager, micro-turn planner
│           ├── expression/              # Gemma adapter, execution contract builder, voice & addressing binder, narrative/dialogue contracts
│           ├── validation/              # Output validator (JSON schema, plan step, authority, leakage, causality, interpretation_evidence_validator (L7), micro-turn replay, optional NLI)
│           ├── state/                   # State repositories, state reducer, state delta applier, snapshot manager
│           ├── memory/                  # Memory store, knowledge store, belief provenance store, open question store, decay & lifecycle
│           ├── session/                 # Retry orchestrator (Full/Decision/Expression/Edit/Switch), branch manager, rollback
│           ├── providers/               # ModelAdapter interface, OpenRouter (OpenAI-compatible) + Google AI Studio + MockAdapter, EmbeddingProvider, rate/retry guards
│           ├── prompts/                 # Modular prompts (core/, presets/, extensions/ cho DeepSeek & Gemma), Prompt Registry & versioning
│           ├── policies/                # Data-driven YAML policies (authority, action_registry, perception_rules, decision_rules, validation_rules, acc_profiles/)
│           ├── characters/              # Character Packs (alice/, bella/, celine/ -> SOUL.md, VOICE.md, PROFILE.yaml, BOUNDARIES.yaml, APPRAISAL.yaml, SKILLS/)
│           ├── worlds/                  # World definitions (locations.json, objects.json, initial_state.json, relationships.json, lorebook.json)
│           ├── lorebooks/               # Level 8 ACC unified lorebooks (global/, worlds/, characters/)
│           ├── knowledge/               # Level 7 Cognitive Knowledge Base (ontology/, genres/, psychology/, situations/, culture/vi-VN/, examples/, procedures/, styles/, policies/, retrieval/, schemas/, indexes/)
│           ├── rendering/               # Output renderers (classic_rp_renderer, novel_renderer, structured_renderer)
│           ├── observability/           # Trace recorder, context inspector, metrics & structured logging
│           └── tests/                   # 15 simulation test suites, cognitive_knowledge/ (held-out L7), ACC (injection_tests/, prompt_compiler_tests/, branch_context_tests/), golden 3-turn fixture, ablation runner, model regression tests
├── frontend/
│   ├── package.json
│   └── src/
│       ├── app/                         # Next.js App Router shell, router, providers
│       ├── features/                    # Level 9 feature modules (library, sessions, roleplay, composer, world-map, characters, journal, inventory, creator, advanced-context, settings)
│       ├── presentation/                # Dual presentation renderers (shared/, adventure/, story/)
│       ├── components/                  # Reusable UI components (shadcn/ui + Lucide + React Flow graph views)
│       ├── design-tokens/               # Adventure (#10151E / Be Vietnam Pro) & Story (#211814 / Noto Serif) tokens
│       ├── lib/                         # openapi-fetch client, generated schema types, SSE consumer
│       ├── stores/                      # Zustand UI stores (mode, preferences, branch state)
│       ├── schemas/                     # Zod form validation schemas
│       ├── tests/                       # Vitest unit tests & Playwright E2E tests
│       └── plugins/                     # Release B FULL extension points (assets, gameplay, cinematic, audio)
├── Makefile                             # Lệnh dev, test, codegen OpenAPI->TS, lint, benchmark
└── docker-compose.yml                   # Tùy chọn chạy self-host đóng gói backend + frontend
```

---

## 5. Quyết định kiến trúc & Trade-offs

### 5.1. Tại sao chọn SQLite + Copy-on-Fork + FTS5 + sqlite-vec thay vì PostgreSQL / Chroma / Neo4j ở V1?
1. **Tính nguyên tử khi Rollback & Branching (`Copy-on-Fork`):** Khi người dùng bấm **Regenerate** hoặc chuyển nhánh (`v100-C` → `v100-A`), toàn bộ trạng thái thế giới, ký ức mới thêm, câu hỏi đã giải đáp và chỉ mục vector phải cô lập tuyệt đối. Với **Copy-on-Fork trong 1 SQLite ACID transaction**, mọi bảng và chỉ mục đều gắn `branch_id` riêng cho từng nhánh nên lọc `WHERE branch_id = :active_branch_id` không bao giờ để lọt "ký ức ma" từ nhánh cũ.
2. **Zero-Ops & Local-First:** Không cần cài đặt Docker PostgreSQL, Qdrant/Chroma hay Neo4j trên `VietRP-Server`. Đồ thị `Location Graph` và `Social Graph` trong game roleplay có kích thước nhỏ (hàng chục đến vài trăm nút), xử lý bằng thuật toán đồ thị trong Python nhanh hơn nhiều lần so với query qua mạng tới Graph DB.
3. **Đường nâng cấp rõ ràng lên V2:** Toàn bộ truy cập lưu trữ đều đi qua tầng Repository trong `state/` và `memory/`. Khi chuyển sang dịch vụ web nhiều người dùng (multi-tenant), chỉ cần triển khai adapter PostgreSQL + `pgvector` + `tsvector` mà không phải viết lại logic mô phỏng.

### 5.2. Tại sao tự xây Custom Roleplay Kernel & dùng Native Schema thay vì fork harness có sẵn?

Các agent harness mã nguồn mở được thiết kế cho vòng lặp tác vụ tự do (`LLM → Tool Call → Tool Result → LLM lặp lại cho đến khi xong`), điều này **xung đột trực tiếp** với giới hạn cứng `<= 2 LLM API Calls / Generation` và nhu cầu giữ World State làm nguồn sự thật. Đồng thời, các schema bên ngoài như SillyTavern/char-v2 thiên về nhồi prompt tự do thay vì cấu trúc `DecisionProfile` + `LocationGraph` + `AddressRuleEdge`. Vì vậy V1 chọn **xây Custom Roleplay Kernel với Native Schema** nhưng kế thừa có chọn lọc **11 thành phần thiết kế** từ hệ sinh thái hiện có:

| Module / Ý tưởng kế thừa | Nguồn tham khảo | Giá trị mang lại cho Roleplay Harness V1 |
|---|---|---|
| **Plugin Registry** | DeepSeek Harness | Cho phép bật/tắt các subsystem (`Memory`, `Narrative`, `Temporal`) qua event mà không sửa lõi Kernel. |
| **Lifecycle Hooks** | Claude Code | Chuẩn hóa 8 điểm chèn logic cục bộ (`before_cognition` → `after_commit`) bảo đảm không vượt 2 API calls. |
| **Model Adapter** | DeepSeek Harness | Tách rời logic thế giới khỏi nhà cung cấp model (`Model Agnostic`). |
| **Prompt Registry** | Hermes Agent | Quản lý template và đánh phiên bản `prompt_versions` để phục vụ cache và kiểm tra tương thích khi Retry. |
| **Policy Engine** | Gemini CLI | Lọc trước danh sách hành động hợp lệ theo trạng thái từng nhân vật trước khi đưa vào prompt DeepSeek. |
| **Procedural Memory (`Skills`)** | Hermes Agent | Lưu các thói quen hành vi tái sử dụng (`nấu ăn`, `an ủi`, `tranh luận`) thay vì để DeepSeek suy diễn lại từ đầu. |
| **Context Inspector** | OpenClaw | Kiểm tra chính xác từng khối context đã nạp cho từng LLM để debug lỗi rò rỉ nhận thức. |
| **Context Compaction** | OpenClaw, Claude Code | Nén hội thoại/ký ức cũ theo tầng ưu tiên `L0–L4` nhưng vẫn giữ ACL nghiêm ngặt. |
| **Session Checkpoints** | Claude Code | Mô hình hóa `S0`, `S1`, `S2`, `S3` phục vụ Retry không cộng dồn và Branching. |
| **Native Card Compilation** | Tham khảo SillyTavern (tách sang plugin hậu-V1) | Học khái niệm Character Pack & Lorebook có trigger nhưng chuẩn hóa thành Native Schema riêng của V1; importer ngoài để thành plugin sau V1. |
| **Trace Recorder** | Agent Harness | Ghi vết đầy đủ từ input → đề xuất DeepSeek → điểm Utility AI → hành vi chọn → kiểm duyệt Gemma. |

### 5.3. Yêu cầu phần cứng tham chiếu (Khớp cấu hình `VietRP-Server`)

| Mức cấu hình | CPU / RAM | GPU / VRAM | Mô hình vận hành tương ứng |
|---|---|---|---|
| **Baseline Thực tế (`VietRP-Server` / V0.1)** | **4 vCPU, 7.7 GiB RAM** (`Python 3.11.2`) | **Không có GPU** | Model Cognition qua **OpenRouter** + Gemma qua **Google AI Studio**; Embedding mặc định **`multilingual-e5-small` ONNX INT8** (~120 MB RAM) hoặc bật công tắc **Google Embedding API**; dùng Deterministic Validator, chưa nạp Local NLI. |
| **Mở rộng (Local NLI Post-Benchmark)** | CPU 8+ cores, RAM 16 GB | GPU 6–8 GB VRAM (tùy chọn) | Bật thêm `BAAI/bge-m3` hoặc Local NLI `mDeBERTa-v3` ONNX khi kết quả Ablation Benchmark xác nhận cần chặn thêm sycophancy bằng ML. |
