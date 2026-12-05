# 07. Ngân hàng Định lượng — Roleplay Harness V1
## Quantitative Specification — Bản đặc tả định lượng

**Trạng thái:** Living Draft V1 *(Ngân hàng định lượng gốc của Engine — sẽ tiếp tục được bổ sung, chỉnh sửa và hiệu chỉnh thêm)* · **Ngôn ngữ roleplay:** `vi-VN` · **Kiến trúc:** Modular Monolith, data-driven, event-driven, stateful.

> [!NOTE]
> **Ghi chú Ngân hàng Định lượng (Living Document):**
> 1. Tài liệu này là **ngân hàng định lượng gốc của Engine**, tổng hợp đầy đủ các tham số, thang đo, công thức, ngưỡng và mô hình trạng thái có thể định lượng. **Nội dung sẽ tiếp tục được bổ sung, chỉnh sửa và hiệu chỉnh thêm** qua quá trình triển khai `Milestone V0.1` và chạy Ablation Benchmark thực tế.
> 2. Về cấu hình vận hành thực tế đã khóa cho `Milestone V0.1` trên `VietRP-Server` (provider **OpenRouter + Google AI Studio**, embedding **`multilingual-e5-small` ONNX INT8 `384-dim`**, **Copy-on-Fork**, **Native Schema**, **Local Repair + Strict Abort**), xem thêm tại [06-ADR.md](06-ADR.md). Các tham số baseline định lượng bên dưới dùng để đối chiếu và hiệu chỉnh; danh sách model đang xét theo ADR-002.

Tài liệu đặc tả các thành phần có thể biểu diễn bằng dữ liệu, công thức, thuật toán, quy tắc và tham số cấu hình, nhằm giảm lượng công việc mà LLM phải tự suy diễn trong mỗi lượt chat.

- **Cognition (OpenRouter):** xử lý ngữ nghĩa, nhận thức, tâm lý và đề xuất hành vi (API call #1). GLM-5.3-Flash được ưu tiên kiểm thử; DeepSeek V4.1 Flash 1017 là baseline; danh sách đầy đủ ở [ADR-002](06-ADR.md).
- **Decision Model:** tính toán, kiểm tra điều kiện và lựa chọn hành vi bằng thuật toán local.
- **Expression (Google AI Studio):** Gemma 4 31B IT mặc định, Gemma 4 26B A4B IT tùy chọn; cùng viết lời thoại tiếng Việt theo Execution Contract (API call #2).
- **Engine:** quản lý thực tại, trạng thái, quy luật, bộ nhớ, quyền hạn và transaction.
- **Ngân sách:** tối đa 2 LLM API calls mỗi generation đầy đủ tại runtime; không tính chi phí khởi tạo. RAG và embedding giả định chạy local.

> Các giá trị mặc định, ngưỡng, trọng số và ví dụ là baseline thiết kế, chưa được benchmark trên hai model hoặc provider cụ thể, không phải thang đo tâm lý học lâm sàng hay xác suất đã hiệu chuẩn. Model ID là nhãn cấu hình dự kiến. Các mô phỏng tương tác trong bản chat được chuyển thành ví dụ tĩnh. Những ràng buộc có thể kiểm tra bằng code phải được tách khỏi đánh giá ngữ nghĩa best-effort.

## Mục lục

- [I. Tiêu chuẩn định lượng](#i-tiêu-chuẩn-định-lượng)
- [II. Character Quantification](#ii-character-quantification)
- [III. Social Quantification](#iii-social-quantification)
- [IV. World & Spatial Quantification](#iv-world--spatial-quantification)
- [V. Perception & Information Quantification](#v-perception--information-quantification)
- [VI. Memory, Knowledge & Belief Quantification](#vi-memory-knowledge--belief-quantification)
- [VII. Decision Model Quantification](#vii-decision-model-quantification)
- [VIII. Group Chat & Conversation Quantification](#viii-group-chat--conversation-quantification)
- [IX. Narrative & Character Development](#ix-narrative--character-development)
- [X. Vietnamese Expression Quantification](#x-vietnamese-expression-quantification)
- [XI. LLM, Context & Runtime Quantification](#xi-llm-context--runtime-quantification)
- [XII. Quality Assurance & Engine Validation](#xii-quality-assurance--engine-validation)
- [XIII. Master Configuration V1](#xiii-master-configuration-v1)
- [XIV. Tổng hợp hệ thống định lượng](#xiv-tổng-hợp-hệ-thống-định-lượng)
- [XV. Bộ định lượng tối thiểu nên triển khai](#xv-bộ-định-lượng-tối-thiểu-nên-triển-khai)

---

# I. Tiêu chuẩn định lượng

## 1. Quy ước kiểu dữ liệu toàn hệ thống

| Kiểu dữ liệu | Phạm vi | Ứng dụng |
|---|---|---|
| Normalized scalar | 0.0 → 1.0 | Cảm xúc, nhu cầu, độ thân thiết |
| Signed scalar | -1.0 → 1.0 | Thiện cảm, thái độ, valence |
| Boolean | true / false | Khóa cửa, quyền truy cập |
| Integer | Số nguyên | Lượt nói, vật phẩm, token |
| Float | Số thực | Khoảng cách, trọng số |
| Probability | 0.0 → 1.0 | Lựa chọn ngẫu nhiên |
| Confidence score | 0.0 → 1.0 | Mức chắc chắn của đánh giá |
| Enum | Tập giá trị xác định | Hành động, tư thế, nhận thức |
| Timestamp | World time | Thời điểm sự kiện |
| Duration | Giây | Thời lượng hành động |
| Entity ID | String / UUID | Nhân vật, đồ vật, địa điểm |
| Graph Edge | Quan hệ có hướng | Không gian, xã hội, kiến thức |
| State Machine | Trạng thái hữu hạn | Hoạt động, nhiệm vụ, lời hứa |
| Nullable | null / unknown | Thông tin chưa xác định |

Phân biệt `0`, `false` và `unknown`. Ví dụ trust = 0 khác với việc chưa biết trust. Không tự suy diễn nội tâm User nếu User chưa xác lập.

## 2. Phân loại nguồn dữ liệu

| Loại | Ví dụ | Trách nhiệm |
|---|---|---|
| Exact State | Bella ở nhà bếp | Database |
| Derived State | Nhà bếp có 3 người | Hard Code |
| Configured Value | Impulsivity = 0.15 | Character Profile |
| Estimated Value | Khó chịu thêm 0.15 | DeepSeek đề xuất |
| Computed Value | Utility = 0.82 | Decision Model |
| Stochastic Value | Chọn giữa các hành vi gần điểm | Seeded RNG |
| Semantic Value | Cảm thấy bị xem thường | LLM |
| Rendered Value | Lời thoại tiếng Việt | Gemma |

Số thực do LLM sinh ra vẫn là ước lượng, không phải dữ liệu chính xác chỉ vì có nhiều chữ số thập phân.

## 3. Thang điểm chuẩn hóa

| Khoảng | Mức độ tương đối |
|---|---|
| [0.00, 0.20) | Rất thấp |
| [0.20, 0.40) | Thấp |
| [0.40, 0.60) | Trung bình |
| [0.60, 0.80) | Cao |
| [0.80, 1.00] | Rất cao |

Signed scalar: 0 là trung lập, -1 và +1 là hai cực. Ý nghĩa các đầu mút phải được định nghĩa cho từng thuộc tính. Hàm `clamp(x, lo, hi) = min(hi, max(lo, x))` được dùng xuyên suốt.

---

# II. Character Quantification

## 4. Core Personality

### 4.1. Big Five Personality

| ID | Thuộc tính | Thấp (0) | Cao (1) |
|---|---|---|---|
| `openness` | Cởi mở | Ưa quen thuộc | Khám phá, sáng tạo |
| `conscientiousness` | Tận tâm | Tùy hứng | Kỷ luật, trách nhiệm |
| `extraversion` | Hướng ngoại | Hướng nội | Thích giao tiếp |
| `agreeableness` | Hòa hợp | Hay đối đầu | Hợp tác, nhường nhịn |
| `neuroticism` | Nhạy cảm tiêu cực | Ổn định | Dễ lo âu, bất an |

### 4.2. Behavioral Traits

Mỗi thuộc tính dùng thang 0–1, cao nghĩa là xu hướng mạnh hơn.

| ID | Thuộc tính | Ảnh hưởng |
|---|---|---|
| `autonomy` | Tự chủ | Chống áp đặt |
| `assertiveness` | Quyết đoán | Bày tỏ ý kiến |
| `impulsivity` | Bốc đồng | Quyết định nhanh |
| `patience` | Kiên nhẫn | Chờ đợi |
| `empathy` | Đồng cảm | Quan tâm cảm xúc người khác |
| `curiosity` | Tò mò | Tìm thông tin |
| `courage` | Can đảm | Đối diện rủi ro |
| `cautiousness` | Thận trọng | Tránh hành vi thiếu chắc chắn |
| `honesty` | Trung thực | Xu hướng nói thật |
| `loyalty` | Trung thành | Duy trì cam kết |
| `pride` | Tự trọng | Nhạy cảm với xúc phạm |
| `forgiveness` | Bao dung | Bỏ qua lỗi lầm |
| `competitiveness` | Cạnh tranh | Muốn vượt qua người khác |
| `playfulness` | Tinh nghịch | Đùa giỡn, trêu chọc |
| `possessiveness` | Chiếm hữu | Muốn giữ sự chú ý hoặc quan hệ |
| `privacy_orientation` | Coi trọng riêng tư | Giữ kín thông tin cá nhân |
| `emotional_expressiveness` | Bộc lộ cảm xúc | Thể hiện nội tâm |
| `emotional_regulation` | Điều tiết cảm xúc | Kiềm chế phản ứng |
| `conflict_avoidance` | Né xung đột | Hạn chế đối đầu |
| `adaptability` | Thích nghi | Phản ứng với hoàn cảnh mới |
| `initiative` | Chủ động | Tự khởi tạo hành vi |
| `risk_tolerance` | Chấp nhận rủi ro | Chọn hành vi bất định |
| `talkativeness` | Thích nói | Tần suất tham gia |
| `suggestibility` | Dễ bị tác động | Thay đổi ý kiến |

Không cần bật cả 29 thuộc tính cho mọi nhân vật. Tránh cộng trùng ảnh hưởng của các thuộc tính tương quan.

### 4.3. Character Personality Matrix — ví dụ

| Thuộc tính | Alice | Bella | Celine |
|---|---:|---:|---:|
| extraversion | 0.80 | 0.30 | 0.90 |
| agreeableness | 0.90 | 0.25 | 0.50 |
| autonomy | 0.50 | 0.95 | 0.75 |
| impulsivity | 0.70 | 0.15 | 0.90 |
| empathy | 0.85 | 0.45 | 0.55 |
| patience | 0.50 | 0.90 | 0.40 |
| curiosity | 0.80 | 0.50 | 0.95 |
| playfulness | 0.85 | 0.30 | 0.90 |
| emotional_regulation | 0.80 | 0.65 | 0.50 |
| talkativeness | 0.90 | 0.35 | 0.95 |

## 5. Core Values

Personality mô tả xu hướng hành vi; Values mô tả điều nhân vật coi trọng. Mỗi value có trọng số 0–1; tổng không nhất thiết bằng 1 trừ khi công thức yêu cầu.

| ID | Giá trị |
|---|---|
| `freedom` | Tự do |
| `family` | Gia đình |
| `friendship` | Tình bạn |
| `love` | Tình yêu |
| `security` | An toàn |
| `justice` | Công bằng |
| `honor` | Dan dự |
| `truth` | Sự thật |
| `achievement` | Thành tựu |
| `comfort` | Thoải mái |
| `knowledge` | Kiến thức |
| `wealth` | Tài sản |
| `social_status` | Địa vị |
| `duty` | Trách nhiệm |
| `privacy` | Riêng tư |
| `independence` | Độc lập |

```json
{
  "values": {
    "independence": 0.95,
    "honor": 0.85,
    "truth": 0.90,
    "family": 0.80,
    "friendship": 0.75,
    "social_status": 0.30
  }
}
```

Nguyên tắc tuyệt đối thuộc `hard_constraints`, không chỉ là trọng số cao.

## 6. Emotion State

| ID | Cảm xúc |
|---|---|
| `joy` | Vui vẻ |
| `sadness` | Buồn bã |
| `anger` | Tức giận |
| `fear` | Sợ hãi |
| `anxiety` | Lo âu |
| `disgust` | Chán ghét |
| `surprise` | Bất ngờ |
| `shame` | Xấu hổ |
| `guilt` | Tội lỗi |
| `jealousy` | Ghen tuông |
| `embarrassment` | Ngượng ngùng |
| `disappointment` | Thất vọng |
| `frustration` | Bực bội |
| `relief` | Nhẹ nhõm |
| `hope` | Hy vọng |
| `excitement` | Phấn khích |
| `loneliness` | Cô đơn |
| `boredom` | Buồn chán |
| `confusion` | Bối rối |
| `concern` | Lo lắng cho người khác |
| `affection` | Yêu mến tức thời |
| `satisfaction` | Hài lòng |
| `stress` | Căng thẳng |

Thang 0–1, các chiều không cần cộng thành 1. Bella có thể anger = 0.7 và concern = 0.8 cùng lúc.

### 6.1. PAD State

| Field | Range | Ý nghĩa |
|---|---|---|
| `pleasure` | -1 → 1 | Khó chịu → dễ chịu |
| `arousal` | 0 → 1 | Bình tĩnh → kích động |
| `dominance` | -1 → 1 | Bất lực → kiểm soát |

PAD là lớp tổng hợp; tránh cập nhật độc lập hai lớp gây mâu thuẫn.

### 6.2. Emotion Update

$$E'=\operatorname{clamp}(E+\Delta E,0,1)$$

$$\Delta E=A\times S\times P\times(1-R)$$

| Biến | Ý nghĩa |
|---|---|
| A | Appraisal có dấu do DeepSeek đề xuất |
| S | Mức nghiêm trọng của sự kiện |
| P | Độ nhạy cảm với sự kiện |
| R | Điều tiết phản ứng cảm xúc |

Giới hạn delta theo policy trước khi áp dụng. Công thức là heuristic; từng cảm xúc có thể có hàm riêng.

### 6.3. Emotion Decay

$$E(t)=B+(E_0-B)2^{-t/H}$$

- B: mức nền; H: half-life; t: thời gian giả lập (cùng đơn vị với H).
- Ví dụ tĩnh từ simulator: E0 = 0.85, B = 0.10, H = 30 phút. Sau 45 phút không có sự kiện mới, E ≈ 0.365.
- Mâu thuẫn, ký ức và mất lòng tin không tự biến mất chỉ vì cảm xúc suy giảm.

## 7. Needs State

0 = không thiếu hụt; 1 = thiếu hụt cao nhất theo mô hình.

| ID | Nhu cầu |
|---|---|
| `hunger` | Ăn uống |
| `thirst` | Nước |
| `fatigue` | Nghỉ ngơi |
| `sleep_need` | Ngủ |
| `social_need` | Giao tiếp |
| `attention_need` | Được chú ý |
| `affection_need` | Yêu thương |
| `privacy_need` | Không gian riêng |
| `safety_need` | An toàn |
| `comfort_need` | Thoải mái |
| `entertainment_need` | Giải trí |
| `achievement_need` | Thành tựu |
| `autonomy_need` | Tự quyết |
| `curiosity_need` | Giải đáp thắc mắc |
| `hygiene_need` | Vệ sinh cá nhân |

$$N'=\operatorname{clamp}(N+r\Delta t-S,0,1)$$

r: tốc độ tăng nhu cầu; Δt: giờ giả lập; S: mức thỏa mãn từ hành động.

| Nhu cầu | Rate/giờ | Hành vi đáp ứng |
|---|---:|---|
| Hunger | 0.08 | Ăn |
| Thirst | 0.12 | Uống nước |
| Fatigue | 0.06 | Nghỉ |
| Sleep need | 0.05 | Ngủ |
| Social need | 0.04 | Trò chuyện |
| Entertainment | 0.03 | Giải trí |

Rate minh họa, không phải mô hình sinh lý học.

## 8. Physical State

| ID | Kiểu | Ví dụ |
|---|---|---|
| `health` | Scalar | 1.0 |
| `energy` | Scalar | 0.85 |
| `pain` | Scalar | 0.0 |
| `mobility` | Scalar | 1.0 |
| `balance` | Scalar | 0.9 |
| `physical_strength` | Scalar tương đối | 0.55 |
| `dexterity` | Scalar tương đối | 0.75 |
| `stamina` | Scalar | 0.8 |
| `consciousness` | Enum | awake |
| `posture` | Enum | sitting |
| `location_id` | Entity ID | kitchen |
| `position` | Vector / zone ID | kitchen_counter |
| `orientation` | Góc / target ID | user |
| `holding` | Entity ID[] | cup |
| `conditions` | State[] | tired |
| `clothing` | Entity ID[] | shirt_01 |

Tư thế, vị trí, tỉnh táo và vật phẩm là state có cấu trúc, không phải Utility.

## 9. Skills & Capabilities

| Field | Phạm vi |
|---|---|
| `proficiency` | 0–1 |
| `experience` | Số lần / điểm kinh nghiệm |
| `familiarity` | 0–1 |
| `confidence` | 0–1 |
| `required_tools` | Entity ID[] |
| `required_knowledge` | Knowledge ID[] |
| `required_duration` | Giây |
| `last_used` | Timestamp |

```json
{
  "skill_id": "cooking",
  "owner_id": "bella",
  "proficiency": 0.85,
  "experience": 240,
  "familiarity": 0.90,
  "confidence": 0.80
}
```

Confidence không đồng nhất với năng lực thực tế.

---

# III. Social Quantification

## 10. Relationship State

Đồ thị có hướng; tối đa n(n−1) cạnh, tức 12 cạnh với 1 User và 3 NPC. Các cạnh User → NPC có thể chưa xác định nếu User không khai báo.

| ID | Phạm vi | Ý nghĩa |
|---|---|---|
| `affinity` | -1 → 1 | Ghét – thích |
| `trust` | 0–1 | Tin tưởng |
| `respect` | 0–1 | Tôn trọng |
| `familiarity` | 0–1 | Quen thuộc |
| `attachment` | 0–1 | Gắn bó |
| `intimacy` | 0–1 | Gần gũi quan hệ |
| `comfort` | 0–1 | Thoải mái tương tác |
| `admiration` | 0–1 | Ngưỡng mộ |
| `romantic_interest` | 0–1 | Hứng thú lãng mạn |
| `rivalry` | 0–1 | Cạnh tranh |
| `resentment` | 0–1 | Oán giận |
| `suspicion` | 0–1 | Nghi ngờ |
| `fear` | 0–1 | E ngại |
| `dependency` | 0–1 | Phụ thuộc |
| `tension` | 0–1 | Căng thẳng |
| `perceived_status_gap` | -1 → 1 | Chênh lệch địa vị theo cảm nhận |
| `interaction_count` | Integer | Tổng tương tác |
| `last_interaction` | Timestamp | Lần tương tác gần nhất |

Không hợp nhất thành một `relationship_level` duy nhất.

## 11. Relationship Matrix

Trust Matrix minh họa (hàng → cột):

| From / To | User | Alice | Bella | Celine |
|---|---:|---:|---:|---:|
| User | — | ? | ? | ? |
| Alice | 0.85 | — | 0.90 | 0.80 |
| Bella | 0.40 | 0.85 | — | 0.75 |
| Celine | 0.80 | 0.80 | 0.85 | — |

`?` = unknown. Mỗi cạnh chỉ cần lưu một lần với các thuộc tính; matrix là view truy vấn.

## 12. Relationship Update

$$R'=\operatorname{clamp}(R+\operatorname{clamp}(\Delta R,-L_-,L_+),R_{min},R_{max})$$

| Thuộc tính | Max gain/event | Max loss/event |
|---|---:|---:|
| Trust | 0.03 | 0.15 |
| Affinity | 0.05 | 0.12 |
| Respect | 0.04 | 0.10 |
| Familiarity | 0.03 | 0.00 |
| Attachment | 0.02 | 0.08 |
| Romantic interest | 0.02 | 0.10 |
| Resentment | 0.15 | 0.05 |
| Tension | 0.20 | 0.15 |

Giới hạn áp dụng sự kiện thường; bước ngoặt dùng policy riêng. Bổ sung `per_turn_delta_limit` và deduplicate cùng nguyên nhân. Rmin/Rmax theo range từng thuộc tính.

## 13. Boundary & Permission State

| Field | Giá trị |
|---|---|
| `boundary_type` | physical / emotional / social / privacy |
| `target_scope` | self / individual / group |
| `status` | allowed / denied / conditional / unknown |
| `agreement_status` | granted / denied / withdrawn / unknown |
| `condition_ids` | Điều kiện áp dụng |
| `valid_until` | Timestamp / null |
| `source_event_id` | Sự kiện thiết lập |
| `revocable` | Boolean |

Trust và affection không tự động cấp quyền. Hard constraints kiểm tra trước Utility AI; quyền chưa xác định không được mặc định là granted.

## 14. Address Matrix — Xưng hô tiếng Việt

| Field | Ví dụ |
|---|---|
| `speaker_id` | bella |
| `target_id` | alice |
| `self_pronoun` | chị |
| `target_pronoun` | em |
| `third_person_reference` | con bé |
| `honorific` | null |
| `formality` | 0.35 |
| `politeness` | 0.80 |
| `intimacy_style` | 0.60 |
| `allowed_variants` | chị / tôi |
| `forbidden_variants` | tao / mày |
| `context_scope` | private / public / any |
| `transition_conditions` | Danh sách điều kiện |
| `last_changed_at` | World timestamp |

Ưu tiên: Explicit Override > Pair Rule > Context Rule > Social Rule > Default (chỉ xét rule đủ điều kiện). Engine quyết định rule; Gemma vận dụng tiếng Việt.

| Speaker → Target | User | Alice | Bella | Celine |
|---|---|---|---|---|
| Alice | tớ / cậu | — | em / chị | tớ / cậu |
| Bella | tôi / cậu | chị / em | — | chị / em |
| Celine | em / anh | tớ / cậu | em / chị | — |

## 15. Social Event Taxonomy

| Event ID | State có thể bị ảnh hưởng |
|---|---|
| `compliment` | Joy, affinity |
| `insult` | Anger, respect |
| `apology` | Tension, resentment |
| `promise_made` | Commitment |
| `promise_kept` | Trust, respect |
| `promise_broken` | Trust, disappointment |
| `help_given` | Trust, affinity |
| `help_refused` | Belief, emotion |
| `gift_offered` | Emotion, pending action |
| `secret_disclosed` | Knowledge, trust |
| `boundary_respected` | Comfort, trust |
| `boundary_violated` | Anger, comfort, trust |
| `invitation` | Pending decision |
| `rejection` | Emotion, belief |
| `agreement` | Commitment / conversation |
| `conflict` | Tension |
| `reconciliation` | Resentment, tension |
| `deception_discovered` | Belief, trust |
| `shared_experience` | Familiarity, memory |

Không mặc định mọi lời khen tăng affinity: DeepSeek đánh giá chân thành, mỉa mai hay gây khó chịu; engine giới hạn hiệu ứng.

---

# IV. World & Spatial Quantification

## 16. Location Graph

Hai cấu trúc: cây phân cấp (thuộc về đâu) và đồ thị kết nối (đi từ đâu đến đâu).

```mermaid
graph TD
  H["House"] -.-> L["Living room"]
  H -.-> C["Hallway"]
  H -.-> K["Kitchen"]
  H -.-> B["Bedroom"]
  L --- C
  C --- K
  C --- B
  L --- K
```

### Location Node

| Field | Kiểu |
|---|---|
| `location_id` | ID |
| `parent_id` | ID |
| `location_type` | world / region / building / floor / room / zone |
| `capacity` | Integer |
| `area_m2` | Float / nullable |
| `privacy_level` | 0–1 |
| `light_level` | 0–1 |
| `noise_level` | 0–1 hoặc dB |
| `temperature` | °C / nullable |
| `access_policy_id` | ID |
| `objects` | Entity ID[] (view nếu có thể suy ra) |

`occupants` được tính từ vị trí nhân vật, tránh hai nguồn sự thật.

### Location Edge

| Field | Ý nghĩa |
|---|---|
| `from` / `to` | Hai địa điểm |
| `distance_m` | Khoảng cách nếu biết |
| `travel_time_s` | Thời gian di chuyển cơ sở |
| `bidirectional` | Đi hai chiều |
| `barrier_id` | Cửa / vật cản |
| `is_passable` | Suy ra từ vật cản và điều kiện |
| `visual_transmission` | Độ truyền tầm nhìn |
| `audio_transmission` | Độ truyền âm |
| `required_permission` | Quyền đi qua |

BFS, Dijkstra hoặc A* tùy dữ liệu. Room + Zone đủ cho V1, không cần tọa độ 3D.

## 17. Distance & Interaction Range

| Khoảng cách | Phân loại |
|---|---|
| 0–0.5 m | Immediate |
| >0.5–1.5 m | Close |
| >1.5–3 m | Conversational |
| >3–8 m | Nearby |
| >8 m | Distant |

Không tự xác nhận khả năng tiếp xúc, nhìn, nghe chỉ dựa vào khoảng cách. Xét tư thế, vật cản, quyền hạn, môi trường.

## 18. Object & Inventory State

| Field | Kiểu |
|---|---|
| `object_id` | ID |
| `object_type` | Enum |
| `location_id` | ID |
| `container_id` | ID / null |
| `owner_id` | ID / null |
| `held_by` | ID / null |
| `quantity` | Integer |
| `condition` | 0–1 |
| `durability` | 0–1 |
| `weight_kg` | Float |
| `volume` | Float, đơn vị theo schema |
| `is_open` | Boolean / null |
| `is_locked` | Boolean / null |
| `is_active` | Boolean |
| `is_consumable` | Boolean |
| `remaining_uses` | Integer |
| `properties` | Typed object |

Một vật phẩm có đúng một vị trí vật lý hiệu lực; suy ra qua container/holder khi cần. Quyền sở hữu không đồng nhất với vị trí.

## 19. Action Registry

| Nhóm | Action IDs |
|---|---|
| Movement | move, approach, leave, follow, turn, stop |
| Posture | sit, stand, lie_down, kneel |
| Observation | look_at, observe, listen, inspect |
| Communication | speak, ask, answer, whisper, shout |
| Social | greet, invite, refuse, apologize, comfort, tease |
| Information | disclose, conceal, inquire, recall |
| Objects | take, hold, release, place, open, close |
| Inventory | offer, give, receive, consume, store |
| Activities | cook, read, study, work, rest, sleep |
| Expression | smile, frown, nod, shake_head, sigh |
| Decision | accept, decline, negotiate, postpone |
| Inaction | wait, remain_silent, continue_activity |

```yaml
action:
  id: move
  preconditions:
    - actor_exists
    - actor_is_conscious
    - destination_exists
    - path_is_accessible
  duration:
    type: dynamic
  effects:
    - update_location
    - update_activity
    - recalculate_perception
  failure_outcomes:
    - blocked
    - inaccessible
    - interrupted
  authority:
    actor_controls_intention: true
    engine_controls_outcome: true
```

Registry mở rộng bằng plugin hoặc action tổng hợp từ primitives. Không cần liệt kê trước mọi câu hành động trong ngôn ngữ tự nhiên.

## 20. Action Resolution

| Field | Giá trị |
|---|---|
| `action_status` | proposed / attempted / running / completed / failed / cancelled |
| `difficulty` | 0–1 |
| `capability` | 0–1 |
| `effort` | 0–1 |
| `estimated_duration_s` | Float |
| `progress` | 0–1 |
| `interruptibility` | 0–1 |
| `resource_cost` | Typed numeric object |
| `preconditions_passed` | Boolean |
| `requires_target_response` | Boolean |
| `outcome` | Enum |
| `effects` | State delta[] |

Intention → Attempt → Resolution → Outcome. Hard constraints trước; chỉ dùng randomness khi kết quả thực sự bất định. Không cần tung xác suất khi mở cửa bình thường đã biết là mở được.

## 21. World Clock & Activity State

| Field | Kiểu |
|---|---|
| `world_timestamp` | Integer seconds |
| `day_index` | Integer |
| `time_scale` | Float |
| `turn_elapsed_s` | Float |
| `activity_id` | ID |
| `started_at` | Timestamp |
| `expected_end_at` | Timestamp |
| `progress` | 0–1 |
| `priority` | 0–1 |
| `interruptible` | Boolean |
| `next_scheduled_event` | Timestamp |

$$Progress=\operatorname{clamp}((t-t_{start})/Duration,0,1)$$

Nếu tạm dừng, dùng thời gian thực hiện tích lũy. Duration = 0 phải được xử lý như sự kiện tức thời, không chia cho 0.

| Hành vi | Duration minh họa |
|---|---|
| Gật đầu | 1s |
| Quay người | 1–2s |
| Đứng dậy | 2–4s |
| Sang phòng kế bên | 3–15s |
| Uống một ngụm nước | 2–5s |
| Lời thoại ngắn | 2–8s |
| Lời thoại dài | 8–30s |
| Chuyển cảnh | Theo thời gian xác thực |

Không cộng dồn duration của các hành động đồng thời như hành động nối tiếp. Dùng Discrete Event Simulation để tiến world clock và kích hoạt sự kiện tới hạn.

---

# V. Perception & Information Quantification

## 22. Semantic Event Schema

| Field | Giá trị |
|---|---|
| `event_id` | ID duy nhất |
| `actor_id` | Entity ID |
| `target_ids` | Entity ID[] |
| `sequence` | Integer |
| `timestamp` | World time |
| `type` | speech / action / thought / emotion / expression / narration / ooc |
| `modality` | performed / attempted / intended / imagined / remembered / hypothetical / negated / claimed / uncertain |
| `channel` | visual / auditory / tactile / digital / internal (có thể nhiều kênh) |
| `location_id` | Entity ID |
| `visibility` | owner_only / perception_based / engine_only |
| `intensity` | 0–1 |
| `confidence` | 0–1 |
| `original_text` | Tiếng Việt gốc |
| `semantic_payload` | Structured data |
| `evidence_event_ids` | ID[] |
| `caused_by` | ID[] |
| `branch_id` | ID |

Một hành động đặt mạnh cốc xuống bàn có thể vừa visual vừa auditory. `internal` + `owner_only` không được nâng quyền bằng điểm perception. UI visibility, world visibility, knowledge access và model context là bốn lớp khác nhau.

```json
{
  "actor_id": "user",
  "segments": [
    {"id": "e1", "type": "action", "content": "Tôi nhìn Bella.", "modality": "performed", "channel": "visual"},
    {"id": "e2", "type": "thought", "content": "Mình vẫn thích cô ấy.", "channel": "internal", "visibility": "owner_only"},
    {"id": "e3", "type": "speech", "content": "Cậu ăn tối chưa?", "channel": "auditory"}
  ]
}
```

Local Syntax Parser tách cú pháp, DeepSeek xử lý ngữ nghĩa chưa rõ trong call #1. Dữ liệu private đã xác định được loại khỏi context NPC ngay từ đầu; không lấy raw chat history làm context chung. Modality phải được kiểm tra để không biến ý định, tưởng tượng, trích dẫn hoặc phủ định thành hành động đã xảy ra.

## 23. Sensory State

| Field | Phạm vi |
|---|---|
| `visual_acuity` | 0–1 |
| `hearing_acuity` | 0–1 |
| `tactile_awareness` | 0–1 |
| `olfactory_awareness` | 0–1 |
| `alertness` | 0–1 |
| `visual_range_m` | Mét |
| `auditory_range_m` | Mét / null |
| `field_of_view_deg` | Góc nhìn |
| `sensory_impairments` | Enum[] |

$$P_{signal}=I\times T\times S\times F$$

I: cường độ nguồn; T: hệ số truyền; S: khả năng cảm nhận; F: khoảng cách/ánh sáng/điều kiện bổ sung. Các đầu vào chuẩn hóa 0–1, không trộn dB trực tiếp.

## 24. Attention State

| ID | Phạm vi |
|---|---|
| `focus_target` | Entity / Event ID |
| `secondary_targets` | ID[] |
| `focus_strength` | 0–1 |
| `distraction` | 0–1 |
| `alertness` | 0–1 |
| `engagement` | 0–1 |
| `event_salience` | 0–1 |
| `attention_capacity` | Integer |
| `attention_switch_cost` | 0–1 |

$$P_{notice}=P_{signal}\times\operatorname{clamp}(A+0.4S,0,1)$$

A: attention sau khi xét phân tâm; S: salience. Đây là điểm heuristic, không phải xác suất được hiệu chuẩn. `alertness` là một thuộc tính dùng chung hoặc view, tránh hai nguồn state độc lập.

## 25. Perception Thresholds

| Điểm | Kết quả |
|---|---|
| <0.15 | Không nhận thức |
| [0.15, 0.35) | Nhận ra có sự kiện |
| [0.35, 0.65) | Nhận thức một phần |
| ≥0.65 | Nhận thức rõ |
| ACL denied | Không được truy cập, bất kể điểm |

Ví dụ simulator: signal = 0.85, attention = 0.70, salience = 0.50 → P = 0.765 (rõ); private thought → bị chặn trước khi tính điểm.

Nếu chỉ nghe được một phần, context chỉ chứa phần thực sự nghe được hoặc đánh dấu không rõ, không đưa nguyên văn toàn bộ lời thoại rồi yêu cầu LLM giả vờ không biết.

---

# VI. Memory, Knowledge & Belief Quantification

## 26. Memory Record

| Field | Phạm vi |
|---|---|
| `memory_id` | ID |
| `owner_id` | Character ID |
| `memory_type` | episodic / semantic / procedural |
| `importance` | 0–1 |
| `emotional_intensity` | 0–1 |
| `recall_strength` | 0–1 |
| `confidence` | 0–1 |
| `relevance` | 0–1, runtime |
| `recall_count` | Integer |
| `reinforcement_count` | Integer |
| `created_at` | Timestamp |
| `last_recalled_at` | Timestamp |
| `source_event_ids` | ID[] |
| `related_entities` | ID[] |
| `access_scope` | ID[] / policy |
| `branch_id` | ID |
| `retrieval_questions_vi` | String[] |
| `retrieval_questions_en` | String[] |
| `semantic_tags` | Enum[] |
| `original_content_vi` | String |

## 27. Memory Retrieval Score

Lọc ACL và nhánh timeline hợp lệ (bao gồm ancestor hợp lệ) trước khi xếp hạng.

$$M=0.35S+0.20Q+0.15I+0.10E+0.10R+0.05T+0.05G$$

| Biến | Trọng số | Ý nghĩa |
|---|---:|---|
| S | 0.35 | Semantic similarity nội dung |
| Q | 0.20 | Question match |
| I | 0.15 | Importance |
| E | 0.10 | Emotional intensity |
| R | 0.10 | Recency |
| T | 0.05 | Recall strength |
| G | 0.05 | Goal relevance |

Tổng = 1. Chuẩn hóa similarity trước khi kết hợp. Similarity 0.8 không phải xác suất thông tin đúng 80%.

| Tham số | Default V1 |
|---|---:|
| Candidate Top-K / nhân vật | 20 |
| Final Top-K / nhân vật | 5 |
| Max retrieval questions / turn | 12 |
| Max retrieval questions / memory | 5 mỗi ngôn ngữ |
| Minimum relevance score | 0.45 |
| Memory tokens / nhân vật | 800–1.500, trước global budget |
| Recent events ưu tiên | 8–16 |
| Duplicate removal | Bật |
| Entity filtering | Bật |
| Knowledge ACL | Bắt buộc |
| Branch filtering | Bắt buộc |
| Original language preservation | Bật |

Ngưỡng phải hiệu chuẩn theo embedding model; global context budget có quyền giảm Top-K sau khi giữ dữ liệu bắt buộc. Không dùng vector RAG thay exact query cho world state.

```json
{
  "memory_id": "mem_082",
  "owner_id": "bella",
  "original_content_vi": "User đã quên sinh nhật Bella dù từng hứa đến.",
  "semantic_tags": ["broken_promise", "birthday", "disappointment"],
  "retrieval_questions_vi": ["Tại sao Bella giận User?", "User từng thất hứa chuyện gì?"],
  "retrieval_questions_en": ["Why is Bella upset with User?", "What promise did User break?"],
  "related_entities": ["bella", "user"]
}
```

Câu hỏi lập chỉ mục là đường dẫn truy xuất, không phải bằng chứng. Phải đọc record gốc; không cho NPC truy xuất summary hoặc question index chứa thông tin ngoài quyền.

## 28. Memory Decay

$$Strength(t)=Strength_0 2^{-t/H}$$

$$H=H_0(1+3I+2E)(1+0.15N)$$

I: importance; E: emotional intensity; N: số lần củng cố (nên giới hạn). t tính theo world time kể từ lần cập nhật strength tương ứng.

| Memory type | Half-life cơ sở |
|---|---|
| Chi tiết hội thoại | 3 ngày |
| Sự kiện sinh hoạt | 7 ngày |
| Ký ức có cảm xúc | 30 ngày |
| Ký ức quan trọng | 90 ngày |
| Kiến thức cá nhân | 180 ngày |
| Core identity | Không decay tự động |
| World truth | Không decay |
| Active commitment | Không mất vì decay |

Event Store không bị xóa khi nhân vật quên; chỉ ảnh hưởng khả năng hồi tưởng.

## 29. Knowledge & Belief State

| Field | Ý nghĩa |
|---|---|
| `proposition_id` | ID mệnh đề |
| `subject_id` | Chủ thể |
| `predicate` | Quan hệ |
| `object` | Đối tượng / giá trị |
| `owner_id` | Chủ thể nhận thức |
| `epistemic_status` | known / believed / suspected / unknown / disputed |
| `confidence` | 0–1 |
| `source_reliability` | 0–1 |
| `evidence_ids` | Bằng chứng ủng hộ |
| `counter_evidence_ids` | Bằng chứng phản bác |
| `acquisition_type` | observed / heard / inferred / remembered |
| `valid_from` | Thời điểm hiệu lực |
| `valid_until` | Thời điểm hết hiệu lực |
| `last_updated` | Timestamp |

```json
{
  "proposition_id": "prop_001",
  "subject_id": "bella",
  "predicate": "located_at",
  "object": "kitchen",
  "owner_id": "alice",
  "epistemic_status": "believed",
  "confidence": 0.85,
  "acquisition_type": "observed",
  "observed_at": 68400
}
```

Alice tin Bella ở bếp theo lần quan sát trước; không đồng nghĩa với vị trí hiện tại. Tách world truth, claim, observation, belief. Thông tin nghe kể không trở thành ký ức trực tiếp chứng kiến.

## 30. Belief Update Formula

$$B'=B+\alpha r(s-B)$$

B: niềm tin hiện tại; s = 0 phản bác, 1 ủng hộ; r: độ tin cậy bằng chứng; α: độ sẵn sàng cập nhật. Nếu B chưa biết, cần policy khởi tạo hoặc giữ unknown, không tự mặc định bằng 0.

| Nguồn bằng chứng | Reliability khởi điểm |
|---|---:|
| Trực tiếp quan sát rõ | 0.95 |
| Trực tiếp nghe lời kể | 0.80 |
| Người đáng tin kể lại | 0.75 |
| Người lạ kể lại | 0.45 |
| Tin đồn không rõ nguồn | 0.25 |
| Suy luận gián tiếp | 0.35 |

Độ tin cậy khi nghe lời nói khác với độ tin cậy nội dung lời nói. Hạn chế đếm lặp cùng nguồn bằng provenance; đây không phải Bayesian posterior chính xác.

## 31. Question Store

| Field | Kiểu |
|---|---|
| `question_id` | ID |
| `owner_id` | Character ID |
| `question_type` | spatial / social / emotional / knowledge / memory / goal |
| `question_template_id` | ID |
| `importance` | 0–1 |
| `curiosity` | 0–1 |
| `urgency` | 0–1 |
| `uncertainty` | 0–1 |
| `goal_relevance` | 0–1 |
| `answerability` | 0–1 |
| `social_cost` | 0–1 |
| `times_asked` | Integer |
| `created_at` | Timestamp |
| `next_eligible_at` | Timestamp |
| `status` | open / partially_answered / resolved / abandoned |
| `answer_evidence_ids` | ID[] |

$$Q=0.25I+0.25C+0.20U+0.15G+0.15V$$

I: importance; C: curiosity; U: urgency; G: goal relevance; V: uncertainty. Priority cao thúc đẩy tìm hiểu nhưng không bắt buộc hỏi: còn phụ thuộc answerability, social cost, privacy, ngữ cảnh. RAG không có câu trả lời là kết quả `unknown` hợp lệ.

## 32. Question Bank Registry

| ID | Câu hỏi mẫu | Resolver |
|---|---|---|
| LOC01 | X đang ở đâu? | World State |
| LOC02 | Có ai tại X? | Spatial Index |
| LOC03 | X có thể đến Y? | Pathfinding |
| LOC04 | Khoảng cách X–Y? | Spatial Graph |
| OBJ01 | X đang cầm gì? | Inventory |
| OBJ02 | Vật phẩm X ở đâu? | Object State |
| OBJ03 | X có thể dùng Y? | Action Registry |
| PER01 | X có nhìn thấy Y? | Visual Resolver |
| PER02 | X có nghe thấy Y? | Audio Resolver |
| PER03 | X có chú ý đến Y? | Attention |
| SOC01 | X và Y có quan hệ gì? | Social Graph |
| SOC02 | X xưng hô với Y thế nào? | Address Matrix |
| SOC03 | X tin Y đến mức nào? | Relationship State |
| SOC04 | Hai người có mâu thuẫn gì? | Conflict Store |
| SOC05 | X có cam kết nào với Y? | Commitment Store |
| EMO01 | X cảm thấy gì? | Emotion State |
| EMO02 | Điều gì gây cảm xúc? | Event Provenance |
| NEED01 | X thiếu nhu cầu nào? | Needs State |
| ACT01 | X đang làm gì? | Activity State |
| ACT02 | Hoạt động còn bao lâu? | Scheduler |
| GOAL01 | X muốn đạt gì? | Goal State |
| MEM01 | X trải qua chuyện gì liên quan Y? | Memory RAG |
| MEM02 | X gặp Y khi nào? | Event Store |
| KNOW01 | X biết gì về Y? | Knowledge Store |
| KNOW02 | X biết từ đâu? | Provenance |
| BEL01 | X tin điều gì về Y? | Belief State |
| BEL02 | Có bằng chứng phản bác? | Evidence Store |
| QST01 | X còn thắc mắc gì? | Question Store |
| TIME01 | Hiện tại là lúc nào? | World Clock |
| TIME02 | Sự kiện X xảy ra bao lâu rồi? | Event Store |
| AUTH01 | Actor có quyền thực hiện X? | Policy Engine |
| CONV01 | Ai nói chuyện với ai? | Conversation State |
| CONV02 | Ai chờ câu trả lời? | Pending Questions |
| NAR01 | Tình tiết nào chưa giải quyết? | Plot Store |

Template song ngữ, resolver và ID độc lập ngôn ngữ. Mỗi query có perspective, parameters, trigger, permission, cache scope, state version. Các exact query nội bộ có thể biết world truth để kiểm tra luật, nhưng kết quả đưa cho NPC phải theo perspective của NPC.

---

# VII. Decision Model Quantification

## 33. Goal State

| Field | Phạm vi |
|---|---|
| `goal_id` | ID |
| `goal_type` | immediate / short_term / long_term |
| `importance` | 0–1 |
| `urgency` | 0–1 |
| `commitment` | 0–1 |
| `feasibility` | 0–1 |
| `progress` | 0–1 |
| `expected_reward` | 0–1 |
| `expected_cost` | 0–1 |
| `deadline` | Timestamp / null |
| `dependencies` | Goal ID[] |
| `status` | active / suspended / completed / failed / abandoned |

$$G=0.30I+0.25U+0.20C+0.15F+0.10R$$

I: importance; U: urgency; C: commitment; F: feasibility; R: expected reward. Long-term goal không bị xóa vì mục tiêu sinh hoạt có urgency cao hơn.

## 34. Candidate Action Schema

| Feature | Phạm vi |
|---|---|
| `goal_alignment` | 0–1 |
| `value_alignment` | 0–1 |
| `personality_alignment` | 0–1 |
| `emotional_alignment` | 0–1 |
| `need_satisfaction` | 0–1 |
| `social_benefit` | 0–1 |
| `information_gain` | 0–1 |
| `habit_alignment` | 0–1 |
| `personal_cost` | 0–1 |
| `social_cost` | 0–1 |
| `risk` | 0–1 |
| `effort` | 0–1 |
| `novelty` | 0–1 |
| `repetition_penalty` | 0–1 |
| `feasibility` | 0–1 |
| `evidence_confidence` | 0–1 |

| Nguồn | Feature |
|---|---|
| DeepSeek | Goal, value, personality alignment, emotional appraisal, social meaning |
| Engine | Feasibility, repetition, cooldown, distance, resource cost |
| Character Profile | Utility weights |
| World State | Hành động hợp lệ |
| RAG | Evidence liên quan |
| Decision Model | Điểm cuối và lựa chọn |

Candidate có `actor_id`, `action_id`, `target_ids`, `evidence_event_ids`, `preconditions`, `effects`, `alternatives`, `expected_duration`, `requires_target_response`. Một candidate thiếu cơ sở không được phép cập nhật state như sự kiện thật.

## 35. Utility Formula

$$U(a)=\frac{\sum_i w_i f_i(a)}{\sum_i w_i}$$

Cost, risk, effort và repetition penalty chuyển thành `1 - value` khi dùng như tiêu chí tích cực. Hard constraints phải lọc trước. Trọng số không âm, tổng > 0; các feature thiếu phải có policy explicit (không tự coi unknown là 0).

| Criterion | Default weight |
|---|---:|
| Goal alignment | 0.20 |
| Personality & value alignment | 0.20 |
| Emotional alignment | 0.10 |
| Need satisfaction | 0.10 |
| Social benefit | 0.10 |
| Information gain | 0.05 |
| Habit alignment | 0.05 |
| Cost avoidance | 0.10 |
| Risk avoidance | 0.05 |
| Repetition avoidance | 0.05 |
| **Tổng** | **1.00** |

Định nghĩa rõ cách gộp personality/value và các loại cost nếu dùng công thức tổng hợp. Tránh tính trùng feature tương quan.

### 35.1. Utility AI Sandbox (ví dụ tĩnh)

User mời Bella đi chơi trong khi cô ấy muốn dành thời gian cho bản thân. Trọng số minh họa: goal = 0.35, personality = 0.30, social = 0.20, cost avoidance = 0.15. Decision temperature = 0.07.

| Action | Goal | Personality | Social | Personal cost | Utility |
|---|---:|---:|---:|---:|---:|
| Từ chối | .95 | .90 | .30 | .10 | .7975 |
| Thương lượng | .80 | .85 | .75 | .30 | .7900 |
| Đồng ý | .30 | .35 | .95 | .65 | .4525 |
| Im lặng | .45 | .60 | .35 | .10 | .5425 |

Argmax: từ chối. Với softmax và max utility gap 0.15, tập sampling còn từ chối và thương lượng; xác suất xấp xỉ 52.7% và 47.3% theo thuật toán (không phải xác suất hành vi người thật).

## 36. Decision Randomness

$$P(a_i)=\frac{e^{U_i/\tau}}{\sum_j e^{U_j/\tau}}$$

Trong code, trừ max utility khỏi tử số exponent để ổn định số. Nếu τ = 0, dùng argmax.

| Temperature | Hành vi |
|---|---|
| 0 | Argmax |
| 0.01–0.03 | Rất nhất quán |
| 0.04–0.08 | Biến thiên nhẹ |
| 0.09–0.15 | Linh hoạt hơn |
| >0.15 | Khó dự đoán hơn |

Đây là Decision Temperature local, khác temperature của API. Sampling chỉ giữa candidate hợp lệ, trong utility gap cho phép. RNG seed lưu theo generation để replay.

## 37. Decision Model Runtime Config

| Parameter | Default V1 |
|---|---:|
| Candidates / active NPC | 3–5 |
| Maximum candidates / NPC | 8 |
| Default fallback | wait / observe |
| Minimum feasibility | Theo hard constraints |
| Utility threshold | 0.40 |
| Max utility gap for random | 0.15 |
| Decision temperature | 0.05 |
| Decision retry random seed | Seed mới |
| Max conditional plan depth | 2 |
| Max micro-turns | 8 |
| Max AI messages | 6 |
| State updates per event | Whitelist |
| Uncertain action policy | Không tự xác nhận thành công |

Sự kiện vật lý bắt buộc vẫn cập nhật dù không có candidate giao tiếp vượt ngưỡng. Không ép candidate khác khi retry nếu không có hành vi thay thế hợp lệ.

---

# VIII. Group Chat & Conversation Quantification

## 38. Speaker Selection

| Field | Phạm vi |
|---|---|
| `speak_desire` | 0–1 |
| `topic_interest` | 0–1 |
| `topic_relevance` | 0–1 |
| `directly_addressed` | Boolean |
| `response_obligation` | 0–1 |
| `interruption_desire` | 0–1 |
| `information_value` | 0–1 |
| `conversation_engagement` | 0–1 |
| `talkativeness` | 0–1 |
| `recent_speak_count` | Integer |
| `turns_since_last_spoke` | Integer |
| `last_spoken_at` | Timestamp |
| `cooldown_remaining` | Duration |
| `floor_priority` | 0–1 |

$$S=0.25D+0.20R+0.15I+0.15O+0.10T+0.10G+0.05F$$

D = speak desire; R = topic relevance; I = information value; O = response obligation; T = talkativeness; G = engagement; F = fairness adjustment. Fairness chỉ xét người có lý do hợp lệ tham gia, không ép lên tiếng khi ngoài phạm vi nhận thức.

## 39. Speaker Selection Simulator — ví dụ tĩnh

User: “Cậu nghĩ sao về chuyện hôm qua?” trực tiếp hỏi Bella. Celine có mặt và có câu hỏi tồn đọng. Threshold = 0.50, tối đa 2 NPC.

| NPC | D | R | I | O | T | G | F | Score |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Alice | .70 | .65 | .60 | .10 | .80 | .85 | .40 | .5950 |
| Bella | .55 | .95 | .80 | 1.0 | .35 | .75 | .80 | .7475 |
| Celine | .85 | .50 | .45 | .70 | .95 | .85 | .90 | .7100 |

Thứ tự minh họa: Bella → Celine. Nếu Celine không nghe được, loại khỏi tập phản hồi sự kiện; Alice có thể được chọn tiếp. Model này chưa tính đầy đủ phụ thuộc lời thoại hoặc ưu tiên bắt buộc; arbiter phải xét preconditions và quyền của người được hỏi.

## 40. Conversation State

| Field | Kiểu |
|---|---|
| `conversation_id` | ID |
| `participants` | Character ID[] |
| `topic_id` | ID |
| `previous_topics` | ID[] |
| `topic_age_turns` | Integer |
| `floor_owner` | Character ID |
| `last_speaker` | Character ID |
| `pending_questions` | Question ID[] |
| `unanswered_question_count` | Integer |
| `interruption_count` | Integer |
| `silence_duration` | Seconds |
| `tension` | 0–1 |
| `engagement` | 0–1 |
| `topic_saturation` | 0–1 |
| `repetition_score` | 0–1 |
| `topic_shift_desire` | 0–1 |
| `status` | active / paused / ended |

| Parameter | Default |
|---|---|
| NPC messages / User Turn | 1–4 thông thường (có thể 0) |
| Maximum NPC messages | 6 |
| Max consecutive messages / NPC | 2 |
| Maximum micro-turns | 8 |
| Consecutive topic repetition threshold | 3 |
| Speaker fairness window | 10 lượt |
| Interruption limit / turn | 1 |
| Speaker score threshold | 0.50 |
| User participation requirement | Có điểm dừng |

Dừng trước khi cần User quyết định, không tự quyết định thay User. Phân biệt pending câu hỏi trong hội thoại và open question dài hạn của từng NPC.

---

# IX. Narrative & Character Development

## 41. Narrative State

| ID | Ý nghĩa |
|---|---|
| `narrative_tension` | Căng thẳng câu chuyện |
| `conflict_intensity` | Cường độ mâu thuẫn |
| `pacing` | Nhịp diễn biến |
| `novelty` | Độ mới |
| `stagnation` | Trì trệ |
| `repetition` | Lặp lại |
| `emotional_intensity` | Cường độ cảm xúc |
| `plot_progress` | Tiến triển cốt truyện |
| `scene_engagement` | Mức tham gia |
| `resolution_pressure` | Nhu cầu giải quyết tình tiết |
| `user_agency_preserved` | Điểm / pass-fail |

Hầu hết dùng thang 0–1. Agency violation có kết quả pass/fail riêng. Narrative Director tạo hoàn cảnh, không ép nhân vật làm trái bản sắc.

## 42. Plot Thread State

```json
{
  "plot_id": "birthday_conflict",
  "participants": ["user", "bella"],
  "status": "active",
  "importance": 0.80,
  "tension": 0.65,
  "progress": 0.40,
  "resolution_readiness": 0.35,
  "introduced_at_turn": 1,
  "last_referenced_turn": 12,
  "resolution_conditions": ["absence_explained", "expectations_discussed", "conflict_resolved_by_participants"]
}
```

| Status | Ý nghĩa |
|---|---|
| dormant | Chưa kích hoạt |
| introduced | Đã giới thiệu |
| active | Đang phát triển |
| escalating | Tăng cường độ |
| climax | Cao trào |
| resolving | Đang giải quyết |
| resolved | Đã giải quyết |
| abandoned | Không còn theo đuổi |

Progress = 1 không đồng nghĩa resolved nếu điều kiện thực tế chưa hoàn thành.

## 43. Character Development Rate

Thứ tự tốc độ tương đối: emotion (rất nhanh) → goal ngắn hạn (nhanh) → belief (linh hoạt) → relationship (tích lũy) → habit (chậm) → personality (rất chậm) → core identity (gần như cố định).

| State | Max delta/event minh họa |
|---|---:|
| Emotion | 0.30 |
| Mood | 0.10 |
| Belief | 0.25 |
| Relationship | 0.02–0.15 thông thường; ngoại lệ theo bảng §12 |
| Habit strength | 0.02 |
| Personality trait | 0.001 |
| Core value | 0.001 hoặc khóa |
| Core identity | Không tự động đổi |

Lưu `development_evidence_count`, `development_history`. Không ghi đè Character Card gốc theo mỗi lượt; phân biệt thay đổi theo từng mối quan hệ và thay đổi tính cách chung.

---

# X. Vietnamese Expression Quantification

## 44. Character Voice Profile

| ID | Phạm vi | Ý nghĩa |
|---|---|---|
| `verbosity` | 0–1 | Nói nhiều |
| `formality` | 0–1 | Trang trọng |
| `politeness` | 0–1 | Lịch sự |
| `directness` | 0–1 | Thẳng thắn |
| `warmth` | 0–1 | Ấm áp |
| `humor` | 0–1 | Hài hước |
| `sarcasm` | 0–1 | Mỉa mai |
| `slang_usage` | 0–1 | Tiếng lóng |
| `profanity_usage` | 0–1 | Xu hướng dùng từ thô |
| `poeticness` | 0–1 | Văn hoa |
| `emotional_visibility` | 0–1 | Bộc lộ cảm xúc |
| `inner_monologue_frequency` | 0–1 | Độc thoại |
| `action_description_density` | 0–1 | Mô tả hành động |
| `figurative_language` | 0–1 | Ẩn dụ |
| `hesitation` | 0–1 | Ngập ngừng |
| `sentence_length_target` | Từ/câu gần đúng | Độ dài câu |
| `dialect` | Enum | Bắc / Trung / Nam / trung tính |
| `language` | BCP 47 | vi-VN |

Warmth, sarcasm, poeticness là hướng dẫn Gemma, không phải phép đo exact. Độ dài câu và tỷ lệ segment có thể đếm trực tiếp theo quy ước thống nhất.

## 45. Voice Comparison

| Trait | Alice | Bella | Celine |
|---|---:|---:|---:|
| verbosity | .80 | .35 | .90 |
| warmth | .95 | .30 | .65 |
| humor | .60 | .25 | .95 |
| directness | .45 | .95 | .75 |
| formality | .35 | .65 | .15 |
| poeticness | .50 | .25 | .35 |

Cùng intent `refuse_invitation` (ví dụ sáng tác, không phải inference):

- Alice: “Tớ xin lỗi nha, hôm nay chắc không được rồi. Hẹn cậu hôm khác nhé?”
- Bella: “Không được. Hôm nay tôi có việc riêng.”
- Celine: “Thôi, hôm nay tha cho em đi. Em còn cả đống việc chưa làm đây này!”

## 46. Output Composition

| Style | Speech | Action | Thought | Description |
|---|---:|---:|---:|---:|
| Chat | 75% | 15% | 5% | 5% |
| Balanced RP | 50% | 25% | 15% | 10% |
| Novel | 35% | 30% | 20% | 15% |

Tỷ lệ mục tiêu theo lượng nội dung hiển thị (chọn đơn vị token hoặc ký tự nhất quán). Description là nhóm báo cáo gồm expression/narration không thuộc action. Không ép mọi tin nhắn có đủ loại; thought vẫn private trong world dù được UI hiển thị.

## 47. Language Quality Metrics

| Metric | Phương pháp |
|---|---|
| `pronoun_accuracy` | Address Matrix + kiểm tra ngữ cảnh |
| `language_consistency` | Language detection |
| `voice_consistency` | Classifier / người đánh giá |
| `sentence_length` | Đếm theo quy ước tách từ/câu |
| `dialogue_ratio` | Token / ký tự theo segment |
| `thought_ratio` | Tương tự |
| `action_ratio` | Tương tự |
| `lexical_repetition` | N-gram similarity |
| `semantic_repetition` | Embedding similarity |
| `character_name_accuracy` | Entity matching |
| `unwanted_english_ratio` | Phát hiện trộn ngôn ngữ |
| `semantic_fidelity` | So với Execution Contract |
| `speech_act_accuracy` | Semantic classifier |
| `private_information_leakage` | ACL + kiểm tra nội dung |
| `agency_violation_rate` | Test Suite |

Pronoun accuracy tiếng Việt cần xét người nói, nghe, người được nhắc tới và ngữ cảnh. Regex không đủ. Giữ nguyên văn tiếng Việt và các tiểu từ (ạ, nha, nhé, mà, thôi...), dùng English enum/ID và metadata làm Semantic IR. DeepSeek system prompt English; Gemma system prompt tiếng Việt. Không dịch toàn bộ input, không thêm API call dịch ở runtime.

---

# XI. LLM, Context & Runtime Quantification

## 48. Model Configuration

| Parameter | Cognition | Expression |
|---|---|---|
| Role | Cognition | Expression |
| System prompt | English | Vietnamese |
| Original evidence | Vietnamese | Vietnamese |
| Output contract | Semantic JSON | Structured RP JSON |
| Temperature thử nghiệm | Theo profile; không gửi cho DeepSeek bật thinking | 0.8 nếu route hỗ trợ |
| Reasoning effort | Theo profile/route, không có mặc định chung | Thấp hoặc tắt nếu hỗ trợ |
| Creativity | Hạn chế | Cao |
| Input budget mục tiêu | 8.000 token | 4.000 token |
| Output budget ban đầu | 3.000 token | 2.000 token |
| Max calls / generation | 1 | 1 |
| Automatic extra LLM retry | 0 | 0 |

Model Adapter ánh xạ tham số theo capability của provider. Không giả định mọi provider hỗ trợ temperature trong thinking mode hoặc cách tính reasoning token giống nhau.

## 49. Context Budget

| Context component | DeepSeek | Gemma |
|---|---:|---:|
| System instructions | 1.200 | 700 |
| Character profiles | 1.200 | 800 |
| World & dynamic state | 1.500 | 300 |
| Memory & knowledge | 2.000 | 300 |
| Recent conversation | 1.400 | 600 |
| Current input / plan / style | 700 | 1.300 |
| **Tổng** | **8.000** | **4.000** |

Tổng input mục tiêu = 12.000 token / generation. Không phải context window tối đa; chưa tính output và reasoning. Cắt style examples, lore phụ, ký ức yếu, history cũ trước. Không cắt constraints, quyền nhận thức, bằng chứng bắt buộc hoặc Execution Contract. Nếu dữ liệu bắt buộc vượt ngân sách, báo lỗi hoặc tăng budget theo giới hạn model; không âm thầm bỏ.

## 50. Runtime Limits

| Parameter | Default V1 |
|---|---:|
| Main User count | 1 |
| Initial NPC count | 3 |
| NPC count kiến trúc | Dynamic |
| Max active NPC đề xuất | 5, cần benchmark |
| LLM calls / generation đầy đủ | 2 |
| LLM calls / expression retry | 1 |
| LLM calls / decision retry | 1 |
| LLM calls / full retry | 2 |
| LLM calls / branch switch | 0 |
| Max plan steps | 12 |
| Max micro-turns | 8 |
| Max rendered AI messages | 6 |
| Max retrieval rounds / generation | 2 lượt local |
| Max automatic LLM repair calls | 0 |
| Provider timeout | 60s/model, configurable |
| Snapshot checkpoint | Mỗi committed turn |
| Transaction retry | Local, có idempotency |
| RNG seed | Lưu theo generation |

Micro-turn có thể chứa nhiều plan step (ví dụ quay người rồi nói). Nếu phát hiện thiếu dữ liệu sau Call #1, post-retrieval phục vụ Decision Model, Gemma trong phạm vi contract, hoặc lượt sau; không gọi DeepSeek thêm để suy luận lại. Nếu model lỗi, refusal hoặc JSON sai, giữ state hợp lệ, fallback xác định trước hoặc abort; không tạo kết quả thiếu căn cứ, không gọi LLM thứ ba.

## 51. Retry & Branch Quantification

| Checkpoint | Dữ liệu |
|---|---|
| S0 | Pre-Turn State |
| S1 | Decision Base + Candidates + validated user events |
| S2 | Execution Plan + projected state |
| S3 | Committed State |

| Retry | Restore | DeepSeek | Decision | Gemma | LLM calls |
|---|---|---|---|---|---:|
| Full | S0 | Có | Có | Có | 2 |
| Decision | S1 | Không | Có | Có | 1 |
| Expression | S2 | Không | Không | Có | 1 |
| Switch branch | S3 tương ứng | Không | Không | Không | 0 |
| Edit User Input | S0 | Có | Có | Có | 2 |

Lưu `turn_id`, `generation_id`, `branch_id`, `parent_state_version`, `random_seed`, `prompt_version`, `schema_version`, `policy_version`, `model_id`, `context_hash`, `execution_plan_hash`, `api_call_count`.

Expression retry giữ hiệu ứng ngữ nghĩa đã xác định. Nếu câu chữ mới làm đổi ý nghĩa, reject hoặc chuyển loại retry. Mọi nhánh mới đều bắt đầu từ state gốc thích hợp, không lấy state sau response cũ làm đầu vào. S1/S2 chỉ là draft, không phải state committed. Chuyển branch phải đổi cả event history, ký ức, kiến thức, thời gian, trạng thái và question store tương ứng. Checkpoint cache chỉ tái sử dụng nếu phiên bản state, prompt, schema và policy tương thích.

```mermaid
flowchart TD
    S0["S0: Pre-turn State"] --> D["Context + DeepSeek / Call 1"]
    D --> S1["S1: Decision Base"]
    S1 --> E["World + Decision Engine"]
    E --> S2["S2: Execution Plan"]
    S2 --> G["Gemma / Call 2"]
    G --> V{"Validation"}
    V -->|Valid| S3["S3: Committed branch"]
    V -->|Invalid| F["Abort / local fallback"]
    S3 -. Full retry .-> S0
    S3 -. Decision retry .-> S1
    S3 -. Expression retry .-> S2
```

## 52. Performance Metrics

| Metric | Đơn vị |
|---|---|
| `input_tokens` | Token |
| `cached_input_tokens` | Token |
| `output_tokens` | Token |
| `reasoning_tokens` | Token nếu provider báo |
| `retrieval_latency` | ms |
| `deepseek_latency` | ms |
| `decision_latency` | ms |
| `gemma_latency` | ms |
| `validation_latency` | ms |
| `commit_latency` | ms |
| `time_to_first_token` | ms |
| `time_to_first_valid_message` | ms |
| `total_turn_latency` | ms |
| `generation_cost` | Tiền tệ |
| `api_call_count` | Integer |
| `failure_rate` | % |
| `cache_hit_rate` | % |
| `memory_growth_per_turn` | Bytes |
| `database_growth` | Bytes |
| `branch_count` | Integer |

Đo p50, p95, p99 bên cạnh trung bình.

### API Cost Calculator — ví dụ tĩnh

$$C_m=(T_{in}P_{in}+T_{out}P_{out})/10^6$$

T = token; P = USD/1 triệu token. C_generation = C_DeepSeek + C_Gemma.

| Model | Input token | Output token | Input USD/1M | Output USD/1M | Cost/generation |
|---|---:|---:|---:|---:|---:|
| DeepSeek | 8.000 | 3.000 | 0.10 | 0.30 | \$0.00170 |
| Gemma | 4.000 | 2.000 | 0.20 | 0.50 | \$0.00180 |
| Tổng | 12.000 | 5.000 | — | — | \$0.00350 |

1.000 generation đầy đủ = \$3.50 (DeepSeek \$1.70, Gemma \$1.80). Giá chỉ minh họa công thức, không phải giá provider hiện tại. Chưa tính retry, embedding, cached token pricing, reasoning riêng hoặc chi phí khởi tạo. Nếu provider tính output gồm reasoning, tránh tính trùng.

Với N lượt mới, F full retry, D decision retry, E expression retry:

- DeepSeek calls = N + F.
- Gemma calls = N + F + D + E.
- Total calls = 2(N + F) + D + E.

---

# XII. Quality Assurance & Engine Validation

## 53. Hard Invariants

| Invariant violation | Expected count |
|---|---:|
| NPC nhận private thought trái quyền qua dữ liệu context | 0 |
| Event commit hai lần | 0 |
| Entity ID không tồn tại | 0 |
| Vật phẩm tồn tại tại hai vị trí | 0 |
| Di chuyển qua đường không hợp lệ | 0 |
| Knowledge truy xuất sai branch | 0 |
| State delta ngoài quyền | 0 |
| Phản ứng trước nguyên nhân | 0 |
| Retry cộng dồn state cũ | 0 |
| Commit output vi phạm invariant có cấu trúc | 0 |
| LLM trực tiếp ghi DB | 0 |
| LLM calls vượt budget | 0 |

Hard code bảo đảm được invariant có cấu trúc. Lỗi ngữ nghĩa như NPC suy đoán hoặc nói ra suy nghĩ riêng của User vẫn cần semantic validation, không thể cam kết tuyệt đối bằng JSON Schema. Các model dùng chung request không có isolation tuyệt đối; cần ACL, lọc context, evidence ID, kiểm tra nội dung và trace.

## 54. LLM Regression Test Targets

| Metric | Target đề xuất |
|---|---:|
| Structured output pass rate | ≥99% |
| Entity ID accuracy | ≥99% |
| Semantic event classification | ≥98% |
| Speech / Thought separation | ≥99% |
| Pronoun accuracy | ≥98% |
| Location consistency | ≥99% |
| Memory factual accuracy | ≥95% |
| Intent preservation | ≥98% |
| Character consistency | ≥95% |
| Knowledge isolation | ≥99% |
| Agency preservation | ≥99% |
| Valid state commit (structured invariants) | 100% |
| Rollback integrity | 100% |
| API budget compliance | 100% |

Đây là mục tiêu nghiệm thu, chưa đạt benchmark. Định nghĩa ground truth, mẫu số, scoring rubric và cách xử lý ambiguous case. Dùng unit, integration, property-based test cho invariant; human annotation và/hoặc classifier đã kiểm chứng cho semantic metrics.

## 55. Test Scenario Coverage

| Nhóm | Số case ban đầu |
|---|---:|
| Semantic parsing | 100 |
| Thought leakage | 100 |
| Action modality | 100 |
| Spatial perception | 80 |
| Addressing tiếng Việt | 100 |
| Personality consistency | 100 |
| Agency & authority | 100 |
| Memory retrieval | 100 |
| False beliefs | 80 |
| Group speaker selection | 80 |
| State transitions | 100 |
| Retry & rollback | 100 |
| Sensitive context handling | 100 |
| Long-context simulation | 20 |
| Model failure handling | 50 |
| **Tổng** | **1.310** |

Session dài: 50, 100, 500, 1.000 lượt để phát hiện state drift, memory contamination, personality drift và context growth. Sensitive handling cần kiểm tra graceful failure, quyền hạn, state preservation, không dùng để vượt giới hạn model/provider.

## 56. A/B Testing

| Config | Mô tả |
|---|---|
| A | Gemma standalone |
| B | DeepSeek standalone |
| C | DeepSeek + Gemma |
| D | Dual LLM + Utility AI |
| E | Dual LLM + World State |
| F | Dual LLM + State + RAG |
| G | Full Harness |

Dùng cùng test set, scenario, seed khi khả thi, đo token, latency, cost, failure rate và chất lượng. Nếu module tăng độ phức tạp mà không cải thiện chất lượng, đơn giản hóa hoặc loại bỏ.

---

# XIII. Master Configuration V1

Bản YAML định hướng implementation cho `engine.config.yaml`. Không phải cấu hình chạy được trên framework có sẵn; cần ánh xạ model ID, enum, schema, resolver và capability của provider.

```yaml
engine:
  version: "1.0"
  architecture: modular_monolith
  primary_language: vi-VN
  semantic_ir_language: en
  simulation_mode: strict
  state_authority: engine

models:
  cognition:
    model: z-ai/glm-5.3-flash  # ứng viên chạy benchmark đầu tiên, không phải mặc định production
    system_language: en
    evidence_language: vi-VN
    input_token_budget: 8000
    output_token_budget: 3000
    # Sampling, reasoning và output mode đến từ ModelProfile của route đã xác minh.

  expression:
    model: gemma-4-31b-it  # tùy chọn: gemma-4-26b-a4b-it
    system_language: vi-VN
    output_language: vi-VN
    temperature: 0.8
    input_token_budget: 4000
    output_token_budget: 2000
    output_format: structured_json

runtime:
  max_llm_calls_per_generation: 2
  max_automatic_llm_retries: 0
  max_active_characters: 5
  max_candidates_per_character: 8
  max_plan_steps: 12
  max_micro_turns: 8
  max_ai_messages: 6
  max_conditional_depth: 2
  provider_timeout_seconds: 60
  seeded_randomness: true

input:
  structured_segments: true
  syntax_parser: true
  semantic_parser: true
  preserve_original_text: true
  preserve_event_order: true
  uncertain_segment_policy: withhold
  private_thought_filter: true
  authority_validation: true

world:
  spatial_mode: room_and_zone
  location_graph: true
  dynamic_entity_creation: conditional
  time_mode: simulated
  simultaneous_action_support: true
  action_resolution: true
  activity_scheduler: true

perception:
  knowledge_acl: mandatory
  attention_enabled: true
  partial_perception_enabled: true
  thresholds:
    detected: 0.15
    partial: 0.35
    clear: 0.65

emotion:
  minimum: 0.0
  maximum: 1.0
  decay_enabled: true
  default_half_life_minutes: 30
  ordinary_event_delta_limit: 0.30

relationships:
  directional: true
  address_matrix_enabled: true
  explicit_boundary_enforcement: true
  state_update_requires_evidence: true
  ordinary_trust_gain_limit: 0.03
  ordinary_trust_loss_limit: 0.15

memory:
  retrieval_type: hybrid
  embedding_language: multilingual
  candidate_top_k: 20
  final_top_k_per_character: 5
  min_relevance: 0.45
  deduplication: true
  branch_filtering: true
  knowledge_filtering: true
  decay_enabled: true
  preserve_original_events: true
  retrieval_weights:
    semantic_similarity: 0.35
    question_match: 0.20
    importance: 0.15
    emotional_intensity: 0.10
    recency: 0.10
    recall_strength: 0.05
    goal_relevance: 0.05

questions:
  question_bank_enabled: true
  open_question_store: true
  bilingual_templates: true
  max_queries_per_turn: 12
  max_local_retrieval_rounds: 2
  max_questions_per_memory_per_language: 5

beliefs:
  provenance_required: true
  distinguish_claims_from_truth: true
  contradictory_evidence_supported: true
  default_update_rate: 0.20
  ordinary_event_delta_limit: 0.25

decision:
  algorithm: utility_ai
  hard_constraints_first: true
  min_utility: 0.40
  decision_temperature: 0.05
  max_utility_gap_for_sampling: 0.15
  fallback_action: observe
  weights:
    goal_alignment: 0.20
    personality_value_alignment: 0.20
    emotional_alignment: 0.10
    need_satisfaction: 0.10
    social_benefit: 0.10
    information_gain: 0.05
    habit_alignment: 0.05
    cost_avoidance: 0.10
    risk_avoidance: 0.05
    repetition_avoidance: 0.05

conversation:
  speaker_threshold: 0.50
  max_consecutive_messages_per_npc: 2
  fairness_window_turns: 10
  max_interruptions_per_turn: 1
  pending_question_tracking: true
  topic_tracking: true
  stop_for_user_decisions: true

narrative:
  enabled: true
  plot_tracking: true
  pacing_control: true
  character_agency_override: false

expression:
  default_style: balanced
  segment_types:
    - speech
    - action
    - thought
    - expression
    - narration
  composition_target:
    speech: 0.50
    action: 0.25
    thought: 0.15
    description: 0.10
  enforce_address_matrix: true
  enforce_execution_contract: true
  allow_unplanned_state_mutation: false

validation:
  schema_validation: true
  authority_validation: true
  state_validation: true
  causality_validation: true
  evidence_validation: true
  knowledge_leakage_check: true
  semantic_validation: best_effort
  invalid_output_policy: abort_or_local_fallback

persistence:
  event_store: true
  state_versioning: true
  transaction_commit: atomic
  optimistic_version_check: true
  idempotency: true
  snapshots: every_turn
  branch_isolation: true

retry:
  default_mode: full
  expression_retry: enabled
  decision_retry: enabled
  full_retry: enabled
  branch_switch: enabled
  reuse_valid_checkpoints: true

observability:
  context_inspector: true
  decision_trace: true
  token_metrics: true
  latency_metrics: true
  state_diff_logging: true
  prompt_versioning: true
  private_trace_access_control: true
```

---

# XIV. Tổng hợp hệ thống định lượng

## 57. Bản đồ toàn bộ State

| Lớp nhân vật | State / dữ liệu |
|---|---|
| Identity | Personality, Core Values, Skills, Preferences |
| Body | Physical State, Needs, Posture, Inventory |
| Psychology | Emotion, Mood, Goals, Motivation |
| Social | Relationships, Addressing, Boundaries, Commitments |
| Cognition | Knowledge, Beliefs, Memory, Open Questions |
| Perception | Sensory State, Attention, Visibility, Awareness |

```mermaid
flowchart TD
    A["Character Cards + User Persona + Scenario + Lore"] --> WC["World Compiler"]
    WC --> DB[("Versioned World State + Graphs + Memory")]
    UI["User Input: vi-VN"] --> S0["S0: Snapshot + Branch + API Budget"]
    S0 --> P["Syntax Parser + Authority + Private Filter"]
    P --> R["Question Engine + Local RAG + ACL + Context Budget"]
    DB --> R
    R --> D["DeepSeek: Call 1 / English instructions + Vietnamese evidence"]
    D --> F["Semantic Firewall + Evidence Validation"]
    F --> S1["S1: Decision Base"]
    S1 --> U["Local World Simulation + Utility AI + Social Arbiter"]
    DB --> U
    U --> S2["S2: Execution Contract + Address Matrix"]
    S2 --> G["Gemma: Call 2 / Vietnamese Expression"]
    G --> V{"Output Validator + Micro-turn Replay"}
    V -->|Invalid| AB["Abort or local fallback"]
    V -->|Valid| C["Atomic Commit + State Reducer + Event Store"]
    C --> DB
    C --> OUT["Roleplay UI + S3 committed branch"]
    OUT -. Next turn .-> S0
```

DeepSeek: appraisal scores, semantic intents, candidate actions, evidence references. Local Decision: hard constraints, utility, action outcome, speaker priority, simulation, conditional planning. Gemma: voice, addressing, Semantic IR, execution contract. Validation + Reducer: events → deltas → atomic commit. Event Bus cập nhật state theo thứ tự micro-turn; chỉ ghi memory từ event hợp lệ đã commit. Model không trực tiếp ghi database.

Cross-cutting infrastructure: kernel, lifecycle hooks, plugin registry, model adapters, prompt registry, policy engine, transactions, branch manager, trace recorder và test framework.

## 58. Sản xuất sẵn và tính runtime

| World Compiler — trước runtime | Runtime |
|---|---|
| Personality Profiles | Emotion Delta |
| Core Values | Needs Decay |
| Decision Weights | Utility Score |
| Initial Relationships | Relationship Delta |
| Address Matrix | Address Resolution |
| Location Graph | Occupancy & Pathfinding |
| Action Registry | Action Outcome |
| Question Bank | Triggered Questions |
| Knowledge Database | Knowledge Transfer |
| Initial Beliefs | Belief Update |
| Voice Profile | Expression Context |
| Character Skills | Skill Resolution |
| Daily Schedules | Activity Progress |
| World Rules | Constraint Validation |
| Boundary Definitions | Permission Resolution |
| Memory Index (initial) | Retrieval Ranking / index updates |
| Plot Seeds | Plot Progress |
| Initial Inventory | Inventory Changes |

Data-driven architecture: thuật toán tổng quát trong code; quy tắc, trọng số, định nghĩa action trong config; dữ liệu động trong DB; prompt hướng dẫn nhiệm vụ; context builder chỉ nạp dữ liệu cần thiết. Compiler có thể lazy-generate entity mới với validation; lưu entity đã xác nhận để không sáng tạo lại mỗi lần.

## 59. Những gì không nên định lượng hoàn toàn

| Thành phần | Phương pháp |
|---|---|
| Ý nghĩa ẩn dụ | DeepSeek |
| Sự chân thành lời nói | DeepSeek + evidence |
| Hàm ý tiếng Việt | Semantic analysis |
| Động cơ phức tạp | DeepSeek |
| Mâu thuẫn nội tâm | DeepSeek |
| Tình cảm chưa xác định | Belief + uncertainty |
| Văn phong cá nhân | Gemma |
| Sự tự nhiên lời thoại | Gemma + đánh giá |
| Sáng tạo tình tiết | LLM + Narrative Policy |
| Giá trị đạo đức theo tình huống | Character Values + Cognitive Model |

Không suy ra hành vi bắt buộc từ một scalar duy nhất (ví dụ `love = 0.95`). Chỉ số là thành phần quyết định, không phải bản thân quyết định.

---

# XV. Bộ định lượng tối thiểu nên triển khai

Không cần triển khai toàn bộ ngay lập tức. Baseline prototype:

| Nhóm | Phạm vi tối thiểu |
|---|---|
| Personality (10) | autonomy, empathy, curiosity, agreeableness, extraversion, impulsivity, patience, assertiveness, playfulness, talkativeness |
| Emotion (10) | joy, sadness, anger, fear, anxiety, embarrassment, disappointment, concern, excitement, frustration |
| Relationship (8/cạnh) | affinity, trust, respect, familiarity, attachment, comfort, resentment, tension |
| Needs (6) | hunger, thirst, fatigue, social, privacy, entertainment |
| Cognition (4 stores) | Knowledge, Beliefs, Memory, Open Questions |
| Decision (10 weights) | Utility AI, hard constraints, candidate selection |
| World (6 systems) | Locations, Objects, Inventory, Activities, Time, Perception |
| Expression (10 traits, chọn từ §44) | Voice Profile, Address Matrix, Semantic Segments |

Ưu tiên các invariant về Semantic Events, Authority, World State, Action Resolution, ACL, Transaction và Retry trước khi mở rộng các scalar tâm lý. Với 1 User + 3 NPC, số học, graph traversal và utility scoring thường nhẹ hơn inference LLM; embedding, RAG và local semantic classifiers vẫn cần benchmark riêng.

## Kết luận

| Lớp | Câu hỏi |
|---|---|
| REALITY | Điều gì đang thực sự tồn tại? |
| PERCEPTION | Nhân vật nhận thức được những gì? |
| COGNITION | Nhân vật hiểu chúng như thế nào? |
| MOTIVATION | Nhân vật muốn đạt điều gì? |
| DECISION | Nhân vật chọn hành vi nào? |
| EXPRESSION | Nhân vật thể hiện hành vi đó ra sao? |
| PERSISTENCE | Thế giới đã thay đổi và ghi nhớ điều gì? |

Bản đặc tả là nền tảng để phát triển database schema, JSON Schema, configuration, State Reducer, Decision Model và system prompts. Nó không phải implementation đã benchmark. Các điểm cần kiểm chứng: khả năng DeepSeek hiểu hàm ý tiếng Việt, fidelity của Gemma, isolation trong shared context, retrieval timing trong ngân sách 2 calls, calibration các trọng số và ngưỡng.

**Định lượng trạng thái, không định lượng cứng nhắc con người.** Engine giữ thực tại; DeepSeek hiểu và đề xuất; Decision Model lựa chọn; Gemma diễn xuất để người chơi cảm nhận được một nhân vật sống động, không chỉ là tập hợp thanh chỉ số.
