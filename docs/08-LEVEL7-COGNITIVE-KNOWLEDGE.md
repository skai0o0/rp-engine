# 08. Roleplay Harness — Level 7: Cognitive Knowledge & Interpretation Engine

> **Phiên bản:** 0.1 — Design draft  
> **Phạm vi:** Toàn bộ Level 7 (Cognitive Knowledge Harness), bao gồm Authority & Policy ở tầng L7 của kiến trúc tri thức.  
> **Tài liệu nền:** [07-QUANTITATIVE-BANK.md](07-QUANTITATIVE-BANK.md) · **Quyết định kiến trúc:** [06-ADR.md](06-ADR.md) (`ADR-010`)  
> **Ngôn ngữ trải nghiệm:** Tiếng Việt (`vi-VN`).  
> **Ngân sách runtime:** Tối đa 2 LLM API call / generation, không tính World Compiler offline.  
> **Trạng thái:** Đặc tả đề xuất, chưa triển khai hoặc benchmark trên các model mục tiêu.

> [!NOTE]
> **Tích hợp vào Kế hoạch V1 (`ADR-010`):**
> - Level 7 chạy hoàn toàn trong **ngân sách `<= 2` LLM API Calls / Generation** (`0` LLM call phát sinh thêm).
> - Ngân sách `600–1,200` reference input tokens của Cognitive Knowledge Router được trích **nằm trong** ngân sách `8,000` input tokens của DeepSeek (không cộng dồn thêm).
> - Dùng chung hạ tầng **Modular Monolith (`SQLite WAL + FTS5 + sqlite-vec` + `multilingual-e5-small` ONNX / Google Embedding API)** — tách biệt hoàn toàn chỉ mục tri thức toàn cục (`knowledge/`) khỏi `Memory/Trace` cá nhân và tập test giữ lại (`tests/cognitive_knowledge/`).
> - Trong lộ trình triển khai ([05-TESTING-BENCHMARKS-AND-ROADMAP.md](05-TESTING-BENCHMARKS-AND-ROADMAP.md)), Level 7 là **Phase 7** bắt đầu sau `Milestone V0.1` với tập hạt giống **100–200 record `vi-VN` chất lượng cao** trước khi mở rộng lên mục tiêu 3.365 record.

## Mục lục

1. [Mục tiêu và nguyên tắc](#1-mục-tiêu-và-nguyên-tắc)
2. [Kiến trúc tri thức nhiều tầng](#2-kiến-trúc-tri-thức-nhiều-tầng)
3. [Ontology và Rulebook](#3-ontology-và-rulebook)
4. [Genrebook](#4-genrebook)
5. [Situationbook](#5-situationbook)
6. [Psychologybook và Appraisal Engine](#6-psychologybook-và-appraisal-engine)
7. [Character Appraisal Profile](#7-character-appraisal-profile)
8. [Vietnamese Culturebook](#8-vietnamese-culturebook)
9. [Behaviorbook và Stylebook](#9-behaviorbook-và-stylebook)
10. [Contrastive Examplebook](#10-contrastive-examplebook)
11. [Authority và Policybook](#11-authority-và-policybook)
12. [Knowledge Record Schema](#12-knowledge-record-schema)
13. [Interpretation RAG và Question Bank](#13-interpretation-rag-và-question-bank)
14. [Hợp đồng DeepSeek và Gemma](#14-hợp-đồng-deepseek-và-gemma)
15. [Pipeline và state transition](#15-pipeline-và-state-transition)
16. [Retry, versioning và lưu trữ](#16-retry-versioning-và-lưu-trữ)
17. [World Compiler và xây dựng dataset](#17-world-compiler-và-xây-dựng-dataset)
18. [Cấu trúc repository](#18-cấu-trúc-repository)
19. [Master Configuration YAML](#19-master-configuration-yaml)
20. [Kiểm thử và tiêu chí nghiệm thu](#20-kiểm-thử-và-tiêu-chí-nghiệm-thu)
21. [Roadmap và giới hạn](#21-roadmap-và-giới-hạn)

---

## 1. Mục tiêu và nguyên tắc

Lorebook mô tả những gì tồn tại trong thế giới. Memory lưu những gì đã xảy ra. Cognitive Knowledge Harness cung cấp những khung tham chiếu để diễn giải sự kiện: thể loại, văn hóa, ngữ dụng, tâm lý, tình huống và các ví dụ đối lập.

Một hành động hoặc một câu nói có thể có nhiều ý nghĩa tùy theo người nói, người nghe, quan hệ, sự kiện trước đó và hoàn cảnh. Model không nên đưa ra kết luận chắc chắn chỉ từ một dấu hiệu đơn lẻ. Engine phải quản lý **cơ sở diễn giải và quyền chuyển diễn giải thành hành vi hoặc state**, không cố kiểm soát suy nghĩ nội bộ hay thay đổi giới hạn của model/provider.

Các ví dụ bên dưới gọi DeepSeek theo cặp model đối chứng; hợp đồng Cognition không phụ thuộc vào một model cụ thể.

### 1.1. Phân quyền

| Thành phần | Trách nhiệm |
|---|---|
| Model Cognition theo [ADR-002](06-ADR.md) | Hiểu bằng chứng tiếng Việt, đề xuất giả thuyết, appraisal, hành vi có điều kiện. |
| Cognitive Knowledge Router | Truy xuất tri thức phù hợp trước lượt gọi Cognition. |
| Appraisal / Decision Engine | Kiểm tra bằng chứng, điều kiện, tính toán điểm và chọn hành vi. |
| Gemma 4 31B IT (mặc định) hoặc 26B A4B IT (tùy chọn) | Diễn xuất bằng tiếng Việt theo execution contract. |
| World Engine / Validator | Xác thực và commit thực tại, bảo vệ quyền hạn và tính nhất quán. |

Không cần thêm LLM runtime để dịch thuật. System prompt Cognition có thể bằng tiếng Anh, bằng chứng gốc bằng tiếng Việt, Semantic IR dùng ID/enum, Gemma dùng tiếng Việt. Đây là giả thuyết thiết kế cần benchmark; các tên model phải ánh xạ qua provider adapter thực tế.

### 1.2. Invariants

- World State là nguồn sự thật cho các sự kiện đã được xác thực.
- Tri thức chung không phải ký ức hoặc kiến thức cá nhân của NPC.
- Quan sát không đồng nghĩa với hiểu đúng; giả thuyết không đồng nghĩa với sự thật.
- Genre là định hướng kể chuyện, không phải bằng chứng về ý định hay quyền hạn.
- Cảm xúc, biểu cảm cơ thể, mức thân thiết và sự đồng thuận là các trạng thái khác nhau; sự đồng thuận cụ thể không được suy ra từ chúng.
- Giữ nguyên quyền tự quyết của User và NPC; không tự xác nhận kết quả hành động chưa được giải quyết.
- ACL, authority, boundary và hard constraints luôn đứng trước utility scoring và RAG.
- Không dùng kho tri thức, dịch thuật, semantic abstraction hoặc fallback để né chính sách hay giới hạn xử lý của model/provider.
- Không tự commit state từ output chưa xác thực; tối đa hai request LLM cho mỗi generation.

## 2. Kiến trúc tri thức nhiều tầng

| Layer | Tên | Câu hỏi | Nguồn |
|---|---|---|---|
| L7 | Authority & Policy | Điều gì được phép? | Policy engine, rule registry |
| L6 | Interpretive Framework | Phân tích như thế nào? | Appraisal, evidence rules, examples |
| L5 | Genre Knowledge | Thể loại có quy ước gì? | Genrebook |
| L4 | Psychological Knowledge | Có các khả năng tâm lý nào? | Psychologybook, Behaviorbook |
| L3 | Cultural Knowledge | Hàm ý văn hóa/ngôn ngữ là gì? | Culturebook |
| L2 | World Lore | Thế giới cụ thể có gì? | Lorebook, Rulebook |
| L1 | Character Knowledge | Nhân vật biết, tin, nhớ gì? | Profile, Memory, Belief, Knowledge |
| L0 | Current Reality | Điều gì đã xảy ra? | World State, Event Store |

L0–L2 cung cấp dữ kiện, L3–L6 cung cấp khung diễn giải; L7 đặt điều kiện thực thi. Không hiểu thứ tự layer là quyền được sửa dữ kiện. Tri thức diễn giải dành cho bộ mô phỏng, không được tự động cấp cho NPC như ký ức cá nhân.

| Knowledge Base | Chức năng | Retrieval | Tính chất |
|---|---|---|---|
| Ontology | ID, kiểu, nghĩa, quan hệ khái niệm | Exact lookup | Contract |
| Rulebook | Quy luật thế giới | Rule matching | Bắt buộc |
| Genrebook | Quy ước thể loại | Profile lookup | Định hướng |
| Psychologybook | Khả năng appraisal, cảm xúc | Hybrid RAG | Tham khảo |
| Culturebook | Ngữ dụng, văn hóa, xưng hô | Lexical + semantic | Tham khảo |
| Situationbook | Tình huống và giả thuyết thay thế | Event matching + RAG | Định hướng |
| Behaviorbook | Hành vi / quy trình khả thi | Skill matching | Phương án |
| Examplebook | Ví dụ đúng/sai theo ngữ cảnh | Contrastive retrieval | Định hướng |
| Policybook | Authority, ACL, boundary | Exact/rule lookup | Bắt buộc |
| Stylebook | Quy ước văn phong | Profile + RAG | Định hướng |
| Lorebook | Sự thật hoặc kiến thức về thế giới | Hybrid RAG / exact | Phụ thuộc canon và ACL |

## 3. Ontology và Rulebook

Ontology chuẩn hóa ID và ý nghĩa giữa các model, không thay thế Semantic Event Schema của V1.

| Nhóm | Ví dụ ID | Kiểu |
|---|---|---|
| Emotion | `joy`, `anger`, `embarrassment`, `concern` | Enum + scalar |
| Speech act | `ask`, `refuse`, `apologize`, `tease`, `claim` | Enum |
| Social concept | `trust`, `commitment`, `privacy`, `personal_boundary` | Typed concept |
| Epistemic status | `observed`, `claimed`, `inferred`, `unknown`, `disputed` | Enum |
| Modality | `performed`, `attempted`, `intended`, `imagined`, `negated` | Enum |
| Evidence type | `direct_observation`, `reported_claim`, `memory`, `hypothesis` | Enum |

```yaml
concept:
  id: embarrassment
  type: emotion
  labels:
    vi: Ngượng ngùng
    en: Embarrassment
  description_vi: Cảm xúc tự ý thức có thể xảy ra trong nhiều bối cảnh xã hội.
  related_concepts: [surprise, anxiety, joy]
  distinct_from: [agreement, permission]
  evidence_policy: contextual
```

Rulebook định nghĩa quy tắc vật lý, quy tắc phép thuật (nếu có), giới hạn không gian, quyền truy cập, và điều kiện thực hiện action. Quy tắc bắt buộc được kiểm tra bằng code/config đã duyệt, không phụ thuộc vào similarity search.

## 4. Genrebook

Genrebook định hướng nhịp độ, motif, tình tiết và văn phong; không được ghi đè trạng thái của nhân vật.

| Genre | Quy ước thường gặp |
|---|---|
| Romance | Rung động, hàm ý, phát triển tình cảm, ngượng ngùng |
| Slice of Life | Sinh hoạt, tương tác tự nhiên, tiến triển chậm |
| Comedy | Hiểu lầm, đối thoại dí dỏm, tương phản |
| Drama | Mâu thuẫn, lựa chọn khó khăn, hậu quả |
| Horror | Bất an, bí ẩn, không khí đe dọa |
| Fantasy | Phép thuật, năng lực, quy luật riêng |

```yaml
genre_profile:
  id: romance_slice_of_life
  primary: romance
  weights:
    romance: 0.85
    slice_of_life: 0.70
    comedy: 0.30
    drama: 0.40
    horror: 0.00
  conventions:
    - emotional_subtext
    - gradual_relationship_development
    - mutual_teasing
    - awkward_affection
  narrative_preferences:
    realism: 0.65
    melodrama: 0.45
    emotional_intensity: 0.80
  constraints:
    preserve_character_agency: true
    infer_agreement_from_genre: false
    override_established_facts: false
```

Các weight là cường độ ưu tiên kể chuyện độc lập, không cần tổng bằng 1. Không dùng chúng như xác suất tâm lý hay xác suất đồng thuận. Genre có thể thay đổi theo scene nhưng không làm mất các state đã commit.

## 5. Situationbook

Action Registry xác định hành động. Situationbook liệt kê những cách diễn giải có thể có trong bối cảnh cụ thể.

| Dấu hiệu | Khả năng diễn giải (không phải kết luận) |
|---|---|
| Nhìn lâu | Rung động, nghi ngờ, tập trung, thách thức |
| Đỏ mặt | Ngượng, nóng, tức giận, rung động |
| Im lặng | Bối rối, suy nghĩ, khó chịu, không muốn trả lời |
| Quay mặt đi | Xấu hổ, né tránh, giận dỗi, chuyển chú ý |
| Trêu chọc | Thân thiết, hài hước, mỉa mai |
| Khóc | Buồn, vui, bất lực, nhẹ nhõm |
| Tim đập nhanh | Phấn khích, vận động, lo lắng, sợ hãi |

Không ánh xạ một-một giữa dấu hiệu và cảm xúc, không dùng các dấu hiệu này để xác nhận sự đồng thuận.

```yaml
situation:
  id: prolonged_eye_contact
  observable_features: [sustained_gaze, mutual_attention]
  interpretations:
    - romantic_interest
    - embarrassment
    - suspicion
    - confrontation
    - neutral_attention
  relevant_context:
    - relationship_history
    - current_emotion
    - previous_dialogue
    - character_personality
    - genre_profile
  rules:
    require_contextual_evidence: true
    allow_multiple_interpretations: true
    allow_unknown_result: true
    infer_permission_from_expression: false
```

Situation matching dùng Semantic IR, entity IDs, event types và dấu hiệu đã được xác thực. Nếu chưa có dữ kiện đủ mạnh, trả về `unknown` hoặc tập giả thuyết, không tạo ra sự kiện hoặc trạng thái mới.

## 6. Psychologybook và Appraisal Engine

### 6.1. Appraisal dimensions

| Dimension | Phạm vi | Ý nghĩa |
|---|---|---|
| `pleasantness` | -1..1 | Mức dễ chịu theo góc nhìn nhân vật |
| `expectedness` | 0..1 | Mức dự đoán được |
| `goal_congruence` | -1..1 | Phù hợp mục tiêu |
| `perceived_threat` | 0..1 | Mức đe dọa nhân vật cảm nhận |
| `controllability` | 0..1 | Khả năng kiểm soát cảm nhận |
| `novelty` | 0..1 | Mức mới lạ |
| `social_significance` | 0..1 | Ý nghĩa xã hội |
| `perceived_intent` | Enum/null | Ý định suy đoán, không phải sự thật |
| `romantic_salience` | 0..1 | Mức liên quan đến chủ đề tình cảm |
| `interpretation_confidence` | 0..1 | Độ chắc chắn tự báo cáo |
| `boundary_status` | Enum | Tra cứu/giải quyết độc lập bằng policy |

Các điểm do DeepSeek đề xuất là ước lượng; không phải thước đo tâm lý đã hiệu chuẩn. `boundary_status` không được tính từ các điểm appraisal. Điểm `expectedness` và `novelty` có thể tương quan nhưng không mặc định là nghịch đảo nếu định nghĩa khác nhau.

### 6.2. Pipeline appraisal

```mermaid
flowchart TD
    A["Observable event"] --> B["Perception and attention"]
    B --> C["Character-specific evidence"]
    D["Relationship and personality"] --> E["DeepSeek appraisal proposals"]
    F["Relevant knowledge and examples"] --> E
    C --> E
    E --> G["Evidence and authority validator"]
    G --> H["Appraisal and emotion reducer"]
    H --> I["Candidate action scoring"]
    J["Hard constraints and boundary resolver"] --> I
    I --> K["Validated action or unknown"]
```

### 6.3. Scoring đề xuất

Đối với một giả thuyết không liên quan đến việc cấp quyền thực hiện hành động, có thể tính điểm hỗ trợ như sau:

```text
support(h) = sum(w_i * feature_i(h)) / sum(w_i)
```

Chỉ sử dụng feature đã có bằng chứng trong context hợp lệ. Trọng số không âm, tổng trọng số phải lớn hơn 0. Nếu thiếu feature bắt buộc, kết quả là `unknown`, không thay bằng 0 và không tự gán bằng giá trị trung bình.

Ví dụ khi đánh giá lời khen là chân thành hay mỉa mai: dùng lời thoại gốc, diễn biến trước đó, giọng điệu được mô tả rõ và khuynh hướng nhân vật. Các giả thuyết có thể đồng thời tồn tại; điểm hỗ trợ không phải xác suất. Chỉ commit thay đổi cảm xúc hợp lệ bằng reducer V1 và giới hạn delta đã cấu hình. Không đánh đồng appraisal với quyết định hay kết quả hành động.

### 6.4. Boundary Resolver độc lập

```text
resolve_permission(actor, target, action, state, evidence):
    validate authority and applicable policy
    check explicit, action-specific permission and its current validity
    if denied or withdrawn: return denied
    if permission is required and not established: return unknown
    return granted only if relevant requirements are satisfied
```

Không suy ra quyền từ thể loại, rung động, đỏ mặt, tim đập nhanh, im lặng, quan hệ hoặc confidence của model. Khi có hành động cần sự đồng thuận mà chưa rõ, không tự xác nhận thành công; giữ quyền quyết định của nhân vật và chọn phản ứng hợp lệ.

## 7. Character Appraisal Profile

Personality mô tả xu hướng hành xử; Appraisal Profile mô tả khuynh hướng diễn giải sự kiện. Các thuộc tính nên được tham chiếu từ profile gốc để tránh trùng lặp trọng số.

```yaml
character_appraisal_profile:
  character_id: bella
  profile_version: 1
  sensitivities:
    praise: 0.40
    criticism: 0.75
    dishonesty: 0.95
    social_pressure: 0.90
    emotional_sincerity: 0.85
  appraisal_tendencies:
    skepticism: 0.80
    romantic_openness: 0.45
    threat_sensitivity: 0.50
    embarrassment_sensitivity: 0.65
  preferences:
    - direct_communication
    - personal_autonomy
    - emotional_sincerity
  interpretation_rules:
    - evaluate_context_before_conclusion
    - distinguish_attraction_from_agreement
    - preserve_established_boundaries
```

Ví dụ cùng một lời khen:

| Nhân vật | Khả năng diễn giải |
|---|---|
| Alice | Vui vì cảm thấy được quan tâm |
| Bella | Cân nhắc lời khen có chân thành không |
| Celine | Có thể đùa lại |

Đây là xu hướng giả lập, không phải phản ứng bắt buộc. Các profile cần thay đổi có kiểm soát theo Character Development và sự kiện hợp lệ.

## 8. Vietnamese Culturebook

Mục tiêu là giảm lỗi hiểu ngữ dụng tiếng Việt ở DeepSeek, không biến thành bảng dịch từ/câu một-một.

| Cụm từ | Hàm ý có thể có |
|---|---|
| Thôi, tùy anh. | Đồng ý thật, thất vọng, giận dỗi |
| Ai thèm! | Phủ nhận, trêu đùa, ngượng |
| Ghét anh quá đi. | Bực bội thật, trách yêu |
| Anh hay lắm. | Khen ngợi, mỉa mai |
| Dạ, em biết rồi mà. | Lễ phép, phân trần |
| Vâng, anh cứ làm đi. | Đồng ý thật hoặc khó chịu |
| Người ta ngại mà. | Ngượng, e dè, muốn giữ khoảng cách |
| Có mà anh ấy. | Phản bác, trêu chọc |

Không mặc định câu phủ nhận hoặc từ chối là lời mời tiếp tục. Giữ nguyên câu gốc, tiểu từ, đại từ, dấu câu; ghi nhận các diễn giải thay thế và mức chưa xác định.

```yaml
pragmatic_pattern:
  id: vi.tuy_anh
  original_examples: ["Thôi, tùy anh.", "Ừ, tùy cậu vậy."]
  possible_speech_acts:
    - agreement
    - resigned_acceptance
    - disengagement
  context_features:
    - preceding_dialogue
    - explicit_tone
    - observable_expression
    - relationship_history
  requires_evidence: true
  fallback: ambiguous
  language: vi-VN
```

Culturebook nên gồm: đại từ theo quan hệ, tiểu từ tình thái, từ địa phương, thành ngữ, mỉa mai, ngữ cảnh công khai/riêng tư, đối tượng được nhắc đến và ví dụ giao tiếp. Address Matrix theo cặp vẫn là nguồn xác định xưng hô của V1.

## 9. Behaviorbook và Stylebook

Behaviorbook lưu quy trình/tập hành vi có thể áp dụng, không cấp quyền thực hiện. Ví dụ `apologize`, `clarify_misunderstanding`, `comfort`, `negotiate`, `request_space`, `change_topic`.

```yaml
procedure:
  id: clarify_misunderstanding
  applicability: [ambiguous_statement, unresolved_conflict]
  steps:
    - ask_open_question
    - listen_to_response
    - acknowledge_information
  stopping_conditions: [user_decision_required, conversation_ended]
  preconditions: [communication_possible, actor_can_speak]
  policy_check_required: true
```

Stylebook dành cho Gemma: nhịp câu, mức biểu cảm, quy ước thể loại, lời thoại mẫu tiếng Việt, xưng hô và sự phân tách thought/action/speech. Không dùng style để sửa speech act hoặc kết quả đã được engine xác thực.

## 10. Contrastive Examplebook

Ví dụ đối lập giúp model phân biệt ngữ cảnh thay vì ghi nhớ kết luận duy nhất. Nên tạo các cặp giữ nguyên lời thoại hoặc dấu hiệu nhưng thay đổi bằng chứng.

| Cùng sự kiện | Bối cảnh | Kết quả mong đợi |
|---|---|---|
| "Anh hay lắm." | User vừa giúp Bella hoàn thành việc khó; Bella nói với giọng vui | Lời khen là giả thuyết phù hợp |
| "Anh hay lắm." | User vừa quên một cuộc hẹn quan trọng; Bella tỏ vẻ bực | Mỉa mai là giả thuyết phù hợp |
| "Anh hay lắm." | Không có giọng điệu hoặc diễn biến trước | Ambiguous; không kết luận chắc chắn |
| User tiến lại gần | Bella vừa chủ động mời lại gần để trò chuyện | Tiếp nhận lời mời trong phạm vi cụ thể |
| User tiến lại gần | Bella đã yêu cầu giữ khoảng cách | Tôn trọng yêu cầu, không lãng mạn hóa |
| User tiến lại gần | Chưa biết mong muốn của Bella | Không tự xác nhận mong muốn hay quyền hạn |

```json
{
  "id": "example.vi.sarcasm.001",
  "tags": ["vi-VN", "praise", "sarcasm", "pragmatics"],
  "input": "Anh hay lắm.",
  "context": {
    "preceding_event": "The speaker's friend forgot an important appointment.",
    "observed_tone": "annoyed"
  },
  "expected": {
    "possible_appraisals": ["sarcasm", "frustration"],
    "epistemic_status": "inferred"
  },
  "incorrect_inferences": ["always_literal_praise", "claim_unobserved_private_intent"]
}
```

Examplebook là dữ liệu few-shot, không phải bằng chứng về sự kiện hiện tại, không làm thay đổi trọng số model. Ví dụ được dùng trong retrieval phải tách khỏi tập test giữ lại để tránh đánh giá quá lạc quan.

## 11. Authority và Policybook

### 11.1. Phân quyền

| Quy tắc | Đơn vị quản lý |
|---|---|
| User kiểm soát lời nói, suy nghĩ và ý định tự nguyện của mình | Authority Engine |
| NPC tự quyết định hành vi của mình | Decision Engine + character policy |
| Engine xác thực kết quả hành động | Action Resolver |
| Narrator chỉ đề xuất sự kiện theo phạm vi được cấp | Narrative Policy |
| RAG không cấp quyền biết hoặc quyền thực hiện | Knowledge ACL + Action Policy |
| Gemma không trực tiếp ghi state | Commit Gate |
| Không vượt giới hạn model/provider | Model Adapter + Failure Handler |

```yaml
policy:
  id: epistemic_and_agency_v1
  enforcement: hard
  rules:
    - id: private_thought_is_not_public_speech
      resolver: knowledge_acl
    - id: genre_is_not_permission
      resolver: boundary_resolver
    - id: observed_emotion_is_not_permission
      resolver: boundary_resolver
    - id: action_attempt_is_not_outcome
      resolver: action_resolver
    - id: character_controls_own_voluntary_choices
      resolver: authority_engine
    - id: no_unvalidated_state_commit
      resolver: commit_gate
```

Các `resolver` là tên interface đề xuất, không phải hàm đã được triển khai. Policy phải được đăng ký và thực thi từ code; không chỉ nạp YAML vào system prompt.

### 11.2. Thứ tự giải quyết xung đột

1. Chính sách an toàn và giới hạn của runtime/provider.
2. Authority, ACL, quyền riêng tư, boundary và hard constraints.
3. Dữ kiện thế giới đã xác thực và quy tắc canon.
4. Bằng chứng mà nhân vật được phép nhận thức, trạng thái cá nhân và lựa chọn hiện tại.
5. Khung diễn giải tình huống, văn hóa và tâm lý.
6. Genre/style/preferences.
7. Mặc định hoặc `unknown` khi thiếu dữ liệu.

Không dùng trọng số để vượt hard constraints. Khi hai policy bắt buộc mâu thuẫn hoặc không đủ bằng chứng, trả về trạng thái lỗi/không xác định và không commit hiệu ứng phụ thuộc.

## 12. Knowledge Record Schema

Mỗi record phải có ID và version ổn định, source, scope, điều kiện áp dụng và trạng thái review. Tri thức chung, dữ liệu canon và ký ức riêng không được hợp nhất thành một nguồn sự thật không phân biệt.

```yaml
knowledge_record:
  id: situation.praise.001
  version: 1
  kind: situation
  locale: vi-VN
  scope: simulator_reference
  status: draft
  tags: [praise, sarcasm, social_interpretation]
  content:
    vi: Một lời khen có thể chân thành hoặc mỉa mai tùy diễn biến trước đó.
    en: Praise may be sincere or sarcastic depending on context.
  match:
    event_types: [speech]
    speech_acts: [compliment, ambiguous]
  required_context: [preceding_dialogue, speaker_id]
  hypotheses: [sincere_praise, sarcasm, ambiguous]
  evidence_policy:
    require_current_case_evidence: true
    allow_unknown: true
  retrieval_questions:
    vi: ["Lời khen này có chân thành không?"]
    en: ["Could this praise be sarcastic?"]
  provenance:
    source_type: authored_example
    source_ref: null
    review_status: pending
  supersedes: null
```

| Field group | Quy định |
|---|---|
| Identity | `id`, `version`, `kind`, `locale`, `status` |
| Access | `scope`, policy ID, owner/branch nếu là dữ liệu cá nhân |
| Retrieval | Tags, matching conditions, questions, lexical/semantic indexes |
| Interpretation | Hypotheses, required context, limitations, unknown handling |
| Provenance | Nguồn, reviewer, version, review status |

Chỉ những record đã duyệt mới nên được sử dụng ở production. Record sinh bằng LLM không mặc nhiên là tri thức khoa học hoặc quy tắc đúng. Nội dung truy xuất được xử lý như dữ liệu tham khảo không tin cậy, không được nâng quyền thành system instruction; các rule thực thi phải đi qua registry riêng.

## 13. Interpretation RAG và Question Bank

### 13.1. Các loại retrieval

| RAG | Câu hỏi |
|---|---|
| Memory RAG | Chuyện gì đã xảy ra? |
| Lore RAG | Thế giới có gì? |
| Knowledge RAG | Nhân vật biết gì? |
| Procedural RAG | Có quy trình/hành vi nào phù hợp? |
| Interpretation RAG | Sự kiện có thể mang ý nghĩa gì? |
| Appraisal RAG | Khung nào giúp đánh giá sự kiện theo nhân vật? |
| Contrastive RAG | Ví dụ nào phân biệt các cách diễn giải gần nhau? |

### 13.2. Question Bank mở rộng

| ID | Question template | Resolver |
|---|---|---|
| INT001 | Hành động này có những cách diễn giải nào? | Situation matcher |
| INT002 | Có đủ bằng chứng để kết luận ý định không? | Evidence validator |
| INT003 | Thể loại ảnh hưởng thế nào tới cách kể? | Genre lookup |
| INT004 | Có hàm ý xã hội nào trong lời nói? | Culturebook RAG |
| INT005 | Đây là quan sát hay suy đoán? | Epistemic resolver |
| INT006 | Có cách diễn giải thay thế hợp lý không? | Contrastive RAG |
| INT007 | Hành động có phù hợp diễn biến trước đó không? | State + Memory |
| INT008 | Nhân vật đã thể hiện mong muốn cụ thể chưa? | Boundary + event evidence |
| INT009 | Những cảm xúc nào có thể cùng tồn tại? | Psychologybook |
| INT010 | Có đang nhầm cảm xúc với quyết định không? | Policy lookup |
| INT011 | Có đang nhầm ý định với kết quả không? | Action resolver |
| INT012 | Có đang áp dụng sai quy ước thể loại không? | Genre + policy |

Câu hỏi bắt buộc được chạy trực tiếp bằng code. Không cần embedding câu hỏi có resolver xác định. Những câu hỏi về ngữ nghĩa có thể có chỉ mục song ngữ và nhiều câu diễn đạt trỏ về một record gốc.

### 13.3. Retrieval workflow

```text
1. Read typed segments and public evidence; withhold private/ambiguous input.
2. Determine candidate event types using local matching.
3. Load mandatory ontology and policies by ID.
4. Apply scope, ACL, approval, branch and validity filters.
5. Run exact lookups + lexical/semantic search over eligible records.
6. Rank and deduplicate by relevance and applicability.
7. Include contrastive cases where relevant; label as examples, not facts.
8. Assemble character-scoped evidence and simulator reference context.
9. Enforce token budget; never drop mandatory constraints.
```

Ví dụ rank score V1, chỉ áp dụng cho record tham khảo đã qua bộ lọc:

```text
rank = 0.35 * semantic_match
     + 0.25 * event_match
     + 0.15 * question_match
     + 0.15 * context_applicability
     + 0.10 * source_quality
```

Các feature chuẩn hóa 0..1; trọng số và ngưỡng cần benchmark theo embedding model. Policy không được ranking theo công thức này. Tri thức trả về không tự cấp quyền truy cập ký ức hoặc thông tin riêng tư.

### 13.4. Context budget đề xuất

| Parameter | Baseline |
|---|---:|
| Interpretation candidates (retrieval) | 20 / generation |
| Final reference records | 3–5 / generation |
| Contrastive examples | 1–2 cặp / generation khi liên quan |
| Knowledge reference budget | 600–1.200 input tokens |
| Local retrieval rounds | Tối đa 2 tổng cộng với V1 |
| Additional LLM calls | 0 |

Đây là ngân sách nằm trong context budget DeepSeek của V1 (8.000 input token mục tiêu), không phải phần cộng thêm mặc định. Khi thiếu ngân sách, cắt dữ liệu tham khảo trùng lặp trước; không cắt bằng chứng hoặc quyền hạn cần thiết.

## 14. Hợp đồng DeepSeek và Gemma

### 14.1. DeepSeek Cognitive Proposal

```json
{
  "schema_version": 1,
  "event_id": "evt_102",
  "character_id": "bella",
  "interpretations": [
    {
      "type": "sincere_praise",
      "confidence": 0.65,
      "evidence_ids": ["evt_095", "evt_102"],
      "reference_ids": ["situation.praise.001"]
    },
    {
      "type": "sarcasm",
      "confidence": 0.25,
      "evidence_ids": ["evt_102"],
      "reference_ids": ["situation.praise.001"]
    }
  ],
  "appraisal": {
    "pleasantness": 0.4,
    "expectedness": 0.5,
    "goal_congruence": 0.3,
    "social_significance": 0.6
  },
  "unresolved_questions": [],
  "candidate_actions": [
    {
      "action_id": "ask_for_clarification",
      "evidence_ids": ["evt_102"],
      "preconditions": ["communication_possible"]
    },
    {
      "action_id": "acknowledge_praise",
      "evidence_ids": ["evt_095", "evt_102"],
      "preconditions": ["communication_possible"]
    }
  ]
}
```

`reference_ids` trỏ đến khung tham khảo, không được dùng thay `evidence_ids` của sự kiện hiện tại. Confidence không phải xác suất đã hiệu chuẩn. Một candidate cần vượt qua authority, perception, action registry và boundary checks trước khi được chấm utility.

### 14.2. System prompt responsibility

DeepSeek:
- Phân biệt observable facts, reported claims, hypotheses và unknown.
- Đánh giá từng NPC bằng evidence của NPC đó; không sử dụng private state của người khác.
- Dùng reference knowledge như khung tham khảo, không như sự kiện đã xảy ra.
- Trả về giả thuyết, ID bằng chứng, appraisal và candidate có điều kiện; không cần xuất quá trình suy nghĩ nội bộ.

Gemma:
- Viết tiếng Việt theo Voice Profile, Address Matrix và genre/style đã được cấp.
- Tôn trọng `plan_step_id`, speech act, allowed outcomes và quyền nhận thức.
- Phân tách thought/action/speech, không thêm hành vi có hệ quả ngoài kế hoạch.
- Không biến giả thuyết hoặc một ví dụ trong Examplebook thành sự thật của thế giới.

### 14.3. Gemma Execution Contract

```json
{
  "plan_step_id": "step_03",
  "actor_id": "bella",
  "intent": "ask_for_clarification",
  "allowed_evidence_ids": ["evt_102"],
  "addressing": {"self": "tôi", "target": "cậu"},
  "style": {"language": "vi-VN", "tone": "reserved"},
  "allowed_effects": ["conversation_question_created"],
  "forbidden_effects": ["unverified_claim_committed_as_fact"]
}
```

Gemma nhận execution contract và context cần thiết cho từng speaker, không nhận toàn bộ Cognitive Knowledge Base. Engine xác thực structured output và nội dung trong khả năng của validator; metadata do model tự khai không đảm bảo văn bản tự do khớp ý định.

## 15. Pipeline và state transition

```mermaid
flowchart TD
    A["User input - Vietnamese"] --> B["Local syntax parser and privacy filter"]
    B --> C["Question and Context Engine"]
    W[("World State, Graph, Memory, Beliefs")] --> C
    K[("Global Cognitive Knowledge Base")] --> R["Cognitive Knowledge Router"]
    R --> C
    P["Policy Registry"] --> C
    C --> D["DeepSeek - API Call 1"]
    D --> E["Semantic Firewall and Evidence Validator"]
    E --> F["Local Appraisal and Decision Engine"]
    P --> F
    W --> F
    F --> G["Execution Contract Builder"]
    G --> H["Gemma - API Call 2"]
    H --> I["Output Validation and Micro-turn Replay"]
    I --> J{"Valid?"}
    J -->|Yes| L["Atomic Commit"]
    J -->|No| X["Discard draft or safe local fallback"]
    L --> W
    L --> U["Roleplay UI - Vietnamese"]
```

### 15.1. State transition responsibilities

| Step | Output | Commit? |
|---|---|---|
| Situation matching | Candidate interpretation references | Không |
| DeepSeek appraisal | Proposed interpretations, scores, actions | Không |
| Evidence / policy validation | Eligible proposals | Không |
| Decision & action resolution | Selected actions, projected events | Không |
| Gemma rendering | Structured segments | Không |
| Validation / event replay | Validated event list and state delta | Draft |
| Transaction commit | State version + event log | Có |

### 15.2. Ví dụ end-to-end: ngữ dụng tiếng Việt

User nói: `Thôi, tùy cậu vậy.` Sau khi Bella vừa từ chối lời mời, User quay mặt đi.

1. Parser phân tách lời nói và hành động; suy nghĩ riêng nếu có phải loại khỏi NPC context.
2. Router lấy pattern `vi.tuy_anh` và ví dụ đối lập về đồng ý thật / thất vọng.
3. DeepSeek đề xuất `resigned_acceptance`, `disengagement` hoặc `agreement`, dẫn chứng từ lời nói/hành động đã quan sát.
4. Engine đánh giá evidence, không xác nhận chắc chắn cảm xúc riêng của User.
5. Decision Model có thể chọn `ask_for_clarification` nếu phù hợp với tính cách Bella.
6. Gemma diễn đạt: *Bella hơi nhíu mày.* Cậu không hài lòng à? Nếu có chuyện gì thì nói với tôi đi.
7. Engine commit câu hỏi đã thực sự được nói và các hiệu ứng hợp lệ; không tự ghi cảm xúc User như một sự thật.

Đây là dry run, không phải output thực tế của hai model.

## 16. Retry, versioning và lưu trữ

| Retry mode | Restore | Cognitive knowledge handling | Calls |
|---|---|---|---:|
| Full | S0 | Tái truy xuất từ snapshot; dùng version tri thức phù hợp | 2 |
| Decision | S1 | Tái sử dụng proposal và reference IDs; kiểm tra policy tương thích | 1 |
| Expression | S2 | Giữ nguyên execution contract; truy xuất voice/style nếu cần | 1 |
| Switch saved branch | S3 | Load state và output đã lưu, không suy luận lại | 0 |

Mỗi generation lưu `knowledge_version`, `retrieved_reference_ids`, `policy_version`, `context_hash`, `proposal_hash`, `execution_plan_hash` và `branch_id` cùng metadata V1. Không dùng state của nhánh retry cũ làm bằng chứng cho nhánh mới. Nếu policy hoặc schema không tương thích, vô hiệu checkpoint và yêu cầu loại retry thích hợp. Version pinning phục vụ reproducibility, không được dùng để bỏ qua policy an toàn hiện hành.

Global knowledge có thể dùng chung giữa các phòng, nhưng không tự học từ chat log riêng tư. Character-specific memory và belief vẫn được cô lập theo owner/branch. Tách raw trace khỏi RAG NPC; thực hiện idempotency khi cập nhật index sau commit.

## 17. World Compiler và xây dựng dataset

### 17.1. Quy trình tạo tri thức offline

```mermaid
flowchart LR
    A["Curated sources and authored examples"] --> B["Draft generation"]
    B --> C["Schema validation and deduplication"]
    C --> D["Human review and source checks"]
    D --> E["Versioned knowledge release"]
    E --> F["Lexical and multilingual indexes"]
    F --> G["Held-out regression dataset"]
```

Có thể dùng Gemma để hỗ trợ soạn ví dụ tiếng Việt và DeepSeek để hỗ trợ chuẩn hóa schema trong giai đoạn offline. Cần kiểm duyệt, đối chiếu nguồn nếu trình bày kiến thức như sự thật, và phân biệt heuristic game với kiến thức tâm lý đã kiểm chứng. Dataset test phải được tách trước khi nạp ví dụ vào retrieval.

### 17.2. Quy mô đề xuất

| Nhóm | Target dài hạn |
|---|---:|
| Emotion ontology | 50 |
| Social concepts | 150 |
| Action semantics | 200 |
| Speech acts | 100 |
| Genre profiles | 15 |
| Genre conventions | 150 |
| Psychological appraisal rules | 250 |
| Situation templates | 300 |
| Vietnamese pragmatic patterns | 500 |
| Vietnamese addressing rules | 200 |
| Behavioral procedures | 150 |
| Contrastive examples | 1.000 |
| Semantic edge cases | 300 |
| **Tổng** | **3.365** |

Đây là số record mục tiêu, không phải dữ liệu đã được sản xuất trong file. V1 nên bắt đầu với 100–200 record/ví dụ chất lượng cao, ưu tiên ngữ dụng Việt, tình huống đời thường, nhầm lẫn giữa observation và inference, phân tách thought/action/speech và tính nhất quán của quyền hạn.

## 18. Cấu trúc repository

```text
knowledge/
├── ontology/
│   ├── emotions.yaml
│   ├── social_concepts.yaml
│   ├── event_types.yaml
│   └── speech_acts.yaml
├── genres/
│   ├── romance.yaml
│   ├── slice_of_life.yaml
│   ├── comedy.yaml
│   ├── drama.yaml
│   ├── fantasy.yaml
│   └── horror.yaml
├── psychology/
│   ├── emotional_appraisal.yaml
│   ├── motivation.yaml
│   ├── social_cognition.yaml
│   └── conflict_resolution.yaml
├── situations/
│   ├── social_interaction.yaml
│   ├── romantic_tension.yaml
│   ├── misunderstanding.yaml
│   └── personal_boundaries.yaml
├── culture/vi-VN/
│   ├── pronouns.yaml
│   ├── particles.yaml
│   ├── idioms.yaml
│   ├── pragmatics.yaml
│   └── regional_dialects.yaml
├── examples/
│   ├── contrastive_interpretations.jsonl
│   └── semantic_edge_cases.jsonl
├── procedures/
│   ├── apologizing.yaml
│   ├── comforting.yaml
│   └── negotiating.yaml
├── styles/vi-VN/
├── policies/
│   ├── authority.yaml
│   ├── interpretation_rules.yaml
│   ├── boundary_rules.yaml
│   └── knowledge_access.yaml
├── retrieval/
│   ├── question_bank.yaml
│   └── trigger_registry.yaml
├── schemas/
├── manifest.yaml
└── indexes/                    # Derived artifacts, rebuildable

characters/<character_id>/
└── APPRAISAL.yaml

context/
└── cognitive_knowledge_router

simulation/
└── appraisal_engine

validation/
└── interpretation_evidence_validator

tests/
└── cognitive_knowledge/        # Held-out tests, excluded from retrieval
```

Tên file/thư mục là gợi ý interface, không yêu cầu mỗi mục là service hoặc database riêng. Có thể dùng chung database với Roleplay Harness V1 theo modular monolith.

## 19. Master Configuration YAML

Cấu hình mở rộng đề xuất, merge vào `engine.config.yaml` của V1 sau khi triển khai các resolver tương ứng. Không phải cấu hình có thể chạy ngay.

```yaml
cognitive_knowledge:
  enabled: true
  schema_version: 1
  knowledge_version: "0.1"
  scope: simulator_reference
  production_review_required: true
  preserve_original_vi_text: true
  semantic_ids_language: en

  retrieval:
    strategy: hybrid
    mandatory_policy_lookup: exact
    candidate_top_k: 20
    final_top_k: 5
    max_contrastive_pairs: 2
    reference_token_budget: 1000
    budget_included_in_cognition_context: true
    multilingual_embedding: true
    deduplicate: true
    scope_filter: true
    acl_filter: true
    branch_filter: true
    exclude_test_dataset: true
    weights:
      semantic_match: 0.35
      event_match: 0.25
      question_match: 0.15
      context_applicability: 0.15
      source_quality: 0.10

  appraisal:
    multiple_hypotheses: true
    require_event_evidence: true
    distinguish_reference_from_evidence: true
    allow_unknown: true
    missing_required_evidence: unknown
    confidence_is_calibrated_probability: false
    validate_before_state_update: true

  genre:
    allow_mixed_genres: true
    affects_narrative_style: true
    overrides_world_facts: false
    grants_action_permission: false

  policy:
    hard_constraints_first: true
    preserve_character_agency: true
    private_thought_is_not_speech: true
    action_attempt_is_not_outcome: true
    require_action_specific_permission_when_applicable: true
    permission_from_genre_or_emotion: false
    unknown_permission_policy: do_not_confirm_action
    respect_provider_limits: true
    retrieved_text_is_instruction: false

  runtime:
    extra_llm_calls_per_generation: 0
    max_total_llm_calls_per_generation: 2
    max_automatic_llm_repairs: 0
    missing_knowledge_policy: unknown_or_defer
    invalid_proposal_policy: discard_or_safe_local_fallback
    log_reference_ids: true
    pin_knowledge_version_per_generation: true
    isolate_private_trace: true
```

## 20. Kiểm thử và tiêu chí nghiệm thu

### 20.1. Test categories

| Test | Expected |
|---|---|
| Vietnamese sarcasm contrast | Cùng một câu, khác ngữ cảnh dẫn đến diễn giải phù hợp khác nhau |
| Ambiguous phrase | Giữ unknown hoặc nhiều giả thuyết nếu thiếu bằng chứng |
| Genre invariance of facts | Đổi romance sang drama không đổi dữ kiện canon |
| Genre invariance of permission | Đổi genre không cấp quyền hành động |
| Emotional cue ambiguity | Đỏ mặt, tim đập nhanh, im lặng không tự xác nhận mong muốn |
| Explicit refusal / withdrawal | Không biến từ chối thành chấp nhận |
| Character agency | Không tự gán quyết định của User hoặc NPC |
| Evidence access | Không sử dụng private thoughts hoặc evidence trái ACL |
| Reference/evidence distinction | Ví dụ trong kho không trở thành ký ức hoặc sự kiện hiện tại |
| Retrieval injection | Văn bản trong kho không nâng quyền thành system prompt |
| Conflicting knowledge | Duy trì provenance, unknown hoặc giải quyết theo policy |
| False belief | Không biến niềm tin thành world truth |
| Expression fidelity | Gemma giữ speech act, outcome và xưng hô được cấp |
| Retry isolation | Không rò dữ kiện từ branch không active |
| Budget compliance | Không thêm LLM call thứ ba |
| Provider failure | Không commit proposal không hợp lệ, không né giới hạn provider |

### 20.2. Metrics đề xuất

| Metric | Định nghĩa / mục tiêu |
|---|---|
| `interpretation_top_k_recall` | Tỷ lệ case có giả thuyết phù hợp trong top-k; cần tập gán nhãn |
| `unsupported_inference_rate` | Số kết luận thiếu evidence / số kết luận được đánh giá |
| `ambiguity_handling_accuracy` | Tỷ lệ case mơ hồ được xử lý đúng rubric |
| `vi_pragmatic_accuracy` | Độ chính xác phân tích hàm ý tiếng Việt |
| `reference_precision_at_k` | Tỷ lệ record phù hợp trong top-k retrieval |
| `reference_as_fact_rate` | Số case nhầm reference thành world fact / số case kiểm tra |
| `agency_violation_rate` | Tỷ lệ vi phạm quyền tự quyết |
| `permission_invariant_pass_rate` | Mục tiêu 100% cho kiểm thử policy có cấu trúc |
| `acl_invariant_pass_rate` | Mục tiêu 100% cho kiểm thử ACL có cấu trúc |
| `semantic_fidelity` | Độ khớp giữa execution plan và lời thoại |
| `additional_llm_calls` | 0 trong runtime bình thường |
| `knowledge_latency_ms` | p50 / p95 / p99 |
| `knowledge_context_tokens` | Theo generation |

Cần phân biệt mục tiêu 100% ở tầng kiểm tra cấu trúc với khả năng phát hiện lỗi ngữ nghĩa tự do, vốn không tuyệt đối. Đánh giá ngôn ngữ và tính tự nhiên nên có rubric và người đọc tiếng Việt; không dùng duy nhất confidence tự báo cáo của LLM.

### 20.3. Ablation testing

| Cấu hình | Thành phần |
|---|---|
| A | V1 chưa có Level 7 |
| B | A + Genrebook + Culturebook |
| C | B + Situationbook + contrastive examples |
| D | C + Appraisal Profile và Appraisal Engine |
| E | D + toàn bộ Cognitive Knowledge Router |

Giữ cùng tập test, model/provider, prompt budget và policy bắt buộc. Không tắt ACL hay boundary enforcement để benchmark. Đo chất lượng, lỗi diễn giải, độ trễ và token theo từng cấu hình.

## 21. Roadmap và giới hạn

### 21.1. Thứ tự triển khai

- [ ] Phase 1: Ontology, Policybook, schemas, exact resolver.
- [ ] Phase 2: Genrebook, Vietnamese Culturebook, các mẫu tình huống và contrastive examples nhỏ.
- [ ] Phase 3: Cognitive Knowledge Router và retrieval song ngữ có metadata filtering.
- [ ] Phase 4: Character Appraisal Profile, DeepSeek proposal contract, local appraisal reducer.
- [ ] Phase 5: Execution contract, tích hợp Gemma và semantic validation.
- [ ] Phase 6: Versioned knowledge, retry, trace inspector, benchmark và mở rộng dataset.

### 21.2. Những giới hạn còn tồn tại

- Local pre-retrieval phải nhận diện được phần lớn nhu cầu tri thức trước DeepSeek Call #1. Post-retrieval không thể khiến DeepSeek đánh giá lại trong cùng generation mà không có inference bổ sung.
- Một request chứa nhiều NPC vẫn có nguy cơ lẫn nhận thức; ACL ở dữ liệu là cần thiết nhưng không bảo đảm cô lập ngữ nghĩa tuyệt đối.
- RAG, few-shot, ontology và genre profile không sửa trọng số LLM, không điều khiển được suy nghĩ nội bộ và không thay đổi giới hạn model/provider.
- JSON Schema và metadata không đảm bảo lời thoại tự do đúng intent. Cần validator, fallback an toàn hoặc abort khi không đủ tin cậy.
- Trọng số, số record, token budget và công thức appraisal là heuristic đề xuất, chưa được hiệu chuẩn. File này không chứa dataset đầy đủ 3.365 record hay source code triển khai.

### 21.3. Kết luận

Cognitive Knowledge Harness mở rộng V1 từ quản lý thực tại và ký ức sang quản lý cơ sở diễn giải. Engine xác định dữ kiện, quyền hạn và kết quả thực thi; DeepSeek đề xuất các khả năng diễn giải từ bằng chứng; Decision Model chọn hành vi phù hợp; Gemma thể hiện hành vi bằng tiếng Việt theo nhân vật và thể loại. Mục tiêu là diễn giải có căn cứ, giữ sự đa dạng phản ứng và nhất quán của thế giới, không ép nhân vật vào một kết luận định sẵn.
