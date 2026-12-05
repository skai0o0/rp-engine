# Đặc tả Kỹ thuật & Kiến trúc: Roleplay Harness V1

> **Tên hệ thống:** Stateful Multi-Agent Roleplay Harness V1 (`RoleplayHarness`)  
> **Phạm vi bản đặc tả:** V1 Local-First / Self-Host (1 User · N Characters · 2 LLM API Calls / Generation)  
> **Tài liệu nguồn:** Phác thảo kiến trúc 75 trang (tài liệu thiết kế gốc cục bộ).

---

## 1. Tổng quan hệ thống

**Stateful Multi-Agent Roleplay Harness V1** là một engine mô phỏng nhập vai nhóm nhiều nhân vật theo hướng **Stateful · Data-driven · Event-driven · Multi-agent**, được thiết kế để khắc phục các lỗi kinh điển của chatbot roleplay thông thường (lẫn tính cách, đọc suy nghĩ người chơi, toàn tri, mất nhất quán trạng thái khi hội thoại dài, thiên vị lượt nói và sycophancy của model nhỏ).

### Luận điểm thiết kế cốt lõi

> *Không xây một System Prompt khổng lồ để ép LLM tự nhớ và tự mô phỏng cả thế giới; thay vào đó, xây một **thế giới có cấu trúc dữ liệu thật sự** (Database & State Engine là nguồn sự thật), giải quyết mọi bài toán định lượng và luật bất biến bằng code/thuật toán local, và chỉ sử dụng LLM cho những phần thuật toán truyền thống khó làm tốt (hiểu ngữ nghĩa–tâm lý và diễn xuất ngôn ngữ tự nhiên).*

### Thông số mục tiêu của V1

| Thuộc tính | Giá trị chuẩn hóa V1 |
|---|---|
| Mô hình tương tác | `1 User · N Characters` (khởi đầu kiểm thử với 1 User + 3 NPC) |
| Vai trò LLM | **Cognition:** GLM-5.3-Flash ưu tiên cao; GPT-OSS 20B/120B và DeepSeek V4.1 Flash 1017 ưu tiên trung; Qwen4-35B-A3B ưu tiên thấp (backlog). **Expression:** Gemma 4 31B IT mặc định, Gemma 4 26B A4B IT tùy chọn. Chọn một model mỗi vai trò theo [ADR-002](06-ADR.md#adr-002-thu-gọn-llm-provider-về-openrouter--google-ai-studio--mockadapter). |
| Ngân sách API mỗi lượt tạo phản hồi | **`<= 2` LLM API Calls / Generation** (tối đa 1 Cognition + 1 Expression; không tự gọi LLM lần 3 khi lỗi) |
| Bộ ra quyết định (Decision Engine) | **Local Computation (`0` API Call)**: `Utility AI + BDI + Rule-based Constraints + Social Arbiter` |
| Hệ thống lưu trữ & truy xuất | **Local-First Single DB**: `SQLite 3 (WAL)` + `FTS5` + `sqlite-vec` (Versioned World Persistence + Hybrid RAG) |
| Kiến trúc mã nguồn | **Modular Monolith** (`Python 3.11+` FastAPI backend + `TypeScript` Next.js frontend) |

### 5 trụ cột nhận thức của thế giới mô phỏng

1. **World State:** Điều *đang xảy ra* ở thực tại (vị trí, đồ vật, cửa đóng/mở, đồng hồ thế giới, hoạt động).
2. **Memory Store:** Điều *đã xảy ra* mà nhân vật trải qua hoặc tiếp nhận (có suy giảm trí nhớ theo thời gian nhưng không xóa `Event Store`).
3. **Knowledge State:** Điều nhân vật *biết* (có kiểm soát quyền truy cập `Knowledge ACL` và nguồn gốc thông tin `Information Provenance`).
4. **Belief State:** Điều nhân vật *tin* (tách bạch với sự thật khách quan — hỗ trợ hiểu lầm, tin đồn, lời nói dối).
5. **Open Question Store:** Điều nhân vật *muốn biết* (tạo động lực chủ động đặt câu hỏi xuyên suốt nhiều lượt).

---

## 2. 14 Nguyên tắc bất biến của Harness

Mọi module, plugin, prompt và schema trong `RoleplayHarness` phải tuân thủ tuyệt đối **14 nguyên tắc bất biến** sau:

| # | Nguyên tắc | Ý nghĩa kỹ thuật bắt buộc |
|---|---|---|
| 1 | **State First** | Database & State Engine là nguồn sự thật duy nhất (`Single Source of Truth`), không phải văn bản lời thoại của LLM. |
| 2 | **Deterministic First** | Bất kỳ bài toán nào truy vấn DB được, tính bằng công thức được, hoặc kiểm bằng logic được đều xử lý bằng hard code, không giao cho LLM. |
| 3 | **Data Driven** | Quy tắc hành vi, trọng số quyết định, xưng hô, biên giới và hồ sơ nhân vật nằm trong cấu hình (YAML/JSON), không hard-code kịch bản theo tên nhân vật. |
| 4 | **Character Agency** | Mỗi nhân vật có quyền tự quyết thông qua Decision Model và biên giới cá nhân; User và NPC không tự ý điều khiển ý chí tự nguyện của nhau. |
| 5 | **Perception Isolation** | Nhân vật chỉ được phản ứng với thông tin nằm trong phạm vi nhận thức vật lý, chú ý và quyền truy cập tri thức của chính mình. |
| 6 | **Thought ≠ Speech** | Suy nghĩ riêng tư, cảm xúc nội tại và ý định chưa thực hiện không bao giờ được truyền hoặc phát tán như lời nói công khai. |
| 7 | **Belief ≠ Truth** | Lời khai của User/NPC tạo ra `Belief` (niềm tin có độ tin cậy), không mặc nhiên trở thành `World Fact` (sự thật thế giới). |
| 8 | **Intention ≠ Outcome** | Ý định hoặc hành động thử thực hiện (`attempted`) không bảo đảm thành công; `Action Resolution` xác định kết quả cuối cùng. |
| 9 | **Retrieval ≠ Permission** | Truy xuất được từ vector/lexical RAG không đồng nghĩa nhân vật được phép biết; mọi ứng viên phải qua tiền lọc `Knowledge ACL` trước khi xếp hạng. |
| 10 | **Expression ≠ Decision** | Gemma (Expression Model) có quyền sáng tạo câu chữ, cử chỉ biểu cảm nhưng tuyệt đối không được đảo ngược quyết định hay tự sửa state từ Decision Model. |
| 11 | **Retry ≠ Continuation** | Mọi thao tác Retry / Regenerate đều khôi phục từ snapshot (`S0`, `S1`, hoặc `S2`) và mở nhánh dòng thời gian mới; tuyệt đối không cộng dồn state. |
| 12 | **Commit After Validation** | Chỉ `State Delta` đã vượt qua `Validation Engine` mới được ghi nhận thành `World Version N+1`. |
| 13 | **Model Agnostic** | Model Cognition và model Gemma cho Expression có thể thay qua `ModelProfile` và `ModelAdapter`; bản sắc, ký ức và trạng thái thế giới thuộc về Engine, không thuộc về trọng số hay session của LLM. |
| 14 | **Fixed API Budget** | Runtime kiểm soát chặt ngân sách `<= 2` LLM API calls cho mỗi lần generation; lỗi ở bước Expression xử lý cục bộ hoặc hủy lượt, không tự sinh LLM call thứ 3. |

---

## 3. Phân quyền 6 tầng (Authority Hierarchy)

Kiến trúc tách bạch thẩm quyền rõ ràng giữa 6 thực thể để loại bỏ tình trạng LLM "vừa đá bóng vừa thổi còi":

| Tầng | Thành phần | Thẩm quyền chính thức | Trách nhiệm & Giới hạn |
|---|---|---|---|
| 1 | **Engine Kernel** | *Execution Authority* | Kiểm soát vòng đời 12 chặng, API budget, transaction, snapshot, branch và quyền thực thi hook/plugin. |
| 2 | **World State** | *Reality Authority* | Xác định điều gì thực sự tồn tại và đã xảy ra (vị trí, đồ vật, đồng hồ, quan hệ, lịch sử sự kiện). |
| 3 | **Model Cognition** | *Cognitive Proposal Authority* | Hiểu ngữ nghĩa đầu vào, mô phỏng tâm lý, đề xuất sự kiện, cập nhật niềm tin và `candidate_actions` kèm điều kiện/bằng chứng. Không có quyền ghi state trực tiếp. |
| 4 | **Decision Model** | *Behavioral Authority* | Lọc ràng buộc cứng/mềm, chấm điểm `Utility AI`, điều phối nhóm qua `Social Arbiter`, giải quyết hành động và xuất `Execution Contract`. |
| 5 | **Gemma** | *Expressive Authority* | Diễn xuất lời thoại tiếng Việt, hành động bề mặt, biểu cảm và độc thoại nội tâm bám sát `Execution Contract`. Không nhận Raw User Input, không thay đổi mục tiêu/kết quả. |
| 6 | **Validation Engine** | *Commit Gate* | Xác thực schema, bước kế hoạch, quyền nhận thức, nhân quả và ngữ nghĩa trước khi cho phép `Transaction Commit`. |

---

## 4. Danh mục tài liệu đặc tả & Hướng dẫn đọc

Bộ đặc tả kỹ thuật được tổ chức thành **10 tài liệu chuyên sâu** theo thứ tự từ hạ tầng công nghệ, vòng đời, schema, quyết định kiến trúc (ADR), ngân hàng định lượng, tầng tri thức diễn giải Level 7, điều khiển context nâng cao Level 8 đến lớp UX/UI & Presentation Level 9 (**toàn bộ đặc tả Full-Stack Server Level 1–8 + Client Level 9 đã hoàn chỉnh**):

| STT | Tài liệu | Nội dung chính | Đối tượng sử dụng chính |
|---|---|---|---|
| 01 | [01-TECH-STACK.md](01-TECH-STACK.md) | Kiến trúc Local-First (`127.0.0.1`), tech stack Python 3.11+ (`FastAPI` + `Pydantic v2` + `SQLite/FTS5/sqlite-vec` Copy-on-Fork + `multilingual-e5-small` ONNX) & TypeScript (`Next.js`), OpenRouter + Google AI Studio adapters và cấu trúc monorepo 20 module. | Tech Lead, Backend/Frontend Engineer |
| 02 | [02-ARCHITECTURE-AND-LIFECYCLE.md](02-ARCHITECTURE-AND-LIFECYCLE.md) | Đặc tả chi tiết Phase A (`World Compiler` native), Phase B (pipeline 7 chặng / 12 lifecycle stages / 8 local hooks), nhập liệu 2 chế độ, Local Repair + Strict Abort, `Event Bus`, `State Reducer`, Checkpoint `S0–S3` và Copy-on-Fork Branching. | System Architect, Core Engine Engineer |
| 03 | [03-DATA-MODELS-AND-SCHEMAS.md](03-DATA-MODELS-AND-SCHEMAS.md) | 15 logical stores, quy tắc định kiểu dữ liệu, toàn bộ `Pydantic v2` / JSON contracts (`ParsedUserInput`, `CognitiveProposal`, `ExecutionContract`, `ExpressionOutput`, `TurnRecord`...), SQLite DDL (`FTS5`, `vec0` dynamic dim) và FastAPI REST/Safe SSE API. | Backend Engineer, DB Architect, Frontend Dev |
| 04 | [04-PROMPTS-POLICIES-AND-CONFIG.md](04-PROMPTS-POLICIES-AND-CONFIG.md) | Phân tách 5 lớp quản trị, ma trận trách nhiệm đầy đủ 45 module, đặc tả system prompt cho Cognition & Expression, cấu trúc context 5 khối tối ưu caching, YAML policy schemas và Native Character Pack (`SOUL/VOICE/SKILLS`). | AI/Prompt Engineer, Game Designer |
| 05 | [05-TESTING-BENCHMARKS-AND-ROADMAP.md](05-TESTING-BENCHMARKS-AND-ROADMAP.md) | Bộ 15 bài Simulation Tests (+ 16 nhóm test Level 7 + 11 ca ACC + 13 test Client Level 9), kịch bản hồi quy vàng 3 lượt, Ablation Benchmark, `V0.1 Vertical Slice`, Server Roadmap **9 Phase (51 hạng mục)** & Client Roadmap **Release A/B (Phase 01–08)**. | QA Engineer, AI Researcher, PM/Dev Team |
| 06 | [06-ADR.md](06-ADR.md) | Nhật ký **12 quyết định kiến trúc** đã chốt (`ADR-001` → `ADR-012`) cho hạ tầng `VietRP-Server` (`4 vCPU · 7.7 GiB RAM · Python 3.11+`), provider, Copy-on-Fork, native schema, repair/abort, bảo mật, Level 7, ACC và Level 9 UX/UI. | Toàn bộ nhóm kỹ thuật |
| 07 | [07-QUANTITATIVE-BANK.md](07-QUANTITATIVE-BANK.md) | **Ngân hàng Định lượng *(Living Draft — sẽ tiếp tục bổ sung & chỉnh sửa thêm)*:** 15 phần (`I → XV`, mục `1 → 59`), các công thức, thang đo, ngưỡng, `Question Bank` 34 mẫu, `Master Configuration V1` (`engine.config.yaml`) và bộ định lượng tối thiểu. | Core Engine, AI/Decision, Balancing Engineer |
| 08 | [08-LEVEL7-COGNITIVE-KNOWLEDGE.md](08-LEVEL7-COGNITIVE-KNOWLEDGE.md) | **Level 7 — Cognitive Knowledge & Interpretation Engine (`Design Draft 0.1`):** Kiến trúc tri thức 8 tầng (`L0–L7`), Ontology, Genrebook, Situationbook, Psychologybook/Appraisal Engine, Vietnamese Culturebook, Contrastive Examplebook, Policybook, `INT001–INT012` và hợp đồng tích hợp. | AI/NLP Engineer, World Designer, Core Architect |
| 09 | [09-LEVEL8-ADVANCED-CONTEXT-CONTROL.md](09-LEVEL8-ADVANCED-CONTEXT-CONTROL.md) | **Level 8 — Advanced Context Control (`ACC`, opt-in):** Hợp nhất System Prompt mở rộng (`core/presets/extensions`), Lorebook & Author's Note, Unified Injection Registry, Two-Stage Prompt Compiler, Prompt Inspector và 11 ca kiểm thử ACC (hoàn thiện phạm vi server-side). | Power-User UX, Prompt/Context Engineer |
| 10 | [10-LEVEL9-UX-UI-PRESENTATION.md](10-LEVEL9-UX-UI-PRESENTATION.md) | **Level 9 — RP Lab UX/UI & Presentation Layer (`Design Draft 1.0`):** 1 Engine + 2 Presentation Modes (`Adventure` / `Story`), Design Tokens, 14 Read Models, Visibility ACL (`Player / Author / Debug`), Release A (`Code-only MVP: Phase 01–04`) & Release B (`FULL: Phase 05–08`). | Frontend Engineer, Product Designer, Full-Stack Lead |

Để chạy bản đã triển khai, xem [README dự án](../README.md) và [phạm vi thực thi V0.1](11-V01-IMPLEMENTATION.md). Các tài liệu 01–10 mô tả kiến trúc đích; những phần ngoài lát cắt V0.1 vẫn là đặc tả.

### Thứ tự đọc đề xuất

1. **Nắm quyết định đã chốt & bối cảnh hạ tầng:** Đọc tài liệu này → [06-ADR.md](06-ADR.md).
2. **Bắt đầu nhanh cho kỹ sư triển khai:** Đọc [01-TECH-STACK.md](01-TECH-STACK.md) → [02-ARCHITECTURE-AND-LIFECYCLE.md](02-ARCHITECTURE-AND-LIFECYCLE.md) → [03-DATA-MODELS-AND-SCHEMAS.md](03-DATA-MODELS-AND-SCHEMAS.md).
3. **Thiết kế prompt, rule, định lượng, tri thức Level 7 & ACC Level 8:** Đọc mục Phân quyền ở trên → [04-PROMPTS-POLICIES-AND-CONFIG.md](04-PROMPTS-POLICIES-AND-CONFIG.md) → [07-QUANTITATIVE-BANK.md](07-QUANTITATIVE-BANK.md) → [08-LEVEL7-COGNITIVE-KNOWLEDGE.md](08-LEVEL7-COGNITIVE-KNOWLEDGE.md) → [09-LEVEL8-ADVANCED-CONTEXT-CONTROL.md](09-LEVEL8-ADVANCED-CONTEXT-CONTROL.md).
4. **Thiết kế giao diện Dual Presentation & Lập kế hoạch Release:** Đọc [10-LEVEL9-UX-UI-PRESENTATION.md](10-LEVEL9-UX-UI-PRESENTATION.md) → [05-TESTING-BENCHMARKS-AND-ROADMAP.md](05-TESTING-BENCHMARKS-AND-ROADMAP.md).
