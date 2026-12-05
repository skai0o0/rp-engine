# 10. RP Lab — Level 9: UX/UI & Presentation Layer

> **Version:** 1.0 — Design draft  
> **Scope:** Release A (Code-only MVP) và Release B (Full Immersive Experience)  
> **Dependencies:** Roleplay Harness Level 1–8 ([README.md](README.md)), [07-QUANTITATIVE-BANK.md](07-QUANTITATIVE-BANK.md), [08-LEVEL7-COGNITIVE-KNOWLEDGE.md](08-LEVEL7-COGNITIVE-KNOWLEDGE.md), [09-LEVEL8-ADVANCED-CONTEXT-CONTROL.md](09-LEVEL8-ADVANCED-CONTEXT-CONTROL.md)  
> **Kiến trúc & Stack tham chiếu:** [01-TECH-STACK.md](01-TECH-STACK.md) · [03-DATA-MODELS-AND-SCHEMAS.md](03-DATA-MODELS-AND-SCHEMAS.md) · [06-ADR.md](06-ADR.md) (`ADR-012`)  
> **Primary language:** vi-VN  
> **Status:** Đặc tả đề xuất, chưa triển khai hoặc benchmark.

> [!NOTE]
> **Đồng bộ Kiến trúc V1 & Hạ tầng Self-Host (`ADR-008`, `ADR-009`, `ADR-012`):**
> - Theo §13.3 ("Không bắt buộc thay thư viện hiện tại nếu repository đã có giải pháp tương đương"), stack Frontend chuẩn của `rp-engine` là **`Next.js` (App Router) + React 19 + TypeScript (strict) + Tailwind CSS + shadcn/ui + Lucide + Zustand + TanStack Query + React Hook Form + Zod + `openapi-typescript`**.
> - **Bảo mật BYOK / API Key (`ADR-009`):** API key LLM (`OPENROUTER_API_KEY`, `GOOGLE_AI_STUDIO_API_KEY`) chỉ lưu tại `.env` phía backend (`127.0.0.1`); tuyệt đối không lưu plaintext secret key vào `LocalStorage` của trình duyệt.
> - **Lộ trình dựng sớm (`Milestone V0.1` → Release A → Release B):** `Milestone V0.1` dựng **Workbench 2 cột + Safe SSE** đóng vai trò giao diện **Author / Debug** sớm để chạy Golden E2E 3 lượt; sau đó mở rộng lên **Release A (Code-only MVP: Dual Presentation `Adventure` + `Story` qua `Presentation Service + Visibility Resolver`)** rồi **Release B (FULL Experience)**.

## 0. Product vision & design principles

RP Lab nằm ở giao điểm giữa AI Roleplay, RPG Sandbox, Life Simulation và Visual Novel. Engine mô phỏng thế giới; Client quyết định cách người chơi trải nghiệm thế giới đó.

Hai Presentation Mode dùng chung một engine, một session, một timeline và cùng trạng thái thế giới:

- **Adventure Mode:** Game-oriented UX; khám phá, mục tiêu, tài nguyên, kỹ năng, tương tác và tiến triển.
- **Story Mode:** Visual novel UX; câu chuyện, cảm xúc, nhân vật, văn phong, ký ức và không khí.

Phân khúc nam thiên về gamification và nữ thiên về visual novel là giả thuyết thiết kế, không phải giới hạn giới tính hay kết quả nghiên cứu người dùng. Bất kỳ người chơi nào cũng được tự chọn mode. Genre, Presentation Mode và Information Visibility là ba trục độc lập.

**Engine First, Presentation Second, Assets Last.**

| Release | Mục tiêu | Điều kiện |
|---|---|---|
| A — MVP | Chứng minh trải nghiệm nhập vai và mô phỏng có trạng thái | Không yêu cầu asset riêng, image generation, TTS hoặc animation nhân vật |
| B — FULL | RPG Sandbox và Visual Novel hoàn thiện | Kế thừa MVP, bổ sung gameplay plugins, asset registry và cinematic presentation |

MVP ở đây là phạm vi Client code-only, giả định những interface engine cần thiết đã sẵn sàng. Không cần đợi toàn bộ Level 1–8 hoàn thiện mới bắt đầu frontend. Không bắt buộc cài mọi tính năng FULL để một session hoạt động.

---

# PHẦN I — MVP: CODE-ONLY EXPERIENCE

## 1. Shared UX & Design System

Cả hai mode dùng chung component library, dữ liệu và logic tương tác; khác nhau ở bố cục, typography, màu sắc và mức độ ưu tiên thông tin. Mobile-first, responsive desktop, không xây hai ứng dụng độc lập.

| Token / thành phần | Adventure | Story |
|---|---|---|
| Background | `#10151E` | `#211814` |
| Surface | `#1D2633` | `#382923` |
| Accent | `#A5B4FC` | `#D3AC7C` |
| Border | `#344154` | `#594438` |
| Primary text | `#E5EDF7` | `#F1DBC0` |
| Secondary text | `#9CAABD` | `#BFA58C` |
| Typography | Be Vietnam Pro | Noto Serif + Be Vietnam Pro |
| Layout | Dashboard + Chat | Chapter + Dialogue |
| Icon | Lucide | Lucide |
| Avatar mặc định | Initial + màu định danh | Initial + viền |
| Animation | CSS transition | CSS transition / typewriter tùy chọn |
| Asset bắt buộc | Không | Không |

Font có thể dùng fallback hệ thống khi không tải được font tùy chỉnh. Ảnh do người dùng cung cấp được hỗ trợ nhưng không phải điều kiện chạy. Dùng border nhẹ, khoảng trắng, typography rõ ràng, hạn chế glow/gradient và hiệu ứng gây mất tập trung.

### 1.1. Component foundation

- AppShell, Header, Navigation, Drawer, BottomSheet, Dialog, Tabs, Tooltip.
- WorldCard, CharacterCard, Avatar, PresenceBadge, LocationNode, StatBar.
- MessageSegment, SpeakerHeader, NarrativeBlock, ThoughtBlock, DialogueChoice, ActionButton.
- Composer, TimelineItem, BranchSelector, JournalEntry, InventoryItem.
- EmptyState, ErrorState, GenerationStatus, LoadingSkeleton.
- Form controls, schema validation, accessible labels, keyboard navigation, reduced motion.

### 1.2. Experience switching

Đổi Adventure ↔ Story chỉ cập nhật presentation preference. Không gọi LLM, không chuyển cảnh, không thay đổi trạng thái NPC, không tạo timeline mới. Giữ session ID, active branch, state version và vị trí đọc nếu có thể.

## 2. Information Architecture

```mermaid
flowchart TD
    APP["RP Lab"] --> HOME["Home"]
    APP --> LIB["Library"]
    APP --> STUDIO["Creator Studio"]
    APP --> SET["Settings"]
    HOME --> RESUME["Continue Playing"]
    LIB --> WORLD["World Library"]
    LIB --> CHAR["Character Library"]
    LIB --> SAVE["Saved Sessions"]
    WORLD --> DETAIL["World Detail"]
    DETAIL --> INIT["Session Setup"]
    INIT --> PLAY["Roleplay Client"]
    SAVE --> PLAY
    RESUME --> PLAY
    PLAY --> RPG["Adventure Mode"]
    PLAY --> VN["Story Mode"]
    STUDIO --> WC["World Editor"]
    STUDIO --> CC["Character Editor"]
    STUDIO --> SC["Scenario Editor"]
    SET --> MODEL["AI Configuration"]
    SET --> ACC["Advanced Context Control"]
```

| Screen | Nội dung và hành động |
|---|---|
| Home | Tiếp tục chơi, session gần đây |
| World Library | Tạo, import, chỉnh sửa, xóa world |
| Character Library | Tạo, import, chỉnh sửa, xóa character |
| World Detail | Giới thiệu, dàn nhân vật, scenario, thông tin world |
| Session Setup | Persona, scenario, AI preset/model, presentation mode |
| Roleplay Client | Hội thoại, lựa chọn và hành động tự do |
| Character Profile | Thông tin, quan hệ, hoạt động đã biết |
| World Map | Sơ đồ địa điểm, đường kết nối, di chuyển |
| Journal | Sự kiện, ký ức, mục tiêu, chương truyện |
| Saved Sessions | Save, load, rename, branch |
| Creator Studio | Editor world, character, scenario cơ bản |
| Settings | Appearance, model, BYOK, preferences |
| Advanced Settings | System Prompt, Lorebook, Author's Note, Context Inspector |

Mobile navigation: Home, Library, Studio, Profile/Settings. Discover/Marketplace là FULL; thư viện world cá nhân vẫn có trong MVP. Khi vào session, ẩn navigation cấp ứng dụng và cung cấp nút quay lại rõ ràng.

## 3. Onboarding & Model Selection

```mermaid
flowchart TD
    A["Welcome"] --> B["Choose Adventure or Story"]
    B --> C["Choose World"]
    C --> D["Choose or Create Persona"]
    D --> E["Choose AI Style"]
    E --> F["Initialize Session"]
    F --> G["Start Roleplay"]
```

| Preset UX | Trải nghiệm |
|---|---|
| Tự nhiên | Đối thoại đời thường, phản ứng vừa phải |
| Điện ảnh | Không khí, biểu cảm, miêu tả cảnh |
| Sâu sắc | Tập trung động cơ và tâm lý |
| Phiêu lưu | Khám phá, hành động, nhịp nhanh |
| Lãng mạn | Cảm xúc tinh tế, phát triển quan hệ tự nhiên |
| Tùy chỉnh | Chọn model, provider, temperature và prompt bổ sung |

Preset ánh xạ đến Genre Profile, Voice Profile, Narrative Pacing và Expression Configuration; không nhất thiết mỗi preset là một model khác. Danh sách model Cognition và hai lựa chọn Gemma cho Expression theo [ADR-002](06-ADR.md); mỗi lượt chọn một profile mỗi vai trò.

## 4. Core Roleplay — Feature Checklist

### 4.1. Core Interaction

- [ ] Chat 1-1.
- [ ] Group roleplay nhiều NPC, NPC tương tác với nhau.
- [ ] Nói trực tiếp, nhắn tin riêng, nhắn tin nhóm.
- [ ] Phân tách Speech / Action / Thought / OOC.
- [ ] Free-text input luôn khả dụng.
- [ ] Suggested actions và dialogue choices.

### 4.2. World Interaction

- [ ] Hiển thị vị trí hiện tại và World Clock.
- [ ] Danh sách NPC đang hiện diện.
- [ ] Hoạt động NPC mà người chơi quan sát được.
- [ ] Location Graph dạng node/edge.
- [ ] Di chuyển bằng UI hoặc free text.
- [ ] Inventory cơ bản.
- [ ] Danh sách hành động khả thi hoặc có thể thử.

### 4.3. Character Interaction

- [ ] Character Profile.
- [ ] Quan hệ dưới dạng nhãn hoặc chỉ số được phép biết.
- [ ] Relationship Graph.
- [ ] Xưng hô theo Address Matrix.
- [ ] Lịch sử tương tác.
- [ ] Nhật ký sự kiện và ký ức.

### 4.4. Session Management

- [ ] Auto-save sau commit.
- [ ] Save / Load / Rename session.
- [ ] Expression Retry, Decision Retry, Full Retry.
- [ ] Response Swipe / Switch Response.
- [ ] Edit User Input.
- [ ] Timeline Branching.
- [ ] Export / Import Session.

### 4.5. Customization

- [ ] Adventure / Story Mode.
- [ ] Player / Author Mode.
- [ ] Persona Editor.
- [ ] Model Selection / BYOK.
- [ ] System Prompt Editor bổ sung, Lorebook Editor, Author's Note.
- [ ] Context Inspector trong chế độ nâng cao có quyền truy cập.

Advanced Context Control (Level 8) mặc định không yêu cầu cấu hình. Không dùng các tùy chỉnh prompt để ghi đè trực tiếp World State hoặc ràng buộc runtime.

## 5. Interaction Composer

Composer mặc định hỗ trợ free text, đồng thời cung cấp structured segments tùy chọn. Một tin nhắn có thể chứa nhiều segment theo đúng thứ tự xuất hiện.

| Type | UI | Engine semantics |
|---|---|---|
| `speech` | Lời nói | Phân phối theo channel, target, perception |
| `action` | Hành động | Intent/attempt, engine giải quyết kết quả |
| `thought` | Suy nghĩ | Owner-only, không chuyển thành lời nói |
| `ooc` | Chỉ thị ngoài vai | Authority System kiểm tra quyền |

Channels: direct/scene, private message, group message. Target picker chỉ hiển thị đối tượng phù hợp với channel và thông tin người chơi được phép biết.

Ví dụ payload minh họa, không phải contract API đã chốt:

```json
{
  "session_id": "session_01",
  "branch_id": "branch_a",
  "expected_state_version": 99,
  "client_request_id": "req_100",
  "segments": [
    {"type": "action", "content": "Tôi đặt tài liệu xuống bàn.", "modality": "attempted"},
    {"type": "speech", "channel": "direct", "target_ids": ["bella"], "content": "Mai cậu có rảnh không?"},
    {"type": "thought", "content": "Không biết cô ấy có muốn đi cùng mình không.", "visibility": "owner_only"}
  ]
}
```

Server xác định actor, quyền, modality và visibility cuối cùng; không tin các trường quyền hạn do client tự khai báo. Private thought được bảo vệ khỏi context NPC. OOC không tự động có quyền Author.

## 6. Adventure Mode — MVP

### 6.1. Gameplay loop

```mermaid
flowchart LR
    E["Explore"] --> D["Decide"]
    D --> I["Interact"]
    I --> R["Resolve"]
    R --> P["Progress"]
    P --> E
```

Mục tiêu: cảm giác game đến từ những gì engine thực sự mô phỏng, không phải trang trí chatbot bằng thanh EXP giả.

### 6.2. Wireframe mobile (text/CSS only)

```text
┌─────────────────────────────────┐
│ ‹ Adventure           Map · ... │
│ Ngày 12 · 19:45                 │
│ PHÒNG KHÁCH                     │
├─────────────────────────────────┤
│ Năng lượng 72%  | NPC 2/3      │
│ Vật phẩm 8      | Mục tiêu 2/3 │
│ Alice [A]  Bella [B]  Celine [?]│
├─────────────────────────────────┤
│ Bella                           │
│ *Đặt tập tài liệu xuống bàn.*   │
│ Mai cậu định đến lúc mấy giờ?    │
│                                 │
│ [Trò chuyện] [Di chuyển]        │
│ [Quan sát]    [Vật phẩm]        │
│ Nhập hành động hoặc lời nói... ↑│
├─────────────────────────────────┤
│ Map · Inventory · Player · Log  │
└─────────────────────────────────┘
```

Desktop: left sidebar World HUD/Map/Goals; center roleplay chat and composer; right sidebar character presence/profile/relationships. Mobile chuyển sidebar thành bottom sheet hoặc drawer.

### 6.3. Gameplay scope

| Feature | MVP implementation |
|---|---|
| Player Physical Stats | Đọc Physical State: health, energy, fatigue, v.v. |
| Needs | Đọc Needs State, hiển thị theo world config |
| Skills | Hiển thị proficiency hiện tại, không cần skill tree |
| Goals | Goal State đã biết |
| Inventory | Text + icon, object/quantity/condition |
| Map | Location Graph, discovered nodes |
| Calendar | World Clock, lịch trình được phép biết |
| Relationship Dashboard | Social Graph đã lọc quyền |
| Quest | Checklist từ Goal State, không phải quest engine riêng |
| Action Menu | Action Registry + preconditions |
| Event Log | Committed Semantic Events đã lọc |
| Level & EXP | FULL |
| Economy / Crafting | FULL |
| Combat | FULL, tùy world |
| Achievements | FULL |

Ví dụ Player Dashboard (giá trị giả lập, không phải state thực): health 100/100, energy 72/100, hunger 35/100, fatigue 28/100; kỹ năng giao tiếp 75/100, tổ chức 65/100, nấu ăn 30/100. Chỉ hiển thị những thuộc tính được world bật; không tự suy diễn trạng thái tâm lý của người chơi.

Gameplay progression không đồng nhất với character relationship. Không có quy tắc tự động tăng tình yêu theo số lần nhắn tin hoặc EXP.

## 7. Story Mode — MVP

### 7.1. Art direction không cần asset

Nền espresso tối, vàng nến, serif cho chương truyện và văn xuôi, sans-serif cho controls. Sử dụng spacing, chapter header, typography, nhấn speaker và phân đoạn nội dung để tạo cảm giác đọc tiểu thuyết.

```text
┌─────────────────────────────────┐
│ ‹ Story                    ... │
│           CHƯƠNG IV             │
│    Một buổi tối bình yên        │
│    Phòng khách · Tối thứ Sáu    │
├─────────────────────────────────┤
│       [A] Alice   [B] Bella     │
│                                 │
│ Bella                           │
│ Cô đặt tập tài liệu xuống bàn,  │
│ khẽ ngả người ra sau.           │
│                                 │
│ Mai cậu định đến lúc mấy giờ?    │
│                                 │
│ [Khoảng tám giờ nhé?]            │
│ [Để tôi xem lại lịch đã.]        │
│ Viết tiếp câu chuyện...       ↑ │
├─────────────────────────────────┤
│ Nhân vật · Kỷ niệm · Nhật ký    │
└─────────────────────────────────┘
```

Desktop: vùng đọc chính và panel lịch sử/nhân vật/lựa chọn có thể thu gọn. Mobile ưu tiên dialogue, chapter, composer và các sheet phụ.

### 7.2. Features & implementation

| Feature | Code-only implementation |
|---|---|
| Chapter Heading | Typography + Narrative State |
| Scene Transition | CSS fade, có tùy chọn giảm chuyển động |
| Active Speaker | Highlight theo speaker ID |
| Dialogue Box | Structured message renderer |
| Character Presence | Avatar list, initials hoặc ảnh upload |
| Inner Monologue | Segment styling, theo visibility policy |
| Narration | Serif typography |
| Typewriter Effect | CSS/JavaScript, có skip và tắt |
| Story Reading Mode | Hiển thị lần lượt message, xem lại full history |
| Dialogue Choices | Button components, validated intent |
| Memory Album | Text cards từ committed memories |
| Story Timeline | Timeline component, chapter/branch markers |
| Relationship Journal | Semantic event summaries và cảm nhận có căn cứ |

Không cần image generation, TTS, cinematic stage bằng ảnh, animation nhân vật hoặc sản xuất âm thanh trong MVP. Chapter có thể đóng khi scene transition hợp lệ và narrative milestone xảy ra; không cần truyện được viết sẵn.

## 8. World Navigation, Presence & Relationship Views

### 8.1. Location Graph

```mermaid
flowchart LR
    L["Phòng khách"] --- K["Nhà bếp"]
    L --- H["Hành lang"]
    H --- B["Phòng ngủ"]
    H --- T["Phòng tắm"]
```

Node hiển thị tên, trạng thái đã khám phá, vị trí hiện tại, đường di chuyển và thông tin được phép biết. Cửa khóa, permission, travel time chỉ hiển thị nếu được engine xác định. Vị trí NPC ở ngoài tầm quan sát có thể là last-known location hoặc unknown.

Click địa điểm tạo move intent. Engine xác thực path và quyền, mô phỏng kết quả rồi commit. Client không tự teleport hoặc cập nhật location chính thức trước commit.

### 8.2. Character Presence System

| Presence | Client rendering |
|---|---|
| In Scene | Avatar/portrait đầy đủ |
| Speaking | Focus hoặc accent border |
| Listening | Hiển thị nếu có căn cứ quan sát |
| Busy | Activity label nếu được biết |
| Away | Avatar thu nhỏ, không xuất hiện trong sân khấu |
| Unreachable | Không thể liên lạc nếu đã xác định |
| Unknown Location | Vị trí chưa xác định |
| Last Known Location | Địa điểm và thời điểm cuối biết được |

Một NPC ở phòng khác gửi private message thì hiển thị thông báo kênh nhắn tin, không đưa NPC vào cảnh hiện tại. NPC hiện diện không có nghĩa bắt buộc nói ở mỗi lượt.

### 8.3. Relationship presentation

Adventure: nhãn quan hệ, mức độ ước lượng, graph và chỉ số được world cho phép. Story: nhật ký, kỷ niệm, diễn đạt định tính như “Dường như cô ấy đã thoải mái hơn khi trò chuyện với bạn” nếu có bằng chứng.

Không tự hiển thị raw trust, affection hoặc emotion bí mật chỉ vì Adventure Mode dùng dashboard. Author/Debug scope tách riêng. Mọi quan hệ có hướng; User → NPC không mặc nhiên được suy ra từ NPC → User.

## 9. Creator Studio & Advanced Settings — MVP

### 9.1. Character creation

1. Identity: tên, tuổi, ngoại hình, vai trò, tiểu sử.
2. Personality: mô tả ngôn ngữ tự nhiên hoặc archetype.
3. Relationships: quan hệ ban đầu.
4. Voice & Style: xưng hô, phương ngữ, ví dụ lời thoại.
5. Appearance: initials mặc định hoặc upload ảnh tùy chọn.
6. Compile: dùng World Compiler nếu khả dụng để tạo profile định lượng, appraisal, knowledge, goal và skill.
7. Review: cho người dùng kiểm tra output trước khi dùng.

### 9.2. World creation

| Basic editor | Advanced / schema editor |
|---|---|
| Tên, mô tả, thể loại | Genre weights |
| Dàn nhân vật | Relationship Matrix |
| Địa điểm | Location Graph cơ bản |
| Bối cảnh mở đầu | Initial State |
| Luật đặc biệt | Rule definitions / action registry được cấp quyền |
| Phong cách trải nghiệm | Gameplay module config |
| Import / export world | Schema validation, compiler output review |

AI-assisted initialization có thể dùng inference ngoài runtime generation budget, cần thông báo chi phí riêng nếu có. Không yêu cầu người chơi biết các trait định lượng để tạo world.

### 9.3. Level 8 integration

- Automatic Mode mặc định: core prompt, context và RAG do engine quản lý.
- Advanced Mode: Lorebook, custom prompt bổ sung, Author's Note, style preset.
- Expert Mode: target model, priority, insertion position, state-driven trigger, token budget, Context Inspector.
- Core instructions, Output Contract, Execution Contract và runtime policy không chỉnh trực tiếp qua prompt editor.
- Tùy chỉnh presentation không phát sinh generative LLM call.

## 10. Information Visibility & Authority

Presentation Mode, information scope và quyền sửa State phải được cấu hình độc lập. Backend thực hiện ACL trước khi trả dữ liệu; không gửi bí mật tới trình duyệt rồi chỉ ẩn bằng CSS.

| Data | Player | Author | Debug |
|---|:---:|:---:|:---:|
| Vị trí bản thân | Có | Có | Có |
| NPC đang nhìn thấy | Có | Có | Có |
| Vị trí NPC bí mật | Không | Có quyền | Có quyền |
| Lời thoại nghe được | Có | Có | Có |
| Suy nghĩ riêng của NPC | Tùy world | Có quyền | Có quyền |
| Quan hệ cảm nhận được | Có | Có | Có |
| Raw emotion / trust | Không mặc định | Có quyền | Có quyền |
| Ký ức người chơi | Có | Có | Có |
| Bí mật chưa khám phá | Không | Có quyền | Có quyền |
| Nhiệm vụ đã biết | Có | Có | Có |
| Plot chưa kích hoạt | Không | Có quyền | Có quyền |
| Candidate actions | Không | Không mặc định | Có quyền |
| Decision probabilities / utility scores | Không | Không mặc định | Có quyền |
| Prompt / RAG trace | Không | Không mặc định | Có quyền |
| Token / latency | Tùy chọn | Tùy chọn | Có |
| World State Delta | Phần được quan sát | Có quyền | Có quyền |

Quyền Author/Debug do server kiểm tra theo chủ sở hữu session và policy. Không đồng nhất việc được xem một trường với quyền sửa trường đó. Trace và API credentials cần được bảo vệ; không đưa secret key vào prompt inspector hoặc export session. Cache/read model cũng phải tách theo scope; khi đổi quyền, xóa dữ liệu không còn được phép truy cập khỏi state client.

## 11. Retry, Save & Timeline UX

| Operation | Adventure label | Story label | Checkpoint | Generative LLM calls |
|---|---|---|---|---:|
| Expression Retry | Rewrite Dialogue | Viết lại lời thoại | S2 | 1 |
| Decision Retry | Reroll Decision | Phản ứng khác | S1 | 1 |
| Full Retry | Retry Encounter | Một khả năng khác | S0 | 2 |
| Switch Response | Load Alternative | Chọn biến thể cũ | S3 | 0 |
| Edit User Input | Edit Action | Viết lại lựa chọn | S0 | 2 |
| Load Checkpoint | Load Save | Trở lại kỷ niệm | Committed version | 0 |

Các số trên chỉ tính generative LLM calls; Decision Model xác suất có thể cần inference riêng nếu chạy remote. Full Retry là mặc định đề xuất; các mode còn lại trong menu mở rộng.

- Retry một generation áp dụng lên toàn bộ response batch, không tự regenerate riêng một NPC rồi giữ nguyên phản ứng phụ thuộc của các NPC khác.
- Mỗi variant có state version và branch tương ứng; không cộng dồn effect của các lần retry.
- Retry lượt cũ tạo nhánh thay thế; giữ các lượt sau của nhánh cũ nguyên vẹn.
- Save chỉ trỏ đến committed version; auto-save sau khi commit thành công.
- Switch response / presentation không yêu cầu inference mới.
- Hiển thị xác nhận trước khi chuyển nhánh có thể làm thay đổi các lượt phía sau; không xóa nhánh cũ ngầm.

## 12. Generation UX & failure handling

Adventure Mode có thể trình bày tiến trình: nhận hành động → phân tích tình huống → mô phỏng thế giới → tạo phản ứng → xác thực. Story Mode ưu tiên trạng thái chờ nhẹ nhàng, tránh thuật ngữ kỹ thuật.

| Runtime phase | Client behavior |
|---|---|
| Input received | Hiển thị input và trạng thái pending |
| Cognition | Thông báo đang xử lý tình huống, không giả vờ biết NPC sẽ nói |
| Decision / Simulation | Có thể hiển thị speaker đã chọn khi được phép |
| Expression | Typing indicator; stream draft nếu được hỗ trợ |
| Validation | Giữ draft chưa commit hoặc đợi output hợp lệ |
| Commit | Áp dụng message batch và state delta chính thức cùng version |
| Failure / Timeout | Hiển thị lỗi dễ hiểu, giữ state trước đó, cho phép retry |
| Cancel | Hủy best-effort; đồng bộ lại state nếu commit đã xảy ra |

Không cập nhật inventory, HP, location, relationship hoặc timeline chính thức từ text stream chưa xác thực. Nếu stream provisional text, phân biệt rõ draft và committed output; không stream dữ liệu chưa qua visibility filter. Chặn gửi trùng hoặc xử lý xung đột bằng request ID/idempotency. Khi reconnect, lấy committed read model mới nhất.

## 13. Presentation API & Client Architecture

```mermaid
flowchart TD
    E["Harness Level 1-8"] --> P["Presentation Service"]
    P --> V["Visibility Resolver"]
    V --> R["Client Read Model"]
    R --> S["Shared Client State"]
    S --> C["Shared Component Library"]
    C --> A["Adventure Renderer"]
    C --> B["Story Renderer"]
    A --> I["Interaction Composer"]
    B --> I
    I --> X["Intent API"]
    X --> E
    T["Design Tokens"] --> A
    T --> B
    U["User Preferences"] --> T
```

### 13.1. Client read models

| View Model | Nội dung |
|---|---|
| `SessionView` | Session ID, branch, version, scene, world time |
| `SceneView` | Địa điểm, background reference, NPC quan sát được |
| `CharacterView` | Tên, avatar, biểu cảm, activity được phép biết |
| `MessageView` | Speaker, typed segments, timestamp, generation ID |
| `PlayerView` | Persona, trạng thái bản thân |
| `ActionView` | Các intent có thể thử, lý do unavailable nếu được biết |
| `WorldMapView` | Địa điểm đã khám phá và đường đi |
| `InventoryView` | Vật phẩm được phép truy cập |
| `RelationshipView` | Quan hệ công khai hoặc cảm nhận được |
| `QuestView` | Mục tiêu và tiến độ đã biết |
| `MemoryView` | Ký ức, sự kiện được phép truy xuất |
| `TimelineView` | Checkpoint, branch, response variants |
| `AssetView` | Avatar/background reference tùy chọn; FULL mở rộng |
| `GenerationView` | Processing status, error, validation/commit result |

### 13.2. Intent contract

Client gửi intent, không ghi thẳng authoritative state. API cần hỗ trợ idempotency, expected state version, branch ID, validation errors và committed version. API path, TypeScript interfaces và schema cụ thể phải được đối chiếu codebase thực tế trước khi implement.

Suggested actions có thể được tạo bằng hard code từ NPC cùng phòng, đường đi, object affordance, hoạt động và câu hỏi đang chờ trả lời. Dialogue choices sáng tạo có thể được đề xuất trong các lượt inference hiện có, nhưng phải xác thực lại theo state cuối lượt. Không thêm generative LLM call chỉ để tạo lựa chọn.

### 13.3. Frontend technology (đề xuất)

| Layer | Technology |
|---|---|
| Frontend | React + TypeScript |
| Build | Vite |
| Styling | Tailwind CSS + CSS Variables |
| Components | shadcn/ui hoặc Radix |
| Icons | Lucide |
| Client State | Zustand |
| Server State | TanStack Query |
| Graph | React Flow |
| Forms | React Hook Form |
| Schema | Zod |
| Streaming | SSE hoặc Fetch Streaming |
| Local UI Preferences | LocalStorage |
| Platform | Responsive Web / PWA |

Không bắt buộc thay thư viện hiện tại nếu repository đã có giải pháp tương đương. LocalStorage dành cho UI preferences không nhạy cảm; BYOK cần lưu trữ theo thiết kế bảo mật riêng, không mặc định lưu plaintext key vào LocalStorage. Chưa kiểm tra repo để quyết định stack cuối cùng.

## 14. Progressive disclosure of features

| Feature group | Casual | Power User | Creator |
|---|:---:|:---:|:---:|
| Roleplay, mode switch, AI style | Có | Có | Có |
| Tạo world/character cơ bản | Có | Có | Có |
| Import / Export | Có | Có | Có |
| Chọn model, BYOK | Ẩn mặc định | Có | Có |
| Advanced Retry / Timeline | Ẩn mặc định | Có | Có |
| State editor có quyền | Ẩn mặc định | Có | Có |
| Lorebook / System Prompt Editor | Ẩn mặc định | Có | Có |
| Context Inspector | Ẩn mặc định | Có quyền | Có quyền |
| World Graph / Relationship Editor | Cơ bản | Cơ bản | Nâng cao |
| Gameplay / Knowledge Pack Editor | Không | Tùy chọn FULL | FULL |
| Publish / Community | Không MVP | FULL | FULL |

Đây là cấp độ phức tạp giao diện, không phải phân chia gói trả phí.

---

# PHẦN II — FULL: IMMERSIVE EXPERIENCE

## 15. Full art direction

Adventure: graphite/blue, RPG HUD, bản đồ minh họa, item icon, progression. Story: espresso/walnut, candle gold, serif, chân dung điện ảnh, background có chiều sâu. Mỗi world có thể có art direction riêng, nhưng UI tokens và interaction patterns giữ nhất quán. Không bắt buộc world fantasy chọn Adventure hoặc world romance chọn Story.

FULL kế thừa toàn bộ chức năng code-only. Khi asset thiếu hoặc dịch vụ media lỗi, renderer quay về text, initials và CSS mà không gián đoạn session.

## 16. Full Adventure Mode — gameplay plugins

| Module | Feature |
|---|---|
| Progression Engine | EXP, Level, progression rules |
| Skill Tree | Mở khóa và phát triển kỹ năng |
| Quest Engine | Objectives, dependencies, conditions, rewards |
| Achievement Engine | Thành tựu dựa trên committed events |
| Economy Engine | Tiền tệ, giao dịch, giá trị vật phẩm |
| Equipment System | Trang bị, slot, modifiers |
| Crafting System | Recipe, requirements, sản xuất vật phẩm |
| Reputation System | Danh tiếng tổ chức/cộng đồng |
| Faction System | Phe phái, thành viên, quyền hạn |
| Exploration System | Discovered locations, fog of war |
| Encounter System | Sự kiện gặp gỡ và thử thách |
| Combat System | Tùy world nếu có nhu cầu |
| Daily Activity System | Hoạt động sinh hoạt, lịch trình |
| Dynamic World Events | Sự kiện thế giới thay đổi theo diễn biến |

Mỗi module là World Plugin cấu hình được, dùng cùng Event Store, Action Registry, State Reducer, Authority System và branch/versioning. Không chuyển gameplay authority sang frontend. Nếu không bật combat, economy hoặc EXP thì ẩn UI tương ứng. World đại học có thể chỉ bật skill, activity và quest.

Các tính năng hiển thị: bản đồ minh họa tương tác, item grid, equipment paper doll, skill tree, quest journal, achievement gallery, faction dashboard, encounter view. Không cần xây 3D game engine ở release này.

## 17. Full Story Mode — cinematic presentation

| Module | Feature |
|---|---|
| Portrait Engine | Chân dung đồng nhất, expression variants |
| Outfit Resolver | Trang phục hiện tại được quan sát |
| Background Resolver | Location/time/weather/environment |
| Cinematic Director | Bố trí nhân vật, focus, framing |
| Scene Transition | Chuyển cảnh động |
| Dynamic Lighting | Thời gian, không khí, môi trường |
| Ambient Audio | Âm thanh môi trường |
| Background Music | Nhạc nền theo scene configuration |
| Character Voice | TTS theo từng nhân vật |
| Voice Direction | Tốc độ, ngữ điệu, cảm xúc được thể hiện |
| Memory Illustration | CG cho sự kiện quan trọng |
| Chapter Cover | Bìa chương |
| Character Route Journal | Theo dõi tuyến nhân vật |
| Cinematic Replay | Xem lại phân cảnh từ committed events |
| Animated Characters | Live2D/sprite animation, tùy chọn |

Cinematic Stage dùng background, portraits, dialogue box và focus theo active speaker. NPC không hiện diện không được xuất hiện trong sân khấu. Expression Resolver dựa trên biểu cảm công khai hoặc được quan sát, không trực tiếp tiết lộ hidden Emotion State. Nhân vật có thể buồn nhưng vẫn cười; sprite phải phản ánh biểu cảm đã thể hiện.

Replay chỉ đọc lại sự kiện đã commit, không làm thay đổi World Clock hoặc gọi lại LLM. Có chế độ full transcript, skip animation, mute audio, text-only và giảm chuyển động.

## 18. Asset System

```mermaid
flowchart TD
    S["Asset Studio"] --> C["Character Assets"]
    S --> W["World Assets"]
    S --> G["Game Assets"]
    S --> A["Audio Assets"]
    C --> R["Asset Registry and Cache"]
    W --> R
    G --> R
    A --> R
    R --> X["Runtime Asset Resolver"]
    E["Visible committed events and read model"] --> X
    X --> RPG["Adventure Renderer"]
    X --> VN["Story Renderer"]
    X --> F["Code-only fallback"]
```

### 18.1. Proposed asset pack sizes

| Asset | Initial target |
|---|---:|
| World Cover | 1/world |
| Character Portrait | 1/character |
| Character Expressions | 8–12/character |
| Character Outfits | 3–5/character |
| Location Background | 1/main location |
| Time-of-day Variants | 3–4/location |
| Item Icons | 1/item type |
| Achievement Icons | 1/achievement |
| Chapter Cover | 1/important chapter |
| Memory CG | Theo milestone |
| Character Voice | 1 voice profile/character |
| Ambient Audio | 2–5/environment type |

Đây là baseline, không bắt buộc phải sản xuất toàn bộ tổ hợp expression × outfit × posture. Ưu tiên layered assets, reuse, caching, lazy load. Không tạo ảnh mới trong mỗi lượt chat. Asset generation/import thuộc Creator Studio hoặc tác vụ media tùy chọn, với chi phí và trạng thái riêng ngoài ngân sách hai lượt generative text LLM.

### 18.2. Asset record (illustrative)

```yaml
asset:
  id: bella_portrait_neutral_v1
  type: character_portrait
  entity_id: bella
  expression: neutral
  outfit: default
  version: 1
  source: user_upload
  uri: asset://bella/neutral/v1
  fallback: bella_avatar_initial
  visibility_policy: character_public_appearance
```

Lưu metadata nguồn gốc, quyền sử dụng, version, fallback và scope. Voice/avatar người thật cần quyền sử dụng phù hợp. Asset URL riêng tư phải tuân thủ ACL.

## 19. Full Creator Studio & ecosystem

| Editor / feature | MVP | FULL |
|---|---|---|
| Character / Persona Editor | Có | Có |
| World / Scenario Editor | Có | Có |
| Lorebook / System Prompt Editor | Có | Có |
| Location Graph Editor | Cơ bản | Trực quan |
| Relationship Editor | Cơ bản | Trực quan |
| Knowledge Pack Editor | Không | Có |
| Portrait / Background Generator | Không | Có |
| Asset Manager | Upload cơ bản | Đầy đủ |
| Voice Designer | Không | Có |
| Quest / Skill Tree Designer | Không | Có |
| Economy Designer | Không | Có |
| Cinematic Scene Editor | Không | Có |
| World Compiler Inspector | Cơ bản | Đầy đủ |
| World Package Export | Có | Có |
| Publish World | Không | Có |
| Community Discovery / Marketplace | Không | Có |

FULL Creator Studio hướng đến game editor dành cho AI Roleplay. World package phải có schema version, manifest, dependencies, asset references và quy trình migration. Publication cần quyền sở hữu, moderation, visibility và version management; không tự công khai session, private memory, BYOK hoặc debug trace.

---

# PHẦN III — MASTER FEATURE MATRIX

| System | MVP | FULL |
|---|---|---|
| Engine Level 1–8 interfaces | Có, theo capability sẵn có | Có |
| Dual LLM Pipeline | Có | Có |
| Decision Model xác suất | Có | Có |
| Stateful Simulation | Có | Có |
| Question-driven RAG / Cognitive Knowledge | Có | Có |
| Advanced Context Control | Tùy chọn | Tùy chọn |
| Adventure / Story Mode | Có | Có |
| Responsive Desktop / Mobile | Có | Có |
| Group Chat / Private Messaging | Có | Có |
| Semantic Composer / Suggested Actions | Có | Có |
| Character Presence / World Clock | Có | Có |
| World Navigation | Có | Có |
| Location Map | Node graph | Illustrated map |
| Relationship Graph | Có | Có |
| Character Stats | Có | Có |
| Inventory | Text/icon | Illustrated |
| Goals & Quests | Checklist | Quest Engine |
| Skills | Proficiency | Skill Tree |
| Character Avatar | Initials/upload | Dynamic portrait |
| Chapter System | Text | Cinematic |
| Memory Journal | Text | Illustrated album |
| Retry & Branching / Save & Load | Có | Có |
| Player / Author Mode | Có quyền | Có quyền |
| Context Inspector | Tùy chọn có quyền | Tùy chọn có quyền |
| Model Configuration / BYOK | Có | Có |
| Dynamic Portraits / Backgrounds | Không | Có |
| Character Animation | Không | Tùy chọn |
| Voice & TTS | Không | Có |
| Ambient Audio / Music | Không | Có |
| Image Generation | Không | Có |
| EXP & Level / Achievements | Không | Có |
| Economy / Crafting / Factions | Không | Có |
| Combat | Không | Tùy world |
| Cinematic Replay | Không | Có |
| Asset Studio | Không | Có |
| Community Discovery / Marketplace | Không | Có |

---

# PHẦN IV — KIẾN TRÚC TỔNG THỂ

```mermaid
flowchart TD
    U["Player"] --> APP["RP Lab Client"]
    subgraph MVP["Release A - Code-only MVP"]
        APP --> CORE["Shared UI Foundation"]
        CORE --> ADV["Adventure Renderer"]
        CORE --> VN["Story Renderer"]
        CORE --> EDIT["Basic Creator Studio"]
        CORE --> ACC["Advanced Context Control"]
        ADV --> F["Shared Roleplay Features"]
        VN --> F
        F --> P["Presentation and Intent API"]
        EDIT --> P
        ACC --> P
    end
    subgraph FULL["Release B - Full Experience"]
        ART["Asset Studio"] --> ASSET["Asset Registry"]
        ASSET --> ADV
        ASSET --> VN
        GAME["Gameplay Plugins"] --> ADV
        CINEMA["Cinematic Engine"] --> VN
        AUDIO["Audio and Voice Engine"] --> ADV
        AUDIO --> VN
        MARKET["Community Platform"] --> APP
    end
    P --> ACL["Visibility and Authority"]
    ACL --> E["Harness Level 1-8"]
    E --> DS["Cognition ModelProfile"]
    E --> DM["Decision Model"]
    E --> GM["Gemma Expression"]
    E --> DB[("Versioned World State")]
    GAME --> E
    E --> EVT["Committed Event Stream"]
    EVT --> P
    EVT --> CINEMA
    EVT --> AUDIO
```

Decision Model là model xác suất non-generative riêng biệt, không đồng nhất với Utility AI. Nó nhận câu hỏi `noul`, `choice`, `score`; runtime mask phương án không hợp lệ, áp dụng policy/utility khi phù hợp, chọn hành vi và resolve outcome. Nếu model chạy remote, request của nó phải đo riêng. Hai generative text LLM calls vẫn là budget của mỗi full generation.

### Proposed client source structure

```text
client/
  app/                 # shell, router, providers
  features/
    library/
    sessions/
    roleplay/
    composer/
    world-map/
    characters/
    journal/
    inventory/
    creator/
    advanced-context/
    settings/
  presentation/
    shared/
    adventure/
    story/
  components/          # reusable UI components
  design-tokens/
  api/                 # typed intents, read models, event stream
  state/               # client state and preferences
  schemas/
  tests/
  plugins/             # FULL extension points
```

Đây là cấu trúc logic đề xuất; không yêu cầu rewrite codebase hiện tại.

---

# PHẦN V — DEVELOPMENT ROADMAP

## 20. Release A — MVP

### Phase 01 — Client Foundation
- [ ] Design tokens và component library.
- [ ] Presentation API và visibility-filtered read models.
- [ ] Shared Client State, Session Management.
- [ ] Responsive app shell, navigation và layout.

### Phase 02 — Core Roleplay
- [ ] Group Chat và structured message renderer.
- [ ] Semantic Composer.
- [ ] Character Presence.
- [ ] World Navigation.
- [ ] Retry & Branching.
- [ ] Journal & Inventory.

### Phase 03 — Dual Presentation
- [ ] Adventure Dashboard.
- [ ] Story Reading Mode.
- [ ] Character Profiles.
- [ ] Relationship Graph.
- [ ] Chapter & Goal View.
- [ ] Mode switching không mutate engine state.

### Phase 04 — Customization
- [ ] World & Character Editor.
- [ ] Model Selection & BYOK.
- [ ] Lorebook & Prompt Editor.
- [ ] Context Inspector.
- [ ] Import & Export.

Nếu mục tiêu là có prototype nhanh nhất, triển khai vertical slice Phase 01–02 trước: mở world mẫu, chat group, composer, presence, di chuyển, save và full retry; sau đó thêm hai renderer và editor. Đây là thứ tự triển khai đề xuất, không phải cắt bỏ các tiêu chí của Release A hoàn chỉnh.

## 21. Release B — FULL

### Phase 05 — Visual Assets
- [ ] Asset Registry và fallback.
- [ ] Character Portraits, Expression Variants.
- [ ] Location Backgrounds.
- [ ] Asset Studio.

### Phase 06 — Adventure
- [ ] Progression Engine.
- [ ] Quest Engine.
- [ ] Skill Tree.
- [ ] Economy & Crafting.
- [ ] Exploration & Achievements.

### Phase 07 — Visual Novel
- [ ] Cinematic Director.
- [ ] Scene Transitions.
- [ ] Memory CG.
- [ ] Character Voice.
- [ ] Ambient Audio.
- [ ] Cinematic Replay.

### Phase 08 — Ecosystem
- [ ] Advanced Creator Studio.
- [ ] World Sharing.
- [ ] Community Discovery.
- [ ] Marketplace.

---

# PHẦN VI — ACCEPTANCE CRITERIA

## 22. Release A — MVP definition of done

| Criterion | Expected behavior |
|---|---|
| World creation | Tạo/import world không cần sửa source code |
| Character creation | Nhập mô tả hoặc import card |
| Group roleplay | Nhiều NPC độc lập, không bắt buộc mọi NPC lên tiếng |
| Interaction | Free text + semantic composer + suggested actions |
| World Interaction | Di chuyển, quan sát, sử dụng vật phẩm có validate |
| State Consistency | UI chỉ phản ánh committed state chính thức |
| Mode Switching | Adventure ↔ Story không mất data hoặc gọi LLM |
| Persistence | Đóng/mở ứng dụng khôi phục đúng session và branch |
| Retry | Không cộng dồn state; response batch nhất quán |
| Customization | Model, prompt bổ sung, Lorebook, Author's Note |
| Information Isolation | Không gửi hidden data trái quyền xuống client |
| Asset Independence | Toàn bộ trải nghiệm chạy được khi không có ảnh/media |
| Responsive UI | Mobile/desktop không mất thao tác chính |
| Accessibility | Keyboard, visible focus, reduced motion, readable contrast |
| API Budget | Tối đa 2 generative text LLM calls/full generation |
| Failure Recovery | Timeout, cancel, reconnect, invalid output không làm hỏng state |

## 23. Release B — FULL definition of done

- Gameplay plugins có thể bật/tắt theo world và không phá vỡ save/branch.
- Tất cả thay đổi progression, economy, quest đều được engine xác thực và commit.
- Asset Resolver chọn đúng entity, scene và biểu cảm đã công khai; thiếu asset vẫn chơi được.
- Audio/TTS/CG là tùy chọn, không chặn gameplay khi lỗi hoặc tắt.
- Cinematic Replay và Memory Album không tự phát sinh state mutation.
- Creator Studio hỗ trợ review, version và export package; publication không tiết lộ private state.
- MVP regression suite vẫn pass với mọi plugin FULL được bật hoặc tắt.

## 24. Test matrix

| Test | Expected |
|---|---|
| Chuyển mode giữa hai lượt | Cùng state version, branch, messages |
| NPC ngoài phòng | Không xuất hiện tại scene; private message đi đúng channel |
| User thought | Không lộ vào NPC read model/context |
| Move tới phòng khóa | UI phản ánh kết quả từ action resolver, không teleport |
| Retry group response | Replay/commit đúng batch, không cộng dồn |
| Switch branch | State, map, memory, journal cùng branch |
| Expression failure | Không commit partial response |
| Reconnect mid-generation | Đồng bộ committed version, không gửi trùng |
| Disable advanced controls | Auto mode vẫn hoạt động |
| No assets available | Hai mode vẫn dùng được |
| Missing FULL portrait/audio | Fallback text/initials/silent |
| Hidden stats via API/cache | Không truy xuất trái quyền ở Player scope |
| Disable gameplay plugin | UI tương ứng ẩn, không mất dữ liệu ngoài policy |

## 25. Product positioning & limitations

- **MVP:** 1 engine, 2 presentation modes, 0 asset riêng bắt buộc; chứng minh khả năng mô phỏng, tính nhất quán nhân vật và tương tác thế giới.
- **FULL:** 1 engine, 2 immersive experiences, dynamic assets, gameplay plugins, cinematic presentation và creator ecosystem.
- Đây là bản tổng hợp UX/UI concept và implementation scope, không phải prototype chạy được hoặc kết quả user research.
- Wireframe tương tác và hình tham chiếu trong cuộc trò chuyện được chuyển thành text, bảng, design tokens và Mermaid để file độc lập và thuận tiện cho coding agent.
- Các quyết định về stack, mức ưu tiên, feature flag, số lượng asset và baseline UX là đề xuất; cần đối chiếu repository và benchmark thực tế.
- MVP code-only không có nghĩa engine hay LLM chạy không tốn phí; inference, embedding và initialization vẫn có thể phát sinh chi phí. FULL media generation có budget riêng.

**Engine First, Presentation Second, Assets Last.**
