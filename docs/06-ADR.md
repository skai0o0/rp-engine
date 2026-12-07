# 06. Architecture Decision Records (ADR — Roleplay Harness V1)

Tài liệu này lưu lại **12 quyết định kiến trúc đã chốt** cho **Roleplay Harness V1** trên hạ tầng thực tế `VietRP-Server` (`Linux x86_64 · 4 vCPU · 7.7 GiB RAM · không GPU · Python 3.11.2 · Node.js + pnpm`), làm chuẩn tham chiếu cho toàn bộ quá trình cài đặt và kiểm thử.

---

## Tổng hợp nhanh 12 ADR

| Mã | Chủ đề | Quyết định đã chốt | Trạng thái |
|---|---|---|---|
| **ADR-001** | Chiến lược triển khai & MVP | **Vertical Slice First (`Milestone V0.1`)** trước khi đắp Phase 4–6 | Đã chốt |
| **ADR-002** | Kết nối inference và Model Profiles | **OpenRouter** cho Cognition, Expression và pilot Decision. Google AI Studio chỉ dùng khi thí nghiệm bật riêng. | Cập nhật 07/12/2026 |
| **ADR-003** | Tài nguyên Local ML & Runtime | **`Python 3.11+`**, **`multilingual-e5-small` ONNX INT8** (hoặc Google Embedding API), hoãn Local NLI nặng | Đã chốt |
| **ADR-004** | Lưu trữ Branching & Rollback | **Copy-on-Fork** trong cùng SQLite ACID transaction | Đã chốt |
| **ADR-005** | Schema Thế giới & Nhân vật | **Native Schema thiết kế riêng** cho `Roleplay Harness V1` (bỏ legacy importer khỏi lõi V1) | Đã chốt |
| **ADR-006** | Cơ chế nhập liệu & Chống đọc suy nghĩ | **Song song 2 chế độ:** `Structured RP Composer` + `Free-Text Delimiter Parser` | Đã chốt |
| **ADR-007** | Xử lý lỗi Validation của Gemma (≤ 2 Calls) | **Local Repair** (lỗi cú pháp nhẹ / thought leak cô lập) + **Strict Abort** kèm 1-click Expression Retry | Đã chốt |
| **ADR-008** | Giao diện Web & Streaming | **Workbench 2 cột + Safe SSE** (chỉ hiển thị lời thoại sau khi qua `Validation Engine`) | Đã chốt |
| **ADR-009** | Mô hình truy cập & Bảo mật Self-Host | **Bind `127.0.0.1` mặc định** (localhost / SSH tunnel / Tailscale), API key chỉ ở `.env` backend | Đã chốt |
| **ADR-010** | Tích hợp Tầng Level 7 (Cognitive Knowledge) | **Phase 7 trong Modular Monolith** (0 LLM call thêm, budget nằm trong 8.000 token DeepSeek, tách `reference_ids` vs `evidence_ids`, seed 100–200 record sau V0.1) | Đã chốt |
| **ADR-011** | Tích hợp Tầng Level 8 (Advanced Context Control / ACC) | **Phase 8 opt-in (`Automatic` mặc định)**, 0 LLM call thêm, tách prompt `core/presets/extensions`, bộ đếm gắn `branch_id` Copy-on-Fork | Đã chốt |
| **ADR-012** | Tích hợp Tầng Level 9 (UX/UI & Presentation Layer) | **1 Engine · 2 Presentation Modes (`Adventure` / `Story`)**, `Presentation Service + Visibility Resolver` tại server, `Next.js` + Design Tokens, **Release A (Code-only MVP) → Release B (FULL)** | Đã chốt |

---

## ADR-001: Chiến lược triển khai Vertical Slice First (`Milestone V0.1`)

- **Bối cảnh:** Kiến trúc mục tiêu gồm 7 Phase (40 hạng mục) và chứa 4 giới hạn kỹ thuật chưa từng được benchmark trên các profile Cognition và Expression đã chọn. Nếu xây tuần tự từ dưới lên toàn bộ Phase 0–4 mới gọi thử LLM thật, rủi ro phát hiện trễ lệch schema, chi phí token hoặc sycophancy sẽ rất lớn.
- **Quyết định:** Triển khai **Vertical Slice (`Milestone V0.1`)** trước: gom phần cốt lõi của Phase 0–3 (`Turn Lifecycle`, `APIBudgetGuard`, `Snapshot/Branch`, `Input Thought Filter`, `Location Graph & Perception`, `Utility AI + Social Arbiter`, `Execution Contract`, `Validation Engine`) + kịch bản vàng 3 lượt (`Alice / Bella / Celine / User`) + Web Workbench 2 cột tối giản chạy thật với một profile Cognition và một profile Gemma theo ADR-002 để đo đạc sớm, sau đó mới hoàn thiện đầy đủ Phase 4–6.
- **Phương án đã loại:** (1) *Bottom-Up Engine-First* (chậm nhận phản hồi thực tế từ LLM thật); (2) *CLI Benchmark Only* (thiếu công cụ quan sát tương tác & composer trực quan).
- **Hệ quả:** Có môi trường kiểm thử end-to-end thật rất sớm; cần bảo vệ ranh giới module sạch ngay từ V0.1 để không tạo nợ kỹ thuật khi mở rộng `Memory Lifecycle`, `DES` và `Narrative Director`.

---

## ADR-002: Thu gọn LLM Provider về OpenRouter + Google AI Studio + MockAdapter

> **Cập nhật ngày 07/12/2026.** [Hợp đồng gateway trong Product Intent](../PRODUCT_INTENT.md#gateway-inference) thay thế lựa chọn gateway và xác thực trong quyết định lịch sử bên dưới. Cấu hình chuẩn dùng chung `OPENROUTER_API_KEY`. Cognition giữ các profile OpenRouter. Expression mặc định dùng `google/gemma-4-31b-it`, với `google/gemma-4-26b-a4b-it` là tùy chọn. Hai chặng dùng Chat Completions. Pilot Decision dùng Decisions API qua adapter riêng. ONNX/hash tiếp tục chạy local. Google AI Studio chỉ được chọn rõ ràng cho thí nghiệm Expression hoặc embedding.

- **Bối cảnh:** Cần giữ `Model Agnostic` qua `ModelAdapter`, nhưng hỗ trợ quá nhiều backend (Ollama, vLLM, gateway ngoài...) ngay ở V1 làm phình mã nguồn và phức tạp hóa kiểm thử.
- **Quyết định:** Giữ **2 provider tích hợp thật** sau `ModelAdapter`: OpenRouter (OpenAI-Compatible) và Google AI Studio (`google-genai`). Giữ `MockAdapter` cho test offline/CI. API key và endpoint vẫn do backend cấu hình riêng theo provider.

  | Vai trò | Model ID theo provider | Ưu tiên / lựa chọn | Phạm vi |
  |---|---|---|---|
  | Cognition · OpenRouter | `z-ai/glm-5.3-flash` | **Cao** | Test đầu tiên; ứng viên mặc định sau khi qua benchmark. |
  | Cognition · OpenRouter | `openai/gpt-oss-20b`, `openai/gpt-oss-120b` | **Trung** | Cả hai thuộc phạm vi hỗ trợ V0.1, dùng để đối chiếu tool calling và chi phí. |
  | Cognition · OpenRouter | `deepseek/deepseek-v4.1-flash-1017` | **Trung** | Thuộc phạm vi hỗ trợ V0.1; baseline so sánh chất lượng và chi phí. |
  | Cognition · OpenRouter | `qwen/qwen4-35b-a3b` | **Thấp** | Backlog ngoài phạm vi bắt buộc V0.1; ca kiểm chứng khả năng bổ sung các model Qwen4 sau này. |
  | Expression · Google AI Studio | `gemma-4-31b-it` | **Mặc định** | Gemma 4 31B IT, writer chính. |
  | Expression · Google AI Studio | `gemma-4-26b-a4b-it` | **Tùy chọn** | Gemma 4 26B A4B IT, cấu hình thay thế writer; không đổi `ExecutionContract`/`ExpressionOutput`. |

  - **`ModelProfile` theo model ID + provider/route:** khai báo khả năng thinking, effort/budget, sampling và chế độ output đã xác minh. Adapter ánh xạ tham số và chuẩn hóa output về `CognitiveProposal`/`ExpressionOutput`; engine không phụ thuộc vào chuỗi reasoning nội bộ hay định dạng riêng của provider.
  - **Priority chỉ là thứ tự tích hợp và kiểm thử**, không phải chuỗi fallback. Chọn đúng một model mỗi vai trò trước generation: tối đa một call Cognition và một call Expression, không tự đổi model hoặc gọi thêm để sửa JSON hay tiếp tục tool loop.
- **Phương án đã loại:** Hỗ trợ đa gateway/local vLLM/Ollama ngay từ V1 hoặc đi qua một proxy ngoài duy nhất.
- **Hệ quả:** Thêm hoặc đổi model qua profile và adapter, không đổi Decision Engine hay schema nghiệp vụ. Các cặp model/route phải được kiểm chứng capability và kiểm thử với payload thật trước khi bật.

---

## ADR-003: Local ML Gọn Nhẹ cho VPS (`4 vCPU · 7.7 GiB RAM · No GPU · Python 3.11+`)

- **Bối cảnh:** Máy chủ chạy trực tiếp là `VietRP-Server` (`Python 3.11.2`, `4 vCPU`, `7.7 GiB RAM`, không có GPU). Nạp đồng thời `BAAI/bge-m3` + Local NLI `mDeBERTa-v3` bằng ONNX CPU sẽ ngốn 2–3 GB RAM và làm tăng độ trễ đáng kể.
- **Quyết định:**
  1. Chuẩn hóa runtime tối thiểu từ **`Python 3.11+`** (tương thích trực tiếp với môi trường máy chủ, không ép `3.12+`).
  2. Tầng embedding mặc định dùng **Local ONNX INT8 `intfloat/multilingual-e5-small`** (384 chiều) từ cache. Nếu thiếu SDK hoặc trọng số, backend dùng profile hash cục bộ 256 chiều. Có thể cấu hình **Google AI Studio Embedding API** (`gemini-embedding-001`). Bảng `memory_index_scopes` ghi provider, model và số chiều thực tế.
  3. **Hoãn Local NLI nặng ở Vertical Slice (`semantic_classifier.enabled: false` mặc định):** Dùng Deterministic Validator (`JSON Schema`, `plan_step_id`, `speech_act`, `AddressMatrix` pronoun check, `Knowledge ACL` leakage check) trước; chỉ bật ONNX NLI sau khi có số liệu Ablation Benchmark chứng minh nhu cầu.
- **Phương án đã loại:** Chạy full `bge-m3 + mDeBERTa-v3` ONNX CPU ngay từ đầu hoặc phụ thuộc 100% cloud embedding không có fallback local.
- **Hệ quả:** Giữ tổng RAM runtime nhẹ trên VPS 7.7 GiB RAM; cần ghi nhận rõ tỷ lệ lọt `sycophancy` trong giai đoạn V0.1 trước khi bật NLI.

---

## ADR-004: Copy-on-Fork Branching trong Một SQLite ACID Transaction

- **Bối cảnh:** Hệ thống cho phép **Retry (`Full`, `Decision`, `Expression`)**, **Edit User Input** và **Switch Response (Swipe)** ở bất kỳ lượt nào mà không cộng dồn state hoặc rò rỉ ký ức giữa các nhánh.
- **Quyết định:** Sử dụng mô hình **Copy-on-Fork trong cùng một SQLite ACID transaction**: khi rẽ nhánh mới từ `S0`, `S1` hoặc `S2`, Engine nhân bản các bản ghi trạng thái hiện hành (`world_states`, `locations`, `location_edges`, `characters`, `relationships`, `address_rules`, `activities`, `memories`, `memory_questions`, `memories_fts`, `memory_question_vecs`, `knowledge_records`, `belief_records`, `open_questions`) đến mốc fork sang `branch_id` mới. Mọi truy vấn runtime, `FTS5` và `sqlite-vec` chỉ lọc đơn giản bằng `branch_id = :active_branch_id` + `Knowledge ACL`.
- **Phương án đã loại:** *Lineage Chain (Copy-on-Write)* truy vấn đệ quy ngược lên nhánh cha kèm tombstone (tốn ít dung lượng hơn ở quy mô hàng nghìn lượt nhưng rất phức tạp và dễ sót lọc ở `FTS5` / `sqlite-vec`).
- **Hệ quả:** Cô lập nhánh tuyệt đối 100%, logic truy vấn đơn giản và an toàn; kích thước file SQLite tăng tuyến tính theo số nhánh được tạo (có thể bổ sung cơ chế dọn/nén nhánh cũ ở Phase 6 nếu cần).

---

## ADR-005: Schema Native Thiết kế Riêng (Không Legacy Importer trong Lõi V1)

- **Bối cảnh:** Bản phác thảo từng cân nhắc tương thích `SillyTavern Character Card V2 / Lorebook` hoặc chuẩn ngoài (`char-v2` / `world-v2`). Tuy nhiên các chuẩn cũ thiên về nhồi text vào prompt thay vì tách `DecisionProfile`, `AddressRuleEdge`, `LocationGraph` và `Question Bank`.
- **Quyết định:** Lõi V1 dùng **100% Native Schema thiết kế riêng** tối ưu cho `Roleplay Harness V1` (`characters/*/SOUL.md`, `VOICE.md`, `PROFILE.yaml`, `BOUNDARIES.yaml`, `SKILLS/`, `worlds/*.json`). Không xây importer cho SillyTavern hay định dạng legacy khác trong API/lõi V1 (nếu cần sẽ chỉ viết thành plugin/script chuyển đổi độc lập hậu-V1).
- **Phương án đã loại:** Duy trì song song hai mô hình dữ liệu hoặc nhúng importer SillyTavern vào `compiler/` và REST API lõi V1.
- **Hệ quả:** Schema sạch, khớp trực tiếp 1:1 với `Pydantic v2` và `World Compiler`; dữ liệu mẫu (Alice/Bella/Celine) được biên soạn trực tiếp theo chuẩn native.

---

## ADR-006: Nhập liệu Song song (Structured RP Composer + Free-Text Delimiter Parser)

- **Bối cảnh:** Model nhỏ thường nhầm suy nghĩ trong `(...)` hoặc hành động trong `*...*` thành lời nói công khai, nhưng bắt người chơi chỉ dùng form cấu trúc sẽ làm giảm sự tự nhiên khi test nhanh.
- **Quyết định:** Hỗ trợ **song song cả 2 chế độ** trên UI và trong `input/`:
  1. **`Structured RP Composer`:** Các block phân kênh rõ ràng (`Hành động`, `Suy nghĩ riêng` có khóa, `Lời nói`, `OOC`).
  2. **`Free-Text Delimiter Parser`:** Quy ước cục bộ rõ ràng: mọi đoạn trong `(...)` là `thought` bị **strip cục bộ trước cả Cognition lẫn Expression**; `*...*` được tách thành `action`/`expression`; `"..."` được tách thành `speech`; văn bản không đánh dấu mặc định gắn `modality: uncertain` để model Cognition phân giải theo ngữ cảnh chứ **không mặc nhiên coi là lời nói công khai**.
- **Phương án đã loại:** Chỉ ép dùng Structured Composer hoặc chỉ dựa vào Free-Text không quy ước.
- **Hệ quả:** Vừa tiện nhập liệu nhanh, vừa bảo vệ triệt để kênh `thought` của User ngay từ tầng Hard Code trước khi chạm vào bất kỳ LLM nào.

---

## ADR-007: Local Repair Có Giới Hạn + Strict Abort Kèm 1-Click Expression Retry

- **Bối cảnh:** Vì `APIBudgetGuard` khóa cứng `<= 2` LLM calls/generation, khi Gemma trả về output lỗi không được phép tự gọi LLM lần 3.
- **Quyết định:** Chia làm hai cấp xử lý tại `Validation Engine` & `Failure Handler`:
  1. **`Local Repair` (chỉ áp dụng cho lỗi cú pháp nhẹ / vi phạm cô lập):** Tự gỡ markdown fence thừa, vá lỗi JSON cú pháp nhỏ (trailing comma, thiếu ngoặc cuối), hoặc cắt bỏ segment `thought` bị rò rỉ cô lập mà không làm sai lệch `speech_act` của kế hoạch.
  2. **`Strict Abort` (áp dụng cho mọi lỗi ngữ nghĩa, sai `plan_step_id`, hoặc đảo ngược ý định như `refuse` → `accept`):** Hủy toàn bộ bản nháp, **tuyệt đối không commit state**, trả về chẩn đoán lỗi rõ ràng kèm nút **1-click Expression Retry** chạy lại đúng 1 call Gemma từ Checkpoint `S2`.
- **Phương án đã loại:** Strict Abort cho cả lỗi fence JSON vặt (tốn retry không đáng), hoặc tự sinh câu mẫu khô cứng để ép commit state (làm giảm chất lượng nhập vai).
- **Hệ quả:** Không bao giờ có trạng thái thế giới bẩn do lỗi diễn xuất; người chơi có trải nghiệm retry tức thì từ `S2` mà không mất công tính lại `S1`.

---

## ADR-008: Workbench 2 Cột + Safe SSE Streaming (Chỉ Hiện Thoại Sau Validation)

- **Bối cảnh:** Stream từng token thô của Gemma ra màn hình chat ngay lập tức mang lại rủi ro hiển thị câu chữ vi phạm (lộ suy nghĩ, đảo ý định) rồi phải thu hồi sau khi `Validation Engine` chạy ở cuối lượt.
- **Quyết định:**
  1. Thiết kế giao diện **Workbench 2 cột** ngay từ Vertical Slice:
     - **Cột trái:** `Group Chat` + `Message Renderer` + `Structured RP Composer` + thanh `Retry / Swipe / Edit Branch`.
     - **Cột phải:** `Live Inspector` gồm `World State`, `Emotion / Trust / Belief`, `Utility AI scores` và `Context & Trace Inspector`.
  2. **Safe SSE Streaming:** Trong lúc lượt đang chạy, backend stream các sự kiện tiến trình từng chặng (`INPUT_RECEIVED` → `COGNITION` → `SIMULATION` → `EXPRESSION` → `VALIDATION`) qua SSE. Văn bản phản hồi chỉ được render vào khung chat **sau khi vượt qua `Validation Engine` và commit `S3`**.
- **Phương án đã loại:** Token streaming trực tiếp chưa kiểm duyệt hoặc giấu toàn bộ Inspector sang trang debug tách biệt.
- **Hệ quả:** Không bao giờ nhấp nháy lời thoại lỗi trên UI; người dùng vừa thấy thanh tiến trình trực tiếp khi chờ 2 LLM calls, vừa debug được ngay nguyên nhân quyết định ở cột phải.

---

## ADR-009: Bảo mật Self-Host Cá nhân (`127.0.0.1` + Backend `.env` Only)

- **Bối cảnh:** Ứng dụng chạy trên `VietRP-Server` cho mục đích sử dụng và benchmark cá nhân.
- **Quyết định:**
  1. FastAPI và Next.js mặc định bind **`127.0.0.1`**, người dùng truy cập từ máy cá nhân qua localhost, SSH port forwarding hoặc mạng riêng Tailscale.
  2. Không xây dựng hệ thống đăng nhập, session cookie hay phân quyền multi-user trong V1.
  3. Toàn bộ API keys (`OPENROUTER_API_KEY`, `GOOGLE_AI_STUDIO_API_KEY`) chỉ lưu trong tệp `.env` phía backend, không bao giờ cấp qua API hay nhúng xuống bundle frontend.
- **Phương án đã loại:** Tự dựng Auth/JWT/Multi-user ngay ở V1.
- **Hệ quả:** Tốc độ phát triển nhanh, bề mặt tấn công nhỏ. Nếu sau này mở public ra Internet bắt buộc phải bổ sung lớp reverse-proxy auth hoặc Bearer token trước khi đổi bind sang `0.0.0.0`.

---

## ADR-010: Tích hợp Tầng Level 7 (Cognitive Knowledge & Interpretation Engine)

- **Bối cảnh:** Lõi V1 đã kiểm soát tốt thực tại (`World State`) và ký ức cá nhân (`Memory`), nhưng DeepSeek vẫn có nguy cơ hiểu sai hàm ý văn hóa/ngữ dụng tiếng Việt (`"Thôi, tùy anh."`, mỉa mai) hoặc đồng nhất dấu hiệu cảm xúc (đỏ mặt, im lặng) với sự đồng thuận hành động. Cần bổ sung kho tri thức diễn giải đa tầng (`08-LEVEL7-COGNITIVE-KNOWLEDGE.md`) mà không phá vỡ ràng buộc 2 LLM calls và tài nguyên VPS 7.7 GiB RAM.
- **Quyết định:**
  1. Đưa Level 7 thành **Phase 7** trong cùng **Modular Monolith** và cơ sở dữ liệu SQLite (`WAL + FTS5 + sqlite-vec`) sau `Milestone V0.1` (hoặc triển khai song song từ Phase 4+), khởi đầu bằng tập hạt giống **100–200 record `vi-VN` đã duyệt** trước khi mở rộng dần lên mục tiêu 3.365 record.
  2. **Không cộng thêm LLM call hay ngân sách token ngoài:** `Cognitive Knowledge Router` chạy local (`0` API call thêm) và dùng `600–1,200` reference input tokens trích **bên trong** ngân sách `8,000` input tokens của DeepSeek.
  3. **Cô lập nghiêm ngặt dữ liệu tham khảo và dữ kiện/quyền:** Tách biệt hoàn toàn `reference_ids` (khung tham chiếu từ `knowledge/`) với `evidence_ids` (sự kiện thật của lượt); `retrieved_text_is_instruction: false` (không nâng quyền văn bản truy xuất thành system prompt); `Boundary Resolver` độc lập tuyệt đối không suy ra quyền từ genre/cảm xúc/biểu cảm; giữ tập kiểm thử `tests/cognitive_knowledge/` tách khỏi chỉ mục retrieval.
- **Phương án đã loại:** Tách Level 7 thành service/database vector riêng, gọi thêm LLM dịch thuật trung gian, hoặc trì hoãn toàn bộ sang V2.
- **Hệ quả:** Tăng chiều sâu phân tích ngữ dụng tiếng Việt và giữ `Phase 0–3 / V0.1` gọn nhẹ để benchmark nhanh; `TurnMetadata` và `Character Pack` bổ sung sẵn hook `knowledge_version`, `retrieved_reference_ids` và `APPRAISAL.yaml` để mở rộng mượt mà sang Phase 7.

---

## ADR-011: Tích hợp Tầng Level 8 — Advanced Context Control (ACC)

- **Bối cảnh:** Người dùng nâng cao cần tùy chỉnh System Prompt mở rộng, Lorebook, Author's Note, Example Dialogue và điều kiện kích hoạt (`Automatic / Advanced / Expert`) giống các hệ sinh thái RP, nhưng không được phép phá vỡ `World State`, `Knowledge ACL`, `Execution Contract`, ngân sách `<= 2` LLM calls hay làm rò dữ liệu giữa các nhánh.
- **Quyết định:**
  1. Đưa ACC thành **Phase 8** hoàn thiện bộ tính năng phía server ([09-LEVEL8-ADVANCED-CONTEXT-CONTROL.md](09-LEVEL8-ADVANCED-CONTEXT-CONTROL.md)); mặc định tắt (`enabled: false`, `default_mode: automatic`) ở `Milestone V0.1`.
  2. **Chạy local 0 LLM calls thêm** với ngân sách tùy chọn (`1,000` Cognition / `800` Expression tokens) nằm **bên trong** `8,000` / `4,000` input tokens sẵn có; preview ở Inspector hoàn toàn local (`0` LLM call) và tự động redact thông tin mật/credentials.
  3. **Khóa ranh giới thẩm quyền và an toàn:** Chia prompt thành `core/` (Engine khóa), `presets/` và `extensions/`; tuyệt đối cấm user override core prompt (`allow_core_prompt_override: false`), cấm thực thi mã Python/JS tùy ý trong trigger (`allow_arbitrary_code_execution: false`) và giữ nguyên `Prompt Override ≠ State Override`.
  4. **Cô lập nhánh theo `Copy-on-Fork` (`ADR-004`):** Các bộ đếm `sticky_turns`, `cooldown_turns`, `activation_count` lưu trong `acc_branch_states` theo `branch_id` và chỉ commit khi generation hợp lệ; `Edit Cognition Prompt/Lore` làm mất hiệu lực `S1/S2`, còn `Edit Expression-only` có thể tái sử dụng `S2`.
- **Phương án đã loại:** Cho user thay thế toàn bộ raw System Prompt hoặc chèn biểu thức code tự do trong Lorebook trigger.
- **Hệ quả:** Đáp ứng đầy đủ nhu cầu power-user phía server mà vẫn giữ an toàn tuyệt đối cho các invariant cốt lõi của Engine.

---

## ADR-012: Tích hợp Tầng Level 9 — RP Lab UX/UI & Presentation Layer (Release A MVP + Release B FULL)

- **Bối cảnh:** Để biến Harness thành sản phẩm hoàn chỉnh cho cả người ưa gamification (RPG Sandbox / Life Sim) và người ưa đọc tiểu thuyết trực quan (Visual Novel) mà không nhân đôi backend hoặc làm rò rỉ dữ liệu bí mật xuống trình duyệt, cần chuẩn hóa lớp Presentation tách biệt hoàn toàn với World Truth (**Engine First, Presentation Second, Assets Last**).
- **Quyết định:**
  1. **Một Engine — Hai Presentation Modes (`Adventure Mode` & `Story Mode`):** Dùng chung một session, branch, timeline và Design System (`#10151E` / `Be Vietnam Pro` vs `#211814` / `Noto Serif`); chuyển mode chỉ cập nhật presentation preference trên client (`0` LLM call, không đổi state).
  2. **Presentation Service & Visibility Resolver ở phía Server:** Mọi Read Model (`SessionView`..`GenerationView`) đều được lọc quyền theo 3 scope độc lập (`Player` / `Author` / `Debug`) trước khi rời FastAPI; client chỉ gửi Intent kèm `client_request_id` (idempotency) và `expected_state_version`, không bao giờ tự mutate state chính thức.
  3. **Stack Frontend & Bảo mật (`ADR-008`, `ADR-009`):** Dùng **`Next.js` (App Router) + React 19 + TypeScript (strict) + Tailwind CSS + shadcn/ui + Lucide + Zustand + TanStack Query + React Hook Form + Zod + `openapi-typescript`**. API keys tuyệt đối nằm trong `.env` backend, không lưu plaintext trong `LocalStorage`.
  4. **Lộ trình Client 2 Giai đoạn:** Dựng **Workbench 2 cột (`V0.1`, Debug/Author view)** làm bàn đạp chạy Golden E2E sớm, sau đó hoàn tất **Release A (Code-only MVP: Phase 01–04, 0 asset bắt buộc)** trước khi mở rộng **Release B (FULL Experience: Phase 05–08 — Visual Assets, Gameplay Plugins, Cinematic Stage & Ecosystem)**.
- **Phương án đã loại:** Xây hai ứng dụng frontend tách rời cho RPG và VN, ẩn dữ liệu bí mật bằng CSS ở trình duyệt, hoặc phụ thuộc asset/TTS ngay từ MVP.
- **Hệ quả:** Khép kín hoàn toàn đặc tả Full-Stack (Server Level 1–8 + Client Level 9) với ranh giới bảo mật, budget và khả năng mở rộng rõ ràng.
