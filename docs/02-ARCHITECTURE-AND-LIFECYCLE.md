# 02. Kiến trúc Hệ thống, Vòng đời Lượt & Cơ chế Retry/Branching

Tài liệu này đặc tả chi tiết toàn bộ luồng dữ liệu, hai pha vận hành (**Phase A — World Initialization** và **Phase B — Runtime Turn Processing**), hệ thống 12 chặng vòng đời, 8 hook cục bộ, đặc tả kỹ thuật cho từng khối xử lý (`01 → 07`), và hệ thống Checkpoint / Retry / Branching của **Roleplay Harness V1**.

---

## 1. Phase A — Khởi tạo Thế giới & Lazy World Generation

Thế giới nhập vai không được "bịa dần" từ System Prompt mà phải được **biên dịch trước khi phiên chơi bắt đầu** thông qua `World Compiler`.

### 1.1. Quy trình World Compiler (Offline / Init Phase)
1. **Đầu vào (100% Native Schema V1):** Bộ `Character Packs` native (`SOUL.md`, `VOICE.md`, `PROFILE.yaml`, `BOUNDARIES.yaml`, `SKILLS/`), `User Persona`, `World Lore` và `Scenario` (JSON hoặc YAML). *(Không tích hợp importer SillyTavern hay chuẩn legacy vào lõi V1 — xem `ADR-005`.)*
2. **Biên dịch có hỗ trợ LLM (tách khỏi ngân sách 2 call runtime):**
   - **DeepSeek** chuyển văn bản mô tả tự nhiên thành cấu trúc JSON/YAML cho đồ thị địa điểm, quan hệ có hướng, trạng thái ban đầu, trọng số quyết định và câu hỏi mẫu (`Question Bank`).
   - **Gemma** (tùy chọn lúc khởi tạo) sinh các ví dụ thoại mẫu tiếng Việt (`VOICE.md`) và quy tắc xưng hô ban đầu (`Address Matrix`).
3. **Xác thực & Lưu trữ vào Persistent World Database (4 cụm dữ liệu):**
   - **World Data:** `Location Graph`, `Object Registry`, `World Rules`, `Initial World State`.
   - **Character Data:** `Identity & Personality`, `Decision Profiles`, `Skills & Habits (Procedural Memory)`, `Boundaries`.
   - **Social Data:** `Relationship Graph`, `Address Matrix`, `Social Rules`, `Commitments`.
   - **Knowledge Data:** `Lorebook`, `Memory Store`, `Question Bank`, `Retrieval Index`.

`POST /api/v1/worlds/compile` biên dịch cục bộ tài liệu native đã có cấu trúc và lưu world để tạo session. Khai báo `character_pack` theo tên thư mục đã cài ở `rp_engine/data/characters` hoặc thư mục máy chủ `RP_CHARACTER_PACKS_DIR`. Trình biên dịch kiểm tra cấu trúc, vị trí, cửa theo scenario và tham chiếu vật phẩm. Tạo cấu trúc từ mô tả tự nhiên bằng LLM là luồng khởi tạo riêng trong đặc tả.

### 1.2. Chính sách Lazy World Generation & Entity Proposal
Không biên dịch trước toàn bộ vũ trụ nếu kịch bản mở rộng. Phân định rõ hai nhóm tài sản:

| Biên dịch sẵn (Pre-generated) | Tạo động khi cần (Lazy-generated) |
|---|---|
| Nhân vật chính & User Persona | Nhân vật phụ mới xuất hiện |
| Địa điểm chính của bối cảnh | Địa điểm chưa từng khám phá (vd: sân sau, tầng hầm) |
| Quan hệ & xưng hô ban đầu | Quan hệ mới phát sinh, biến thể xưng hô theo sự kiện |
| Quy tắc thế giới & vật phẩm quan trọng | Chi tiết trang trí nhỏ, vật phẩm thông thường mới xuất hiện |

**Quy tắc bền vững (`Canonical Persistence`):** Khi người dùng đề cập một thực thể chưa có trong đồ thị (vd: *"Tôi đi ra sân sau"*), DeepSeek xuất một `EntityProposal` (`status: pending_validation`). Engine kiểm tra biên giới kịch bản (`extensibility`), trùng lặp ID, tính liên thông địa điểm và xung đột lore; nếu hợp lệ sẽ cấp `entity_id` chính thức và lưu vào `Entity Registry` + `World Graph` để lần quay lại sau truy xuất đúng thực thể đã tạo. `Entity Registry` đồng thời ánh xạ tên thật, biệt danh, đại từ tham chiếu và cách gọi theo từng người nói (*Bella*, *chị Bella*, *chị hai* → cùng `bella`).

Runtime nhận `discover_entity` từ API hoặc từ cú pháp hành động tìm lối đi tại vùng cho phép. `EntityProposal` phải tham chiếu yêu cầu đã xảy ra và giữ nguyên tên, loại, điểm xuất phát. Địa điểm mới chỉ nối với điểm xuất phát, còn tên trùng, tên dành riêng và từ khóa mâu thuẫn lore bị chặn. Engine ghi thực thể và đồ thị cùng lần commit nhánh. Người chơi có thể di chuyển vào địa điểm sau khi đã khám phá lối đi.

---

## 2. Phase B — Pipeline Tổng thể, 12 Lifecycle Stages & 8 Local Hooks

### 2.1. Sơ đồ kiến trúc Runtime Pipeline (7 chặng xử lý)

```mermaid
flowchart TD
    IN["User Input (Free Text / Structured RP Composer)"]
    S0["Checkpoint S0: Turn Manager (Snapshot, Branch, APIBudgetGuard, Turn ID)"]
    ST1["01. HARD CODE: Input & Authority Engine (Syntax, Segments, Entity, Authority, Thought Filter, OOC)"]
    ST2["02. HARD CODE + RETRIEVAL: Question & Context Engine (Triggers, Graph, Question-RAG, ACL, Budget L0-L4)"]
    ST3["03. LLM CALL #1: Cognition ModelProfile (Conditional Proposals)"]
    FW["Semantic Firewall (Schema, Modality, Authority, Evidence IDs, Privacy)"]
    S1["Checkpoint S1: Decision Base (Entry point for Decision Retry)"]
    ST4["04. LOCAL ENGINE: World & Decision Engine (Action Resolution, Spatial/Perception, Utility AI, BDI, Social Arbiter, DES)"]
    EC["Execution Contract Builder (Strip Raw Input, Bind Addressing, Permitted Facts, Ordered Micro-Turns)"]
    S2["Checkpoint S2: Execution Plan (Entry point for Expression Retry)"]
    ST5["05. LLM CALL #2: Gemma 4 (Multi-character Vietnamese Expression)"]
    ST6["06. HARD CODE + DEFERRED NLI: Validation Engine (Schema, Plan Step, Pronoun, Leakage, Causality, Replay)"]
    FAIL["Failure Handler (Local Repair nhẹ OR Strict Abort + 1-Click Expression Retry from S2, NO 3rd LLM Call)"]
    COMMIT["Transaction Commit (Event Bus -> State Reducer -> Version Check -> Branch Activation)"]
    ST7["07. PERSISTENCE: State & Memory Engine -> Committed State S3 (World Version N+1)"]
    UI["2-Column Workbench UI (Safe SSE: Reveal Dialogue Only After Validation)"]

    IN --> S0 --> ST1 --> ST2 --> ST3 --> FW --> S1 --> ST4 --> EC --> S2 --> ST5 --> ST6
    ST6 -->|"Invalid"| FAIL
    ST6 -->|"Valid"| COMMIT --> ST7 --> UI
```

### 2.2. Bảng 12 Lifecycle Stages chuẩn hóa

Kernel điều phối cố định 12 giai đoạn cho mỗi lượt generation (`<= 2` LLM calls):

| # | Stage | Loại thực thi | Nhiệm vụ chính |
|---|---|---|---|
| 1 | `TURN_START` | Local Kernel | Chụp/khóa snapshot `S0`, mở transaction, cấp `turn_id`, khởi tạo `APIBudgetGuard (max=2)`. |
| 2 | `INPUT_RECEIVED` | Local Hard Code | Chạy `Syntax Parser`, tách segment có thứ tự, loại bỏ suy nghĩ riêng tư, định tuyến OOC. |
| 3 | `CONTEXT_BUILD` | Local + RAG | Chạy `Question Engine`, truy vấn State/Graph chính xác, Hybrid RAG có tiền lọc `Knowledge ACL`, đóng gói ngân sách `L0–L4`. |
| 4 | `BEFORE_COGNITION` | Local Hooks | Gọi hook `before_cognition` để lọc lần cuối các trường nhạy cảm và tối ưu cache prefix. |
| 5 | `COGNITION` | **LLM API Call #1** | Gọi **model Cognition đã chọn** để phân tích ngữ nghĩa, tâm lý, niềm tin, đề xuất sự kiện và `candidate_actions` có điều kiện. |
| 6 | `AFTER_COGNITION` | Local Hooks + Firewall | Gọi `after_cognition`, chạy `Semantic Firewall` (xác thực schema, modality, quyền hạn, `evidence_event_ids`) và lưu Checkpoint `S1`. |
| 7 | `SIMULATION` | Local Engine | Chạy `Action Resolution`, cập nhật `World State`/`World Clock`/DES, chấm `Utility AI + BDI`, `Social Arbiter`, `Address Resolver`. |
| 8 | `BEFORE_EXPRESSION` | Local Hooks + Contract | Đóng gói `Execution Contract` (Checkpoint `S2`), loại bỏ hoàn toàn Raw User Input, gọi `before_expression`. |
| 9 | `EXPRESSION` | **LLM API Call #2** | Gọi **Gemma** diễn xuất lời thoại, cử chỉ, biểu cảm, nội tâm theo từng `plan_step_id`. |
| 10 | `AFTER_EXPRESSION` | Local Hooks + Validation | Chạy `after_expression` và `Validation Engine` (Schema, Plan Step, State, Leakage, Causality, Replay, optional NLI). |
| 11 | `STATE_COMMIT` | Local Transaction | Nếu hợp lệ: đẩy sự kiện qua `Event Bus` → `State Reducer` → ghi SQLite (`S3`), cập nhật chỉ mục FTS5/vec và kích hoạt nhánh. |
| 12 | `TURN_END` | Local Kernel | Render UI (`Classic`/`Novel`/`Structured`), ghi `Trace Recorder` & metrics, đóng transaction. |

Runtime lưu các chặng đã đi qua theo thứ tự trong `metrics.lifecycle.stages`. Trường `stage` của API và SSE giữ các nhãn tiến trình tổng hợp đang dùng. Lượt retry ghi các chặng thực thi từ checkpoint tương ứng. Lượt abort kết thúc ở `TURN_END` mà không công bố state hoặc event đã dự phóng.

### 2.3. 8 Local Lifecycle Hooks

Học từ cơ chế hooks của Claude Code, toàn bộ **8 hook** chạy **100% bằng code local** (`0` API call) để plugin mở rộng mà không phá vỡ pipeline hoặc ngân sách API:

| Hook | Vị trí gắn | Hành vi mặc định / Mở rộng điển hình |
|---|---|---|
| `before_cognition` | Trước API Call #1 | `filterContext`: cắt trường private, áp chính sách ẩn suy nghĩ và kiểm tra quota token Cognition. |
| `after_cognition` | Sau API Call #1 | `validateCandidates`: chạy Semantic Firewall, loại bỏ ứng viên thiếu `evidence_event_ids` hợp lệ. |
| `before_action` | Trước khi giải quyết từng hành động | `checkPreconditions`: kiểm tra điều kiện vật lý/địa điểm/khóa cửa trước khi chấm điểm hoặc thực thi. |
| `after_action` | Sau khi mỗi hành động thành/bại | `updatePerception`: tính lại `Perception Matrix` khi có di chuyển, đóng/mở cửa hoặc thay đổi kênh giao tiếp. |
| `before_expression` | Trước API Call #2 | `filterPrivateData`: xác nhận không còn dữ liệu mật hay `thought` trái phép trong payload gửi Gemma. |
| `after_expression` | Sau API Call #2 | `validateOutput`: đối chiếu `plan_step_id`, phát hiện rò rỉ tri thức hoặc đảo ngược ý định. |
| `before_commit` | Trước Transaction Commit | `validateState`: kiểm tra toàn vẹn bất biến (`base_state_version`, không âm thời gian, không nhân bản thực thể). |
| `after_commit` | Sau khi ghi `S3` | Snapshot đã commit cung cấp corpus cho lần truy xuất tiếp theo. Index FTS5/sqlite-vec đồng bộ khi truy vấn checkpoint, dựa trên nội dung được ACL cho phép và profile embedding. |

Runtime ghi lần gọi hook trong `metrics.lifecycle.hooks`. Hai hook action bao quanh dự phóng hành động người chơi trong `CONTEXT_BUILD` để phạm vi nhận thức và truy xuất ký ức phản ánh đúng thứ tự đóng cửa, di chuyển và phát ngôn. Dự phóng được khóa trong `S1` sau Semantic Firewall. `SIMULATION` chạy quyết định NPC trên dự phóng đó để tạo `S2`.

---

## 3. Đặc tả chi tiết từng chặng xử lý (01 → 07)

### Chặng 01 — Input & Authority Engine (`input/`)

Thay vì dùng regex thô sơ trên `()`, `**`, `""` (vốn khiến model nhỏ biến suy nghĩ/hành động thành lời nói), hệ thống hỗ trợ **song song 2 chế độ nhập liệu** và chuẩn hóa toàn bộ đầu vào thành chuỗi **Typed Input Segments** giữ nguyên thứ tự thời gian (vì đóng cửa *trước* khi nói sẽ thay đổi người nghe được):
- **Chế độ 1 — `Structured RP Composer`:** Người chơi nhập trực tiếp vào các block phân kênh (`Hành động`, `Suy nghĩ riêng` có khóa, `Lời nói`, `OOC`).
- **Chế độ 2 — `Free-Text Delimiter Parser`:** Quy ước phân tách cục bộ rõ ràng: mọi đoạn trong `(...)` là kênh `thought` bị **strip cục bộ trước cả 2 LLM**; `*...*` tách thành `action`/`expression`; `"..."` tách thành `speech`; mọi văn bản tự do không đánh dấu mặc định gắn `modality: uncertain` để model Cognition phân giải theo ngữ cảnh.

- **8 Kênh thông tin (`channel` / `segment_type`):**
  1. `speech` (lời nói): không trực tiếp đổi World State; người khác nhận thức được nếu nghe thấy.
  2. `action` (hành động): có thể đổi World State; người khác biết nếu quan sát được.
  3. `thought` (suy nghĩ): không đổi World State; **tuyệt đối không ai khác nhận thức được (`visibility: owner_only`)**.
  4. `emotion` (cảm xúc nội tại): thuộc Character State; không người ngoài nào đọc trực tiếp được.
  5. `expression` (biểu cảm bề mặt): có thể quan sát được nhưng **quan sát ≠ hiểu đúng nguyên nhân**.
  6. `intention` (ý định): thuộc Goal State; **không phải hành động đã xảy ra và không thể bị người khác đọc suy nghĩ**.
  7. `narration` (mô tả bối cảnh): cập nhật có điều kiện theo Authority Mode.
  8. `ooc` (chỉ thị ngoài vai diễn): xử lý theo quyền quản trị, không đi vào nhận thức NPC.
- **10 Giá trị Modality (`modality`):** `performed`, `attempted`, `intended`, `imagined`, `hypothetical`, `remembered`, `negated`, `quoted`, `claimed`, `uncertain`.
  - *Quy tắc an toàn:* Văn bản mơ hồ không phân giải chắc chắn được mặc định gán `uncertain`, **không** tự suy diễn thành `speech` công khai.
  - *Tách biệt ý định và hành động:* `"Tôi mở cửa."` (`action` + `performed`) mới đổi trạng thái cửa; `"Tôi định mở cửa."` (`intention` + `intended`) hoặc `"Tôi định nói 'Tôi yêu cậu'."` (`intended`, chưa nói) không phát sinh sự kiện vật lý/lời nói.
- **Private Thought Filter:** Mọi đoạn có kênh `thought` được tách bởi `Syntax Parser` sẽ bị đưa thẳng vào `Private Thought Store` (gắn `access_scope: [user]`) và **loại bỏ hoàn toàn khỏi cả model Cognition lẫn Gemma** nếu không cần cho nhận thức User.
- **Authority System — 3 Chế độ nhập vai:**
  - `Strict Simulation Mode` *(mặc định)*: User chỉ quyết định lời nói, suy nghĩ và *đề xuất* hành động của chính mình; không được áp đặt cảm xúc/nhận thức của NPC (*"Bella đột nhiên yêu tôi"* bị từ chối).
  - `Collaborative Story Mode`: User được phép thêm một số chi tiết bối cảnh/sự kiện thế giới nhưng vẫn không điều khiển ý chí NPC.
  - `Author Mode`: User có quyền tác giả qua kênh `OOC` để thay đổi bối cảnh, quan hệ hoặc mạch truyện.

Hợp đồng API hiện dùng `kind` cho loại thao tác và dẫn xuất kênh thông tin từ `kind`. Structured input nhận các kênh `emotion`, `intention`, `narration`, `ooc` bên cạnh các thao tác có sẵn. Free-text nhận các nhãn tương ứng trong `[emotion: …]`, `[intention: …]`, `[narration: …]`, `[ooc: …]` và nhận diện các dấu hiệu tiếng Việt như *định*, *tưởng tượng*, *nếu*. Trong runtime strict, văn bản chưa xác nhận chỉ hiện cho người chơi, kênh OOC được xử lý cục bộ và không cấp quyền thay đổi thế giới.

### Chặng 02 — Question & Context Engine (`context/`)

Thực thi cơ chế **Question-Driven Cognitive RAG**: coi User Input như một tập sự kiện phát sinh hàng loạt câu hỏi ngầm thay vì chỉ lấy vector similarity của câu chat.

1. **Question Bank (tham số hóa, biên dịch sẵn):** Tập mẫu câu hỏi ánh xạ trực tiếp tới resolver phù hợp (exact lookup vs RAG):
   - *Địa điểm (`LOC_001..003`):* `X đang ở đâu?` (`State Lookup`), `Có ai ở địa điểm X?` (`State Query`), `X có tới được Y không?` (`Pathfinding`).
   - *Nhận thức (`PER_001..002`):* `X có nhìn thấy Y không?`, `X có nghe thấy Y không?` (`Perception`).
   - *Xã hội (`SOC_001..003`):* `X quan hệ gì với Y?` (`Social Graph`), `X xưng hô với Y thế nào?` (`Address Resolver`), `X tin tưởng Y mức nào?` (`Relationship State`).
   - *Ký ức & Tri thức (`MEM_001..002`, `KNOW_001`):* `X từng trải qua sự kiện gì với Y?`, `X có lời hứa nào chưa thực hiện với Y?` (`Memory RAG`), `X biết gì về Y?` (`Knowledge Store`).
   - *Tâm lý & Hành động (`EMO_001`, `GOAL_001`, `ACT_001`):* Cảm xúc, mục tiêu, tính khả thi hành động.
2. **Question Trigger Tree:** Nhánh kích hoạt theo loại sự kiện (`movement` → `LOC_001..003, PER_001..002`; `speech` → người nghe, xưng hô, chủ đề; `contact` → khoảng cách, quan hệ, khả thi; `recall` → ký ức, lời hứa, tri thức) để không phải chạy toàn bộ ngân hàng câu hỏi mỗi lượt.
3. **Question-Indexed Hybrid RAG:** Mỗi `MemoryRecord` đính kèm danh sách `retrieval_questions` (sinh lúc lưu ký ức) được lập chỉ mục FTS5 + `sqlite-vec` trỏ ngược về `memory_id` gốc.
   - Mỗi nhánh/NPC có corpus riêng để BM25 và KNN chỉ xét ký ức mà NPC được đọc. Bảng `memory_index_scopes` lưu phiên bản checkpoint, dấu vân tay corpus, provider, model và số chiều. Chỉ mục là dữ liệu dẫn xuất từ snapshot.
   - Retry từ lịch sử đồng bộ đúng checkpoint đã ghim. Nhánh fork và session import tự tạo corpus khi truy xuất lần đầu. Khi đang dự phóng S2, corpus có dữ liệu chưa commit được xếp hạng tạm thời.
   - *Lưu ý:* Câu hỏi chỉ là **đường dẫn truy xuất**, không phải bằng chứng sự thật — Engine phải đọc `MemoryRecord` gốc để kiểm tra nội dung thực.
   - *Tích cực khi RAG rỗng:* Nếu nhân vật truy vấn từ góc nhìn của mình mà không ra kết quả (vd: Celine không biết vì sao Bella giận), kết quả `unknown` trở thành **động cơ** để nhân vật chủ động hỏi thăm.
4. **Open Question Store:** Lưu các câu hỏi chưa có đáp án (`curiosity`, `importance`, `created_at_turn`, `resolution_conditions`) như một phần trạng thái nhận thức, giúp NPC chủ động khơi lại thắc mắc nhiều lượt sau.
5. **Mandatory Knowledge ACL Pre-Filter:** Trước khi xếp hạng similarity cho nhân vật $c$, bắt buộc tiền lọc:
   $$M_{\text{eligible}}(c) = \{ m \in M \mid \text{canRead}(c, m) \land m.\text{branch\_id} = b_{\text{active}} \}$$
   Áp dụng cho cả ký ức thô, `retrieval_questions`, bản tóm tắt hội thoại (`Context Compaction`) và bộ nhớ hợp nhất.
6. **Context Budget Manager & Prompt Caching:**
   - Phân tầng ưu tiên `L0–L4`: `L0 Mandatory` (quy tắc, danh tính, vị trí, quyền nhận thức, input đã lọc — **không bao giờ cắt bỏ**) → `L1 Active State` → `L2 Relevant Context` → `L3 Supporting Context` → `L4 Archive`.
   - Tỷ lệ tham chiếu với 12.000 input tokens: **Cognition 65% (7.800 tokens)** | **Expression 35% (4.200 tokens)**.
   - Ghép payload theo **thứ tự 5 khối tối ưu Prompt Caching**: `1. Stable Prefix` (System prompt + schema) → `2. Character Context` → `3. Retrieved Context` → `4. Runtime Context` → `5. Turn Task`.
7. **Giải quyết nút thắt RAG vs Reasoning trong giới hạn 2 Call:** Vì không gọi lại model Cognition sau Call #1 để suy luận trên kết quả RAG mới, hệ thống chạy **Local Pre-Retrieval rộng** (entity matching + keyword + Question Trigger) trước Call #1; cho model Cognition sinh **Conditional Plans** + `new_questions`; sau đó chạy **Local Post-Retrieval** bổ sung dữ liệu cho Decision Engine / Gemma hoặc lưu vào `Open Question Store` cho lượt kế tiếp.
8. **Level 7 — Cognitive Knowledge Router (`knowledge/`, `INT001–INT012`):** Tích hợp kiến trúc tri thức 8 tầng (`L0 Current Reality` → `L7 Authority & Policy` tại [08-LEVEL7-COGNITIVE-KNOWLEDGE.md](08-LEVEL7-COGNITIVE-KNOWLEDGE.md)): kết hợp `Ontology`, `Genrebook`, `Situationbook`, `Psychologybook`, `Vietnamese Culturebook`, `Behaviorbook` và `Contrastive Examplebook`. Router chạy local `0` API call thêm với `600–1,200` tokens **trích bên trong** `8,000` input tokens Cognition; toàn bộ kết quả truy xuất chỉ là khung tham khảo (`retrieved_text_is_instruction: false`), tách khỏi ký ức cá nhân và tập test giữ lại.
9. **Level 8 — ACC Injection Engine & Two-Stage Prompt Compiler (`opt-in`):** Ở chế độ `Advanced` hoặc `Expert` ([09-LEVEL8-ADVANCED-CONTEXT-CONTROL.md](09-LEVEL8-ADVANCED-CONTEXT-CONTROL.md); mặc định `Automatic` tắt user injection), `Injection Engine` lọc entry theo scope/branch/ACL và kích hoạt trigger có kiểu chặt (`all/any/not`, giới hạn độ sâu đệ quy, không cho thực thi code tùy ý) trước cả **Cognition Context Compiler** (`1,000` optional tokens) lẫn **Gemma Context Compiler** (`800` optional tokens) ngay **trong** ngân sách sẵn có (`0` API call thêm), tuân thủ tuyệt đối `Prompt Override ≠ State Override`.

### Chặng 03 — Cognition & Semantic Firewall (`cognition/`, `validation/`)

- **Phân vai Cognition:** Model được chọn theo [ADR-002](06-ADR.md) chỉ phân tích ngữ nghĩa & tâm lý (prompt chỉ thị mặc định tiếng Anh, bằng chứng tiếng Việt), không viết lời thoại văn học. Sampling, reasoning và output mode thuộc `ModelProfile` theo model/route, không hard-code trong pipeline.
- **Chống lười suy luận:** Schema bắt buộc trả các trường trung gian mang nghĩa miền (`perception`, `current_goal`, `emotional_state`, `conflict`, `candidate_actions`, `decision_basis`) trước khi tổng hợp.
- **Policy Filtering (học từ Gemini CLI):** Context chỉ liệt kê tập hành động hợp lệ theo trạng thái hiện tại của từng nhân vật (vd: Celine đang ngủ chỉ thấy `continue_sleeping`, `wake_up`, `dream`, không thấy `reply_to_user`).
- **Conditional Behavior Planning:** Vì model Cognition phân tích trước khi Engine kiểm tra tính khả thi vật lý (vd: cửa bếp có bị khóa không), mỗi ứng viên mang theo `requires` (tiền điều kiện). Nếu tiền điều kiện thất bại ở bước Simulation, Engine loại bỏ phương án đó và chuyển sang phương án dự phòng.
- **Semantic Firewall (tại ranh giới sau Call #1):**
  1. Kiểm tra JSON Schema, modality hợp lệ và phạm vi Authority.
  2. **Evidence-Based Validation (`interpretation_evidence_validator`):** Mọi `candidate_action` và diễn giải (`interpretations`) dựa trên quan sát phải khai báo `evidence_event_ids` (tách biệt với `reference_ids` từ kho Level 7). Thuật toán kiểm tra: nếu tồn tại `event_id` mà `!perception.can_access(character_id, event_id)` (ví dụ tham chiếu `e2` là suy nghĩ riêng của User) → **`BLOCK`** trước khi vào Utility AI.
  3. Chốt trạng thái trung gian tại **Checkpoint S1**.

### Chặng 04 — Local World & Decision Engine (`simulation/`, `decision/`)

Hoàn toàn chạy local (`0` API call), kết hợp ba lớp mô phỏng:

1. **World Simulation (`simulation/`):**
   - **Action Resolution (4 bước):** `Intention → Attempt → Resolution → Outcome`. Hành động tự thân không trở ngại (ngồi xuống) tự thông qua; hành động tác động người/vật khác (mở cửa khóa, nắm tay, thuyết phục, đưa đồ) bắt buộc qua phản ứng mục tiêu và quy tắc vật lý — bảo vệ Agency đối xứng cho cả User lẫn NPC.
   - **Location Graph & Spatial Resolver:** Cây phân cấp (`parent_id`) + đồ thị kết nối cạnh (`Cửa`, độ truyền âm, tầm nhìn).
   - **Perception Pipeline 5 bước:** `1. Accessibility` (vật lý/kênh truyền thông số `communication_channel`) → `2. Attention` (`AttentionState`: `primary_focus`, `alertness`, `distraction`, `engagement`) → `3. Recognition` → `4. Interpretation` (tạo giả thuyết niềm tin có độ tin cậy, không đọc suy nghĩ) → `5. Encoding`.
   - **Causality Engine:** Mọi sự kiện gắn `caused_by: [event_id...]`, kiểm soát thứ tự nhân quả (không phản ứng trước khi nguyên nhân xảy ra) và hủy dây chuyền (`cascade cancellation`) nếu nguyên nhân cha thất bại.
   - **Temporal Simulation (Discrete Event Simulation — DES):** Bao gồm `World Clock`, `Activity Scheduler`, `Task Queue`, `Duration System`, `Cooldown System`, `State Decay`, `Scheduled Events`. Khi thời gian trôi qua giữa các lượt, hoạt động nền xác định trước (vd: nấu canh 15 phút) tự tiến triển cục bộ không cần chạy LLM liên tục.
2. **Individual Agency (`decision/`, `simulation/`):**
   - Mô hình lai **`Utility AI + BDI (Belief–Desire–Intention) + Rule-based Constraints`**.
   - **Appraisal Engine & Independent Boundary Resolver (Level 7):** Chuẩn hóa appraisal đề xuất của DeepSeek qua reducer cục bộ và giải quyết quyền hạn độc lập tại `Boundary Resolver` — **tuyệt đối không suy ra quyền/đồng thuận từ thể loại (`Genrebook`), cảm xúc, biểu cảm cơ thể (đỏ mặt, tim đập nhanh, im lặng) hay mức thân thiết**.
   - **Công thức Utility AI:**
     $$U(a) = \sum_{i=1}^{n} w_i f_i(a)$$
     trong đó $w_i$ là trọng số quyết định cá nhân từ `DecisionProfile` (`goal_alignment`, `emotional_alignment`, `social_benefit`, `cost_avoidance`) kết hợp với `dynamic_state` (`energy`, `patience`, `annoyance`, `social_need`, `engagement`), còn $f_i(a)$ là điểm tiêu chí của hành động $a$.
   - **Hard Constraints vs Soft Constraints:** Hard constraints (sai vị trí, thiếu vật phẩm, không biết thông tin, vi phạm luật thế giới) **loại ứng viên trước khi chấm điểm**; Soft constraints (mệt, bực bội, ngại xã giao) chỉ **tăng/giảm điểm Utility** để tránh hành xử nhị phân cứng nhắc.
   - **Giảm phụ thuộc đề xuất của LLM:** Engine tự chèn các hành động nền mặc định (`remain_silent`, `observe`, `wait`) và tự tính trực tiếp các tiêu chí khách quan (số lượt vừa nói gần đây, năng lượng, khoảng cách, quyền truy cập thông tin).
3. **Group Coordination & Contracts (`decision/`, `context/`):**
   - **Social Arbiter:** Sắp xếp thứ tự lượt nói/hành động và ngân sách tin nhắn; có quyền **hoãn/trì hoãn** hành động của một NPC nhưng **không tự ý ghi đè ý định cá nhân** thành ý định trái ngược. Có thể chọn **multi-intent blending** (kết hợp nhiều ý định tương thích trong một lượt, vd: vừa hỏi thăm mẹ User vừa bày tỏ còn buồn).
   - **Conversation Manager:** Quản lý `floor_owner`, `current_topic`, `interruption_count`, hội thoại nhánh song song và `pending_questions` tức thời (khác với `Open Questions` dài hạn).
   - **Narrative Director:** Theo dõi `Tension`, `Conflict`, `Pacing`, `Novelty`, `Unresolved plots`, `Repetition`; chỉ được gợi mở tình huống/cơ hội hoặc kích hoạt sự kiện định kỳ, **không được ép buộc cảm xúc hay quyết định nội tâm NPC**.
   - **Address Resolver:** Truy xuất cạnh có hướng trên **Address Matrix** (`speaker_id → target_id`), ưu tiên quy tắc theo cặp riêng hơn nhân khẩu học mặc định, chọn biến thể phù hợp (`default`, `formal`, `angry`) và chỉ cho phép đổi xưng hô dài hạn khi có sự kiện quan hệ đủ ngưỡng.
   - **Micro-Turn Planner & Execution Contract Builder:** Đóng gói kế hoạch micro-turn có thứ tự cùng danh sách fact được phép dùng, hành động cấm (`forbidden_outcomes`), quy tắc xưng hô và điều kiện dừng vào **Checkpoint S2**; **loại bỏ hoàn toàn Raw User Input**.

### Chặng 05 — Gemma Expression (`expression/`)

- **Gemma 4 31B IT** mặc định hoặc **Gemma 4 26B A4B IT** tùy chọn (Google AI Studio) chỉ nhận `Execution Contract` + `Character Voice/Style` + ngữ cảnh đã lọc tối giản. Cả hai dùng cùng hợp đồng Expression; thinking và sampling theo profile đã xác minh.
- **Safe SSE Rendering:** Trong lúc Gemma chạy, UI chỉ hiển thị trạng thái tiến trình (`EXPRESSION`, `AFTER_EXPRESSION`) qua SSE; lời thoại chỉ xuất hiện trên màn hình **sau khi qua `Validation Engine`** để không bao giờ nhấp nháy văn bản lỗi hay rò rỉ.
- **4 Tầng hiển thị độc lập (`Visibility Layers`):**
  1. `UI Visibility`: Người chơi có thấy đoạn đó không (vd: bật/tắt `thought` của NPC).
  2. `World Visibility`: Các nhân vật trong phòng có quan sát được không.
  3. `Knowledge Access`: Ký ức có được phép truy xuất ở các lượt sau không.
  4. `Model Context`: Dữ liệu nào được đưa vào prompt LLM.
- **Output Schema:** Xuất các `messages[]` gắn `plan_step_id`, `speech_act` và các `segments[]` phân loại rõ `speech`, `action`, `expression`, `thought`, `narration` (JSON Schema hoặc arguments của `emit_roleplay_turn`, chọn một chế độ theo profile).

### Chặng 06 — Validation Engine & Failure Handler (`validation/`)

Cửa kiểm soát trước khi thay đổi thực tại (`Commit Gate`), gồm 4 lớp xác thực + phát lại micro-turn:
1. **Syntax Validation:** JSON Schema hợp lệ, đủ `plan_step_id` và `speaker_id`.
2. **State & Causality Validation:** Không tạo thực thể giả, không vi phạm trạng thái vật lý hay thứ tự nhân quả.
3. **Permission & Knowledge Leakage Validation:** Không xuất hiện nội dung vượt quá `permitted_facts`, `Knowledge ACL` hay sai xưng hô `AddressMatrix`.
4. **Semantic Validation & Micro-Turn Replay:** Ở Vertical Slice V0.1 chạy kiểm tra xác định (`speech_act`, `forbidden_outcomes`, đối chiếu `plan_step_id` + luật từ khóa); **Local NLI Classifier** (`mDeBERTa-v3` / `bge-reranker`) để ở chế độ tùy chọn hậu-benchmark (`semantic_classifier.enabled: false` mặc định). Chạy `Micro-Turn Replay` tuần tự để chuẩn bị hiệu ứng state cho từng micro-turn.

- **Failure Handler 2 cấp (tuyệt đối không gọi LLM lần 3):**
  1. **`Local Repair` (chỉ áp dụng cho lỗi cú pháp nhẹ / vi phạm cô lập):** Tự gỡ markdown fence thừa, sửa lỗi cú pháp JSON nhỏ (thiếu ngoặc/dấu phẩy thừa), hoặc cắt bỏ segment `thought` bị rò rỉ cô lập mà không làm sai lệch ý định kế hoạch.
  2. **`Strict Abort` (mọi lỗi ngữ nghĩa, đảo ngược ý định hoặc lỗi không thể vá cục bộ):** Hủy bản nháp (`discard draft`), **tuyệt đối không commit state lỗi**, trả về chẩn đoán rõ ràng qua Safe SSE kèm nút **1-click Expression Retry** chạy lại đúng 1 call Gemma từ Checkpoint `S2`.

### Chặng 07 — Event Bus, State Reducer & Persistence (`kernel/`, `state/`, `memory/`)

Mọi State không tự sửa dữ liệu của nhau mà giao tiếp một chiều qua **Event Bus**:

```text
Validated Semantic Event (Actor · Type · Target · Cause · Time · Visibility)
   └──► Event Bus (Ordered Dispatch)
           ├── Physical State      (Location, Posture, Health, Inventory, Object, Environment)
           ├── Psychological State (Emotion, Motivation, Attention, Goals, Needs, Personality)
           ├── Social State        (Trust, Affection, Respect, Boundaries, Addressing, Commitments)
           ├── Epistemic State     (Knowledge, Beliefs, Evidence, Open Questions, Perception, Uncertainty)
           ├── Memory State        (Episodic, Semantic, Procedural, Recall Strength, Provenance, Index)
           └── Narrative State     (World Clock, Activities, Pending Events, Plot Threads, Conversation, Pacing)
   └──► State Reducer (Áp hiệu ứng hợp lệ · Giải phụ thuộc · Xuất State Delta kiểm tra base_state_version)
   └──► Versioned World Database (Single authoritative state per active branch -> Committed State S3)
```

- **Character Development (5 nhóm tốc độ biến đổi):** `Core Identity` (rất chậm) → `Personality Traits` (chậm) → `Habits & Preferences` (trung bình) → `Relationships & Beliefs` (linh hoạt, phụ thuộc từng đối tượng) → `Emotions & Impulses` (nhanh). Xin lỗi có thể hạ cơn giận ngay nhưng không viết đè tính cách cốt lõi.

Core Identity được ghim theo nhân vật lúc tạo snapshot. Trait thay đổi tối đa `0,01` mỗi chu kỳ đủ 20 lần lặp và 2 giờ thế giới, với sai lệch tối đa `0,10` khỏi mốc tác giả. Habit bắt đầu sau 3 lần thực hiện qua ít nhất 180 giây. Quan hệ và niềm tin dùng reducer có nguồn bằng chứng, còn xung lực cập nhật mỗi lượt theo cảm xúc và nhu cầu. Habit, trait, xung lực và attention có thể thay đổi điểm tham gia của NPC đứng ngoài hội thoại. Narrative Director mở tình huống trong cửa sổ thời gian tác giả đặt, theo vị trí và nhịp cảnh.
- **Memory Lifecycle:** Áp dụng suy giảm khả năng gợi nhớ (`recall_strength` giảm dần theo thời gian, được củng cố bởi `emotional_intensity`, `importance` và `recall_count`), nhưng **không bao giờ xóa sự kiện khỏi `Event Store`**.
- **Information Provenance:** Phân biệt `world_fact` (sự kiện phát ngôn đã xảy ra) với `claim` (nội dung chưa kiểm chứng) và `belief` (độ tin cậy kèm nguồn gốc trực tiếp/gián tiếp và bằng chứng ủng hộ/phản bác). Các niềm tin mâu thuẫn có thể **cùng tồn tại** trong `Belief Store` để hỗ trợ tin đồn, nghi ngờ và lật tẩy.

Triển khai hiện tại xác thực batch sự kiện, thứ tự thời gian và tham chiếu nguyên nhân trước khi dispatch. Sự kiện lời thoại NPC đi vào reducer truyền niềm tin theo người chứng kiến. Các hiệu ứng vật lý và quyết định đã nằm trong dự phóng `S2`. SQLite đối chiếu phiên bản gốc và ghi snapshot, sự kiện, kết quả generation và head nhánh cùng transaction.

---

## 4. Hệ thống Checkpoint (`S0`–`S3`), Retry & Branching (`session/`)

### 4.1. Bốn mốc Checkpoint logic trong một lượt

| Checkpoint | Tên | Nội dung lưu trữ | Điểm vào của |
|---|---|---|---|
| **`S0`** | **Pre-Turn State** | Phiên bản World State hoàn chỉnh trước khi User Input hiện tại được xử lý. | `Full Retry`, `Edit User Input` |
| **`S1`** | **Decision Base** | Trạng thái tạm thời sau `Semantic Firewall` + danh sách sự kiện User đã xác thực + đề xuất `CognitiveProposal` của model Cognition. | `Decision Retry` |
| **`S2`** | **Execution Plan** | Kế hoạch hành vi `ExecutionContract` đã được Decision Engine khóa và dự kiến biến đổi state. | `Expression Retry` |
| **`S3`** | **Committed State** | `World Version N+1` chính thức sau khi Gemma qua được `Validation Engine` và `Transaction Commit`. | Lượt User tiếp theo (`S0` mới) |

*(Lưu ý: `S1` và `S2` là dữ liệu trung gian, **chưa** phải thực tại được commit. Hành động của User cần NPC phản ứng như đưa vật phẩm hay nắm tay vẫn phải qua `Action Resolution` trước khi thành kết quả thật.)*

### 4.2. Năm chế độ Retry & Ngân sách API

Giới hạn `<= 2 LLM API Calls` được áp dụng cho **mỗi lần generation** (một lượt kích hoạt tạo phản hồi), không áp cho tổng số lần User bấm Retry trên một tin nhắn.

| Chế độ Retry | Khôi phục từ | Chạy Cognition? | Chạy Gemma? | API Calls | Hành vi nghiệp vụ |
|---|---|---|---|---|---|
| **Full Retry** *(mặc định nút Regenerate)* | `S0` | Có | Có | **2** | Đánh giá lại từ đầu tình huống, nhận thức, quyết định và lời thoại (có thể tận dụng cache truy vấn local nếu input giữ nguyên). |
| **Decision Retry** | `S1` | Không | Có | **1** | Giữ đề xuất Cognition; ép Decision Engine chọn phương án hợp lệ khác (nếu có) và tính lại toàn bộ hiệu ứng phụ thuộc hành vi mới. |
| **Expression Retry** | `S2` | Không | Có | **1** | Giữ nguyên ý định, hành vi và kết quả; chỉ viết lại lời thoại/cử chỉ. Tuyệt đối không được biến `refuse` thành `accept`. |
| **Edit User Input** | `S0` | Có | Có | **2** | Sửa tin nhắn gốc của User và xử lý như một nhánh thời gian mới từ `S0`. |
| **Switch Response** | Snapshot nhánh | Không | Không | **0** | Chuyển qua lại giữa các phản hồi cũ đã lưu (swipe), đồng bộ toàn bộ state tương ứng. |
| **Edit Cognition Prompt/Lore (ACC)** | `S0` (invalidate `S1/S2`) | Có | Có | **2** | Khi sửa prompt/lore ảnh hưởng Cognition, vô hiệu hóa `S1/S2` và chạy lại từ `S0` (pin `acc_profile_version` mới). |
| **Edit Expression Prompt/Lore (ACC)** | `S2` | Không | Có | **1** | Khi chỉ sửa prompt/lore/style của Expression mà không đổi quyết định, có thể tái dùng `S2` (1 call Gemma). |

### 4.3. Ma trận tái thực thi đầy đủ (25 bước theo 3 chế độ Retry)

Ký hiệu `✓` = Chạy lại; `—` = Tái sử dụng kết quả đã lưu *(chỉ hợp lệ khi `snapshot`, `prompt_versions`, `policy_version`, `knowledge_version`, `retrieved_reference_ids`, `acc_profile_version`, `acc_activation_seed` và `execution_plan` còn tương thích)*.

| # | Module / Bước thực thi | Full Retry | Decision Retry | Expression Retry |
|---|---|---|---|---|
| 1 | `Restore Snapshot` | ✓ | ✓ | ✓ |
| 2 | `Syntax Parser` | ✓ | — | — |
| 3 | `Private Information Filter` | ✓ | — | — |
| 4 | `Entity Resolver` | ✓ | — | — |
| 5 | `Question Engine` | ✓ | — | — |
| 6 | `Memory RAG` | ✓ | — | — |
| 7 | `Cognitive Context Builder` | ✓ | — | — |
| 8 | `Cognition — API Call #1` | ✓ | — | — |
| 9 | `Semantic Event Validator` | ✓ | — | — |
| 10 | `Action Resolution` | ✓ | ✓ | — |
| 11 | `Utility AI` | ✓ | ✓ | — |
| 12 | `Social Arbiter` | ✓ | ✓ | — |
| 13 | `World Simulation` | ✓ | ✓ | — |
| 14 | `Perception Resolver` | ✓ | ✓ | — |
| 15 | `Execution Planner` | ✓ | ✓ | — |
| 16 | `Address Resolver` | ✓ | ✓ | — |
| 17 | `Expression Context Builder` | ✓ | ✓ | ✓ |
| 18 | `Gemma — API Call #2` | ✓ | ✓ | ✓ |
| 19 | `Output Validator` | ✓ | ✓ | ✓ |
| 20 | `Micro-Turn Replay` | ✓ | ✓ | ✓ |
| 21 | `Knowledge Transfer` | ✓ | ✓ | ✓ |
| 22 | `State Commit` | ✓ | ✓ | ✓ |
| 23 | `Memory Index Update` | ✓ | ✓ | ✓ |
| 24 | `Branch Manager` | ✓ | ✓ | ✓ |
| 25 | `UI Renderer` | ✓ | ✓ | ✓ |

### 4.4. Quy tắc Branching (Mỗi Retry là một dòng thời gian thay thế)

```mermaid
flowchart TD
    V99["World State v99"] --> U100["User Input #100"]
    U100 --> RA["Response A (Từ chối) -> v100-A (Inactive)"]
    U100 --> RB["Response B (Thương lượng) -> v100-B (Inactive)"]
    U100 --> RC["Response C (Thương lượng) -> v100-C (Active Branch)"]
    RC --> U101["User Input #101 (Chỉ đọc context & memory từ Active Branch)"]
```

1. **Đóng băng trạng thái gốc (`Copy-on-Fork`):** Regenerate luôn rẽ nhánh từ `S0/S1/S2` gắn với nút cha (`v99`), **không bao giờ** chạy tiếp trên state của `v100-A`. Khi rẽ nhánh mới, Engine mở **1 SQLite ACID transaction** nhân bản toàn bộ bản ghi đang hiệu lực tới mốc fork (`world_states`, `locations`, `location_edges`, `characters`, `relationships`, `address_rules`, `activities`, `memories`, `memory_questions`, `memories_fts`, `memory_question_vecs`, `knowledge_records`, `belief_records`, `open_questions`, `acc_branch_states`) sang `branch_id` mới. Bộ đếm `sticky_turns`, `cooldown_turns`, `activation_count` của ACC chỉ commit khi generation hợp lệ và tuyệt đối không cộng dồn khi Retry.
2. **Cô lập nhánh hoàn toàn:** Khi User chuyển nhánh `v100-C` → `v100-A`, chỉ cần đổi `is_active` sang `branch_id` tương ứng — toàn bộ `Emotion`, `Relationship`, `Knowledge`, `Open Questions`, `World Clock` và `Memory` đồng bộ tức thì vì mọi bảng và chỉ mục RAG đều lọc theo `branch_id`. Một bí mật được tiết lộ ở nhánh `C` **không tồn tại** trong nhánh `A`.
3. **Retry ở lượt lịch sử cũ:** Nếu lượt #100 đã có các lượt #101, #102 phía sau rồi User quay lại Retry tại lượt #100, nhánh mới chỉ sao chép dữ liệu đến hết lượt #99/checkpoint fork; các lượt #101–#102 cũ vẫn giữ nguyên ở nhánh cũ (`v100-A`), không tự động nối sang nhánh mới (`v100-B`).
