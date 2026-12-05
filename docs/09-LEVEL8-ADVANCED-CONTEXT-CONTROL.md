# 09. Roleplay Harness — Level 8: Advanced Context Control (ACC)

**Status:** Bản đặc tả đề xuất, chưa triển khai hoặc benchmark.  
**Scope:** Tùy chỉnh context dành cho người dùng nâng cao; mở rộng Harness V1 và [08-LEVEL7-COGNITIVE-KNOWLEDGE.md](08-LEVEL7-COGNITIVE-KNOWLEDGE.md).  
**Quyết định kiến trúc:** [06-ADR.md](06-ADR.md) (`ADR-011`)  
**Runtime:** Tối đa 2 LLM API call/generation; ACC không tự gọi LLM.

> [!NOTE]
> **Tích hợp vào Kế hoạch V1 (`ADR-011` — Hoàn thiện toàn bộ phạm vi Server-Side):**
> - ACC là tính năng **opt-in** (`enabled: false`, `default_mode: automatic` ở `Milestone V0.1`), được triển khai thành **Phase 8** trong [05-TESTING-BENCHMARKS-AND-ROADMAP.md](05-TESTING-BENCHMARKS-AND-ROADMAP.md) để khép kín toàn bộ bộ tính năng phía server của engine.
> - Chạy **100% cục bộ (`0` LLM call phát sinh thêm)**; ngân sách tùy chọn (`1,000` cognition / `800` expression tokens) được trích **bên trong** ngân sách input sẵn có (`8,000` Cognition / `4,000` Expression), không cộng thêm vào giới hạn tổng.
> - Toàn bộ bộ đếm theo phiên/nhánh (`sticky_turns`, `cooldown_turns`, `activation_count`) được lưu theo `branch_id` trong SQLite (`acc_branch_states`) và nhân bản nguyên tử trong **Copy-on-Fork** transaction (`ADR-004`).
> - Các bất biến an toàn bắt buộc: `allow_core_prompt_override: false`, `allow_state_mutation_from_injection: false`, `allow_arbitrary_code_execution: false`, `Prompt Override ≠ State Override`.

## 1. Mục tiêu và phạm vi

ACC hợp nhất System Prompt tùy chỉnh, Lorebook, Author's Note, Example Dialogue và các cơ chế chèn context thành một hệ thống cấu hình chung. ACC không thay thế World State, Cognitive Knowledge Layer, Decision Engine, Authority System hoặc các chính sách bắt buộc của model/provider.

Mặc định người dùng không cần quản lý prompt. Engine tự xây dựng request dựa trên state, character profile, knowledge, memory và execution plan. ACC là tính năng opt-in.

| Chế độ | Quyền tùy chỉnh |
|---|---|
| Automatic (default) | Engine tự quản lý context, dùng preset mặc định |
| Advanced | Lorebook, prompt bổ sung, Author's Note, style, trigger cơ bản |
| Expert | Prompt theo model, scope, state-driven trigger, placement, priority, budget, inspector |

Cả ba dùng chung runtime. Chế độ Author (quyền sửa thế giới) là một cấu hình độc lập, không mặc nhiên bật khi chọn Expert.

## 2. Hợp nhất chức năng

| Tính năng | Loại entry | Mục đích |
|---|---|---|
| System Prompt bổ sung | instruction | Hướng dẫn nhận thức hoặc diễn đạt |
| Lorebook | knowledge | Dữ kiện, mô tả và tri thức |
| Author's Note | instruction | Định hướng nhịp truyện và văn phong |
| Example Dialogue | example | Few-shot theo nhân vật |
| Stylebook | style | Giọng văn và cách thể hiện |
| Scene Note | scene_context | Bối cảnh tạm thời |
| Character Note | character_context | Ghi chú bổ sung cho nhân vật |

Các entry dùng chung activation, scope, placement, lifetime và budget, nhưng giữ riêng loại nội dung và quyền hạn. Nội dung lore không trở thành chỉ thị hệ thống chỉ vì có priority cao.

## 3. Kiến trúc tích hợp

```mermaid
flowchart TD
    U["User input"] --> K["Turn manager and S0"]
    K --> C["Context and Question Engine"]
    P["ACC profile and entries"] --> I["Injection Engine"]
    W["World State and graphs"] --> C
    R["Memory RAG and L7 Knowledge"] --> C
    C --> A["Cognition Context Compiler"]
    I --> A
    A --> D["Cognition - API 1"]
    D --> S["Validation and Decision Engine"]
    S --> E["Execution Contract and S2"]
    E --> B["Gemma Context Compiler"]
    I --> B
    B --> G["Gemma - API 2"]
    G --> V["Output Validation"]
    V --> T["Atomic Commit and UI"]
    T --> K
    V -->|Invalid| F["Abort or local fallback"]
```

ACC được đánh giá trước từng request. Model Cognition dùng state đầu lượt và input đã lọc; Gemma dùng projected state, speaker đã chọn, execution plan và phạm vi nhận thức tương ứng. Không dùng projected state làm sự thật chính thức trước commit.

## 4. System Prompt Control

Tách prompt thành các module, thay vì một textbox thay thế toàn bộ prompt hệ thống.

| Module | Chủ sở hữu | User chỉnh? |
|---|---|---|
| Core role and safety/policy | Engine/provider | Không |
| Output contract and schema | Engine | Không qua ACC |
| Cognition instructions | Engine preset + user extension | Phần extension |
| Expression instructions | Engine preset + user extension | Phần extension |
| Genre and style | Preset/user | Có |
| Character-specific instruction | Character/user | Có trong scope |
| Author's Note | User | Có |
| Dynamic state / execution plan | Runtime | Chỉ xem; sửa qua state editor có quyền |

Cognition: mặc định chỉ thị tiếng Anh, evidence gốc tiếng Việt, output Semantic IR. Gemma: chỉ thị và output tiếng Việt. Cho phép user chọn ngôn ngữ extension; không tự dịch ở runtime. Tùy chỉnh cognition có thể ảnh hưởng đề xuất hành vi; tùy chỉnh expression không được đảo ngược quyết định đã khóa.

Prompt Compiler ánh xạ các phần thành role/message phù hợp với provider, giữ ranh giới tin cậy. Dữ liệu import (card, lore, examples) không được nâng thành chỉ thị đặc quyền. Không hứa rằng các chỉ thị trong prompt luôn được model tuân thủ.

## 5. Lorebook tích hợp

### 5.1. Scope

- Global (dùng chung cho các world được chọn).
- World, scene, session, branch.
- Character, group hoặc knowledge audience cụ thể.
- Cognition, expression hoặc cả hai.

Scope là điều kiện áp dụng, không tự cấp quyền nhận thức. Lore bí mật cần ACL riêng. Dữ liệu chỉ dành cho narrator/engine không tự xuất hiện trong context NPC. Một lore entry không tự tạo vật phẩm, NPC hay thay đổi vị trí; muốn cập nhật thực tại phải qua World Compiler hoặc state transaction có thẩm quyền.

### 5.2. Activation

| Trigger | Nguồn |
|---|---|
| always | Cấu hình |
| keyword / regex | Text đã lọc theo quyền |
| semantic | Embedding local và ngưỡng đã hiệu chuẩn |
| entity | Entity ID xuất hiện |
| location / time | World State |
| emotion / relationship | Character State |
| activity / goal / plot | Runtime State |
| speaker / action | Execution Plan, chủ yếu trước Gemma |
| recursive | Entry được kích hoạt trước đó |

Hỗ trợ `all`, `any`, `not`. Thiếu dữ liệu trả unknown, mặc định không kích hoạt điều kiện cần dữ liệu đó. Trigger không được tự suy diễn quyền truy cập. Regex giới hạn độ phức tạp/thời gian; recursive activation giới hạn độ sâu và loại chu trình.

### 5.3. Entry schema mẫu

```yaml
id: kitchen_evening_001
version: 1
enabled: true
kind: knowledge
content: |
  Nhà bếp có cửa sổ hướng ra sân và một chiếc bàn gỗ nhỏ.
language: vi-VN
scope:
  world_ids: [house_01]
  target_models: [cognition, expression]
  character_ids: []
access:
  policy: perception_or_known
activation:
  all:
    - type: location
      subject: context_character
      equals: kitchen
placement:
  section: world_lore
  priority: 70
lifetime:
  sticky_turns: 0
  cooldown_turns: 0
  expires_at_world_time: null
budget:
  max_tokens: 150
conflict:
  group: kitchen_description
  strategy: prefer_authoritative_source
```

`character_ids: []` trong ví dụ nghĩa là không giới hạn thêm đối tượng, nhưng ACL vẫn bắt buộc. Entry khai báo quyền không được tự cấp quyền vượt quá người tạo. `context_character` phải được resolve riêng cho từng NPC.

## 6. Unified Injection Registry

| Field | Kiểu / phạm vi | Ghi chú |
|---|---|---|
| id, version | string, integer | Định danh và version |
| kind | enum | instruction, knowledge, example, style, scene_context, character_context |
| content, language | string | Giữ nguyên text gốc |
| enabled | boolean | Bật/tắt |
| target_models | enum[] | cognition, expression |
| world/scene/session/branch/character scope | ID[] | Điều kiện phạm vi |
| access_policy | policy reference | Bắt buộc kiểm tra |
| activation | typed condition tree | Không thực thi code do user nhập |
| activation_probability | 0..1 | Seeded RNG, tùy chọn |
| similarity_threshold | 0..1 | Phụ thuộc embedding normalization |
| scan_depth | integer | Số event được phép quét |
| priority | integer 0..100 | Chỉ ưu tiên trong cùng lớp thẩm quyền |
| placement.section | enum | world_lore, character, history, examples, author_note... |
| insertion_depth | integer/null | Tính trong history đã lọc, không phải raw history |
| max_tokens | integer | Giới hạn mỗi entry |
| sticky_turns, cooldown_turns, activation_delay | integer | Tính theo committed turn |
| recursive_depth | integer | Có trần toàn engine |
| exclusion_group | string/null | Xử lý xung đột cùng nhóm |
| conflict_policy | enum | merge, highest_priority, prefer_authoritative_source, reject_conflict |
| source, owner, provenance | metadata | Audit, import, phân quyền |

Không cho phép user nhập callback JavaScript/Python tùy ý vào activation hoặc template. Template chỉ dùng các biến được whitelist, resolve theo ACL và escape dữ liệu phù hợp.

## 7. Authority và conflict resolution

Phân biệt ba khái niệm: authority (quyền), priority (ưu tiên nạp) và placement (vị trí nạp). Chúng không thay thế nhau.

- Ràng buộc bắt buộc của engine/provider, schema, ACL và quyền tự quyết không thể bị ACC ghi đè.
- Với dữ kiện thế giới: committed state và nguồn canon có thẩm quyền ưu tiên hơn lore mô tả cũ. Xung đột phải được đánh dấu; không tự commit retcon.
- Với chỉ thị mềm cùng scope: user extension có thể ưu tiên hơn preset mặc định, nhưng phải tương thích execution contract, quyền hạn và thiết lập world.
- Với dữ liệu riêng tư: chỉ cấp context theo từng NPC; không quét hoặc retrieve nội dung trái quyền dù keyword khớp.
- Prompt Override không đồng nghĩa State Override. State Override phải có thao tác Author Mode riêng, validation, transaction, audit và branch.

Một request dùng chung cho nhiều NPC vẫn có nguy cơ lẫn thông tin giữa các NPC; ACC không thể cam kết cô lập tuyệt đối ở tầng inference. User cũng không được dùng ACC để vượt qua giới hạn của model/provider.

## 8. Prompt Compiler algorithm

```text
1. Resolve active ACC profile and immutable configuration version.
2. Load authoritative state and stage-specific context.
3. Filter entries by enabled, scope, model, branch and ACL.
4. Evaluate typed triggers on authorized inputs only.
5. Resolve recursive activation with visited set and bounded depth.
6. Deduplicate and resolve conflicts within authority classes.
7. Rank optional entries by priority and relevance.
8. Reserve mandatory context and output budget.
9. Pack eligible entries within remaining token budget.
10. Assemble provider-compatible request preserving instruction/data boundaries.
11. Record activation/rejection trace and context hash.
```

Nếu context bắt buộc vượt budget, không cắt ACL, schema hoặc execution contract để nhét lore; báo lỗi hoặc giảm phạm vi generation một cách hợp lệ. Token count dùng tokenizer của model nếu khả dụng; nếu ước lượng thì ghi rõ.

## 9. Default configuration (đề xuất)

```yaml
advanced_context_control:
  enabled: false
  default_mode: automatic
  allow_user_extensions: true
  allow_core_prompt_override: false
  allow_state_mutation_from_injection: false
  allow_arbitrary_code_execution: false
  enforce_knowledge_acl: true
  enforce_branch_scope: true
  preserve_original_language: true
  limits:
    max_active_entries_per_request: 20
    max_tokens_per_entry: 400
    max_recursive_depth: 2
    max_scan_events: 20
    cognition_optional_budget_tokens: 1000
    expression_optional_budget_tokens: 800
  retry:
    pin_profile_version: true
    pin_activation_seed: true
    allow_explicit_recompile: true
  inspector:
    enabled_in_expert_mode: true
    redact_private_context: true
```

Budget ACC là phần nằm trong input budget hiện tại (baseline Cognition 8.000, Expression 4.000), không cộng thêm mặc định. Giá trị trên là baseline chưa benchmark.

## 10. Prompt Inspector và UI

Advanced Settings: tabs System Prompt, Lorebook, Author's Note, Examples, Presets. Expert Mode thêm Trigger Builder, Placement, Token Budget, Context Inspector. Hỗ trợ enable/disable từng entry, reset default, duplicate, import/export, preview và preset theo world/model.

Inspector cho biết stage, entry ID, activation reason, rejection reason, source, scope, priority, placement, token estimate/actual, budget và config version. Chỉ hiển thị context mà người dùng có quyền xem; redaction dữ liệu bí mật, credentials, policy nội bộ/provider và trace riêng tư. Không gọi thêm LLM để preview; preview local chỉ phản ánh state hiện tại hoặc checkpoint đã có, không dự đoán chính xác speaker chưa được chọn.

## 11. Retry và branching

| Thao tác | ACC behavior | API calls |
|---|---|---:|
| Full Retry | Rebuild từ S0, mặc định pin config cũ; seed theo retry policy | 2 |
| Decision Retry | Reuse S1 nếu cognition config tương thích; compile Gemma theo plan mới | 1 |
| Expression Retry | Reuse S2; chỉ recompile expression context được phép | 1 |
| Switch Branch | Load committed snapshot và metadata; không tự chạy lại trigger | 0 |
| Edit Cognition Prompt/Lore | Invalidate S1/S2 nếu dependency đổi; full retry khi áp dụng cho lượt cũ | 2 |
| Edit Expression-only Prompt/Lore | Có thể reuse S2 nếu không ảnh hưởng quyết định hay ngữ nghĩa bắt buộc | 1 |

Sticky, cooldown, activation counts được lưu theo branch và chỉ commit khi generation được chấp nhận. Retry không cộng dồn counter. Profile edit mặc định áp dụng cho lượt sau; tái tạo lượt cũ bằng cấu hình mới phải là thao tác rõ ràng. Lưu profile_version, entry_versions, activation_seed, active_entry_ids, context_hash và token counts để truy vết.

## 12. Test và tiêu chí nghiệm thu

| Case | Expected |
|---|---|
| ACC off | Pipeline mặc định không phụ thuộc user injection |
| Lore keyword khớp bí mật NPC khác | Không đưa nội dung vào context trái quyền |
| Lore mâu thuẫn World State | State giữ nguyên, trace conflict |
| Prompt yêu cầu Gemma đảo intent | Không cho thay đổi hiệu ứng state; semantic validation best effort |
| Recursive lore tạo vòng lặp | Dừng bằng visited set / depth cap |
| Optional context quá budget | Cắt entry tùy chọn, giữ mandatory context |
| Expression-only edit | Có thể retry Gemma nếu checkpoint hợp lệ |
| Cognition edit | Checkpoint phụ thuộc bị invalidate |
| Retry/switch branch | Không rò memory hoặc activation counters giữa nhánh |
| Imported prompt độc hại | Không cấp quyền thực thi, không nâng trust level |
| API budget | ACC không tạo thêm LLM request |

## 13. Source structure

```text
context/
  injection_registry
  trigger_evaluator
  scope_resolver
  conflict_resolver
  prompt_compiler
  context_budget
  context_inspector
prompts/
  core/
  presets/
  extensions/
lorebooks/
  global/
  worlds/
  characters/
config/
  acc_profiles/
tests/
  injection_tests/
  prompt_compiler_tests/
  branch_context_tests/
```

Có thể tích hợp vào module context/prompt registry hiện có; không cần service riêng. Import Character Card/Lorebook từ hệ sinh thái khác có thể là adapter riêng, cần xác định phiên bản định dạng và kiểm thử tương thích trước khi công bố hỗ trợ.

## 14. Kết luận

ACC là lớp tùy chỉnh tự nguyện dành cho power user. Level 7 cung cấp tri thức diễn giải chung; ACC cho người chơi quyền điều chỉnh context theo sở thích trong phạm vi được cấp phép. Engine giữ quyền xác định state, Decision Engine giữ quyền chọn hành vi, Gemma giữ quyền diễn đạt trong Execution Contract. Tính năng không bảo đảm điều khiển tuyệt đối suy luận nội bộ của LLM.
