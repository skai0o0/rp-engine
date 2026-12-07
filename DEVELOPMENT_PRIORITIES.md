# Ưu tiên phát triển RP Lab

Sửa quyền nhận thức trước. Sau đó kiểm chứng một vòng chơi có NPC tự khởi phát trên world nhỏ và khóa hợp đồng Decision Model trước khi dùng model để điều khiển hành vi. Dùng các ca hiện có và script tạm khi cần. [Báo cáo audit](PRODUCT_INTENT_AUDIT.md) · [Sai lệch ưu tiên](SPEC_DEVIATIONS.md)

## Mốc phát triển sau phép thử B

- **D03 · Perception Isolation.** Technical Lead duyệt dùng cùng quy tắc nghe cho lời NPC trong phòng, Engine triển khai và QA viết hồi quy tích hợp độc lập. Trên HEAD cũ, ca người nghe ngủ và bận thất bại ở audience, ca thức đạt. Bản sửa qua cả bốn ca D03, gồm kiểm tra phiên bản sau commit, ký ức và nhánh retry. Toàn bộ backend suite đạt 199 test và 8 subtest bằng mock và embedding cục bộ. Expression retry của kế hoạch cũ không còn hợp lệ dừng trước writer; Decision hoặc Full retry dựng lại kế hoạch. Bản sửa có phạm vi xác định người chứng kiến trong engine. Cách ly dữ liệu nhiều actor trong một lần inference vẫn thuộc D06. [Engine](rp_engine/world.py#L208) · [Retry](rp_engine/service.py#L942) · [Hồi quy](tests/test_round1_kernel.py#L189)
- **D02 · Character Autonomy, kiến trúc đã duyệt.** Dynamic Action Queue chạy giữa S1 và S2. Sau từng micro-turn, đánh giá lại working state, perception, knowledge, belief và tính hợp lệ của ứng viên. Một NPC có thể hành động nhiều lần trong cùng generation. Tám micro-turn là mặc định đề xuất cho MVP và có thể cấu hình. [Nhịp hoạt động và ngân sách](PRODUCT_INTENT.md#nhịp-hoạt-động-và-ngân-sách) · [Đề xuất tích hợp](#đề-xuất-action-queue-và-decision-model)
- **D01 · Decision Model, phạm vi offline đã duyệt.** Interface ba primitive thuộc engine. Jev và Clef-flash là hai ứng viên được duyệt nghiên cứu. Model mặc định, inference có tính phí và rollout cần phê duyệt riêng. [Hợp đồng sản phẩm](PRODUCT_INTENT.md#primitive-của-decision-model) · [Phạm vi thử live](#phạm-vi-thử-live-chờ-duyệt)

## Đề xuất Action Queue và Decision Model

### Kiến trúc hiện có

| Khu vực | Đặc tả và thực tế |
| --- | --- |
| Action Queue và nhân quả | Đặc tả mô tả DES Task Queue, cascade khi nguyên nhân thất bại và ordered micro-turns. Runtime có scheduler hoạt động nền, đưa sự kiện người chơi vào projection và sắp xếp các NPC được chọn theo prerequisite. `_select` hiện từ chối hai ứng viên của cùng một NPC và prerequisite gắn với candidate của actor trong cùng lô. Chưa có vòng lặp lấy event đã thực thi làm nguồn cho ứng viên phản ứng kế tiếp. [Lifecycle](docs/02-ARCHITECTURE-AND-LIFECYCLE.md#chặng-04--local-world--decision-engine-simulation-decision) · [Scheduler](rp_engine/living.py#L148) · [Selection](rp_engine/world.py#L1208) |
| Social Arbiter | Đặc tả giao quyền giữ lượt nói, công bằng và trì hoãn, trong phạm vi Agency. Code nhận tập đã chọn, dùng Utility AI chấm admission, ngưỡng bystander và cooldown, rồi áp dynamic delta trong cùng lượt arbitration. Giới hạn người nói có ngoại lệ preset hoặc prerequisite, nên chưa thể dùng thay giới hạn total steps. [Arbiter](rp_engine/decision.py#L459) |
| Turn Lifecycle | Giữ S0/S1/S2/S3, hai điểm gọi model và commit nguyên tử. Hiện user actions được dự phóng trước Cognition, NPC simulation lập plan ở S2, event lời NPC dùng đồng hồ cuối lượt, rồi reducer belief/memory chạy sau Expression. `EventBus` kiểm tra thời gian và một tham chiếu `caused_by` nội batch. Đây là nền tảng commit, chưa tạo được state trung gian cho phản ứng NPC–NPC. [Generation](rp_engine/service.py#L799) · [Commit](rp_engine/service.py#L1094) · [EventBus](rp_engine/lifecycle.py#L48) · [Store](rp_engine/store.py#L639) |
| Execution Contract | Đặc tả có `ordered_micro_turns` và `stopping_conditions`. Wire runtime dùng `steps` và kiểm tra một kết quả thoại theo step/speaker có thứ tự. Cần mở đường cho action, outcome, witnesses, thời gian và quan hệ nguyên nhân trong cùng plan. [Schema đặc tả](docs/03-DATA-MODELS-AND-SCHEMAS.md#25-hợp-đồng-hai-llm--decision-engine-cognition-decision-expression) · [Render batch](rp_engine/service.py#L511) |

### Vòng thực thi đề xuất

```mermaid
flowchart LR
  U[Input hoặc checkpoint] --> C[Cognition và S1]
  C --> Q[Action Queue]
  Q --> A[Kiểm tra và thực thi một micro-turn]
  A --> W[Working state, events và nhận thức mới]
  W -->|Phản ứng đủ quyền| Q
  Q -->|Điều kiện dừng| S[Ordered Execution Contract và S2]
  S --> E[Expression một lần khi cần]
  E --> V[Validation toàn generation]
  V -->|Đạt| P[Commit S3 nguyên tử]
```

1. **S1 và nguồn ứng viên.** Giữ projection input trong MVP để hạn chế thay đổi hành vi hiện tại. Engine tạo cơ hội từ mục tiêu, nhu cầu, thời gian đến hạn hoặc signal vật lý, kể cả khi input chỉ là `wait`. Cognition có thể gọi một lần để đề xuất nhiều action, hoặc quy tắc phản ứng theo kiểu event, điều kiện và actor. Điều kiện chỉ trỏ vào action registry và event được phép. Một event tương lai chỉ là trigger tiềm năng cho tới khi thực thi, quan sát và cấp ID. Ứng viên nền có đủ dữ liệu kiểu hóa có thể chạy cục bộ.
2. **Chọn một micro-turn mỗi vòng queue.** Gắn ID, actor, target, parameters, nguồn, preconditions và liên kết nguyên nhân cho mỗi candidate. Từ working state hiện tại, engine dựng tập hợp hợp lệ và kiểm tra quyền của actor. Có thể gọi Decision Model khi cần đánh giá mềm. Social Arbiter cân bằng thứ tự, cooldown, ưu tiên và quyền giữ lượt nói; nó có thể hoãn hoặc bỏ cơ hội theo policy. Kiểm tra lại vị trí, điều kiện, khả năng tiếp nhận, evidence và target ngay trước thực thi, kể cả khi quyết định đã có sẵn từ một batch. Thứ tự giữa các bước hợp lệ có tie-break ổn định để replay.
3. **Giảm state ngay sau bước.** Action resolver cập nhật state nháp và ghi event có actor, hành động, kết quả, thời gian, thứ tự, vị trí, witnesses và causal ID. World Tick tiến theo thời lượng mô phỏng hợp lệ và xử lý lịch đến hạn; nhiều bước có thể cùng thời điểm với thứ tự rõ ràng. Tính nhận thức trên state lúc event xảy ra, cập nhật tri thức hoặc belief có provenance, rồi đánh giá các phản ứng mới từ NPC đủ quyền. Một prereq không đạt sẽ làm bước phụ thuộc mất hiệu lực, trừ khi rule đã khai báo phản ứng với chính kết quả thất bại. Sự kiện thất bại chỉ được ghi nếu thực sự có attempt quan sát được; ứng viên bị loại chỉ xuất hiện trong trace.
4. **Giới hạn generation.** Khởi điểm đề xuất `max_micro_turns=8` theo ngân hàng định lượng. Giới hạn riêng queue length, tổng dequeue/expansion kể cả bước bị loại, deadline và số request Decision Model. Dừng khi queue rỗng, hết chân trời mô phỏng, đạt cap hoặc lặp lại action/nguồn mà không có tiến triển liên quan. Cooldown và theo dõi phản ứng theo actor–event chặn ping-pong; hard cap vẫn có tác dụng nếu vòng lặp làm đổi state. Ghi stop reason. Khi dừng có kiểm soát, chỉ cho commit phần đã thực thi có thể đứng độc lập và đã qua toàn bộ validation; ứng viên còn lại không trở thành hậu quả. [Giới hạn định lượng](docs/07-QUANTITATIVE-BANK.md#37-decision-model-runtime-config)
5. **S2, Expression và S3.** Khóa toàn bộ ordered contract cùng state nháp, typed outcomes và phạm vi tri thức theo từng bước. Expression nhận thứ tự đầy đủ với dữ liệu tối thiểu được phép dùng; sự kiện kín có thể mang cấu trúc và quyền hiển thị mà không kèm chi tiết bí mật. Nội dung `say` có thể kích hoạt phản ứng trong cùng generation chỉ khi thông điệp kiểu hóa, nội dung fact/claim, quyền công bố và người nghe đã được engine xác định trong simulation. Câu chữ do Expression sinh cần thể hiện envelope này. Khi chưa kiểm chứng được sự tương đương về nghĩa, chỉ dùng ký ức hay diễn giải mới đó cho generation sau, hoặc render disclosure quan trọng từ dữ liệu engine. Validation kiểm tra prefix state, thứ tự, witnesses, authority và đầu ra đã khóa, rồi commit cả batch một lần qua Store. Checkpoint lỗi giữ nguyên S3 cũ. Expression Retry dùng S2 không thực thi lại queue; Decision Retry chạy lại từ S1; Full Retry từ S0. Replay có thể đối chiếu event/delta và kết quả quyết định đã ghi mà không hỏi model lại.

### Hợp đồng với model thực

Repo hiện cấu hình provider Cognition và Expression, chưa ghim một Decision Model. Đề xuất dùng **TypeSafe Jev `jev-1.14.0` qua API System One trực tiếp** làm model tham chiếu ban đầu, và **`@cf/cloudflare/clef-flash`** làm đối chứng endpoint tối ưu độ trễ. Chọn bằng phép thử trên snapshot tiếng Việt trước khi đưa vào queue thật. [Profile hiện tại](rp_engine/providers.py#L224) · [TypeSafe Models](https://docs.typesafe.ai/models) · [Cloudflare Clef-flash](https://developers.cloudflare.com/workers-ai/models/clef-flash/)

| Hạng mục | Jev 1.14 trực tiếp | Clef-flash trên Workers AI |
| --- | --- | --- |
| Output native | `noul` là số 0–1, không có `confidence` riêng. `choice` trả ID, phân phối và confidence. `score` trả vị trí có thể lẻ trên thang bắt đầu từ 0, phân phối ordinal và confidence. Giới hạn Jev là 255 phương án choice và 10 mức score theo tài liệu. [Primitive types](https://docs.typesafe.ai/introduction) · [Choice](https://docs.typesafe.ai/primitives/choice) · [Score](https://docs.typesafe.ai/primitives/score) | Cùng ba kiểu System One. Categorical có phân phối và confidence, ordinal có cả phân phối và index có trọng số. Payload gắn câu trả lời theo question ID. [Decision types](https://developers.cloudflare.com/workers-ai/concepts/decision-models/) |
| Batch và context | Nhiều câu hỏi dùng chung một `state`, tài liệu endpoint trực tiếp ghi 64k/request và 32k/question mặc định. Long-context opt-in lên 262k cho cả hai, nằm ngoài cấu hình thử ban đầu. [Model limits](https://docs.typesafe.ai/models) | Một `state` và 1–64 câu hỏi/request. Hosted window hiện là 24.576 token; tài liệu ghi text state có thể bị cắt khi vượt limit. Engine phải pack trước và giữ toàn bộ facts/constraints bắt buộc. [Hosted schema](https://developers.cloudflare.com/workers-ai/models/clef-flash/) |
| Latency | Cookbook Jev 1.14 đo trung bình 0,24 s cho 13 câu chung một state và 2,81 s khi cộng latency 13 request tuần tự, trên workload và hạ tầng của tác giả. [Cookbook](https://docs.typesafe.ai/cookbooks/parallel_questions#the-only-difference-cost-and-speed) | Benchmark lúc ra mắt do Cloudflare công bố median 38,8 ms / p95 122,4 ms. Đây là số nhà cung cấp trên cấu hình thử riêng. Hai con số khác workload, chưa dùng để ước lượng RP Lab. [Benchmark](https://developers.cloudflare.com/changelog/post/2026-10-01-clef-workers-ai/) |
| Giới hạn cần kiểm tra | Nhà cung cấp ghi nhận thiên lệch thứ tự Choice ở một số ca, ngữ nghĩa quá literal và suy giảm khi gửi nhiều context không liên quan. Không có số đo hội thoại tiếng Việt ở RP Lab, cũng chưa có kiểm định calibration tại đây. [Model jaggedness](https://docs.typesafe.ai/model-jaggedness) | Ngữ dụng tiếng Việt, ổn định theo thứ tự options và ảnh hưởng của truncation cần đo. Asynchronous Batch của Workers AI là cơ chế gửi job rồi lấy kết quả, tách khỏi batch câu hỏi đồng bộ dùng trên đường quyết định. Khả năng batch nhiều actor state đồng bộ chưa được xác nhận. [Batch API](https://developers.cloudflare.com/workers-ai/features/batch-api/) |

Interface dùng chung đề xuất là `evaluate(scoped_state, questions) → answers + provider metadata`. Lưu question ID, actor/snapshot revision trong provenance, model ID, raw native outputs, phép chuẩn hóa nếu có, usage và latency. Hard constraints áp dụng trước khi hỏi. Adapter xác thực kiểu, ID, full support của các mức/phương án, số hữu hạn và tổng xác suất trong dung sai; trường confidence giữ riêng và có thể vắng mặt. Utility/policy tiêu thụ output qua một bước quyết định tách biệt. Riêng `score`, giữ mức và phân phối nguyên gốc, cùng phép ánh xạ do engine chọn; chỉ dùng expected score theo trọng số khi ý nghĩa khoảng cách các mức đã được định nghĩa. Sampling của engine cần seed riêng và trace.

Chỉ batch các câu dùng đúng cùng snapshot nhận thức và ACL. Có thể gửi các request độc lập song song nếu quyết định đọc dữ liệu độc lập; chain reaction phụ thuộc event phải chờ working state mới. Mọi kết quả lấy trước đều cần so revision và kiểm tra lại preconditions. Dùng ngân sách latency riêng và đếm HTTP attempts gồm timeout, retry và lỗi. Khi thử model, lưu quyết định ở chế độ quan sát, chưa điều khiển state. Khi triển khai sau này, timeout có thể dẫn đến hoãn/không hành động theo policy. Utility hiện có, nếu được bật như fallback, ghi nguồn quyết định riêng và không sinh kết quả giả mang nhãn provider. Hai lần gọi generative text giữ nguyên; output token telemetry từ model chấm điểm chỉ là số liệu của Decision Model.

### Hai nhóm phép thử trước tích hợp

| Phép thử nhỏ | Cách thực hiện và bằng chứng |
| --- | --- |
| Native contract và latency | Mỗi provider gọi bằng dữ liệu giả lập. Gửi cùng snapshot với đủ ba primitive, đồng thời tách chúng thành ba request đối chứng. So field native, tập ID, phân phối, lặp lại cùng seed của **engine** khi cần kiểm chứng sampling, và đo thời gian HTTP cold/warm, p50/p95, kích thước context, số câu/request, lỗi và tổng thời gian trên đường nhân quả. Dùng các mức tải nhỏ, không coi p95 của ít mẫu là SLO. |
| Noul | Hai trạng thái giống nhau ngoài mức phù hợp với mục tiêu hoặc nhu cầu của actor, ví dụ đã có người giúp so với chỉ mình đang cần chuẩn bị phòng. Đo chiều thay đổi của `P(Yes)` so với nhãn đã duyệt. Ca cửa khóa được engine loại trước khi hỏi. |
| Choice | Tập phương án kiểu `wait`, `offer_help`, `carry_materials` sau mask. Đổi thứ tự option và kiểm tra full distribution theo ID, top choice và độ ổn định. Thay quyền nghe với NPC phản ứng và ghi payload đã lọc; state bên ngoài ACL giữ nguyên ảnh hưởng trên request của NPC đó. |
| Score | Rubric tiếng Việt ba mức `bình tĩnh → khó chịu → bực rõ` trên các đoạn có nhãn trước. Kiểm tra xu hướng ordinal, mode, phân phối và sai số theo mức. Một score nằm ở giữa do hai cực cùng có xác suất khác với model tập trung vào mức giữa. |
| Nhân quả, ACL và retry | Một `wait` duy nhất. A mở cửa và phát event, B đủ điều kiện tiếp nhận rồi mang tài liệu trong **cùng generation**. Đối chứng khi A thiếu quyền mở, B không chứng kiến hoặc mục tiêu B thay đổi. Chạy riêng ca hai NPC ping-pong có cap, ca Expression lỗi giữa chuỗi và ba chế độ retry. Oracle đọc events, working-state deltas, witnesses, stop reason và snapshot S3. Kiểm tra tối đa hai generative calls, Decision requests riêng, lỗi validation không để lại hậu quả. |

Khởi điểm đề xuất 12 snapshot ngắn, mỗi provider một batch cho mỗi snapshot, kèm một số lần tách batch hoặc đảo thứ tự. Nhãn phải có trước khi nhìn output. Đo paired movement, tỷ lệ chọn hợp lý và sai số ordinal để phát hiện nhanh sai lệch. Chỉ đánh giá hiệu chuẩn bằng dữ liệu giữ lại đủ lớn hơn, cùng Brier/log loss và reliability plots khi có nhãn phù hợp. Với chuỗi nhân quả, một test double có thể kiểm tra queue/rollback; bằng chứng chất lượng Decision Model lấy từ response native của model thật. Đợt phân tích chỉ đối chiếu source và tài liệu công khai, chưa đo live trên RP Lab. [Calibration](https://scikit-learn.org/stable/modules/calibration.html)

Triển khai queue và interface bằng provider offline trước để nghiệm thu causality, quyền nhận thức, rollback và đo telemetry. Bước nghiên cứu model thật sẽ dùng cùng hợp đồng trong một probe riêng sau khi Product Owner duyệt cấu hình và ngân sách. Việc chọn model và policy cho đường chạy mặc định dựa trên kết quả thực nghiệm.

### Phạm vi triển khai offline hiện tại

Lát cắt bật bằng cấu hình `ActionQueueConfig` tại `TurnService` hoặc `create_app`. Có thể tiêm `DecisionProvider` thử nghiệm vào cùng entry point. Queue tiếp nhận `wait` hoặc `look` theo seed policy mặc định, trong generation chưa có kế hoạch thoại legacy. Nó đọc mục tiêu đang hoạt động có action kiểu `open`, `take` hoặc `say`, rồi tạo phản ứng từ event đã xảy ra và được NPC chứng kiến. Một actor có thể trở lại hàng đợi ở revision sau. Các bước của lát cắt dùng thứ tự và đồng hồ mô phỏng hiện tại. Kích hoạt trong generation có thoại legacy, mô phỏng NPC ngoài phòng và ACC theo từng bước thoại mới thuộc phần mở rộng sau slice này. [Cấu hình queue](rp_engine/action_queue.py#L36) · [Decision Provider](rp_engine/decision_provider.py#L80) · [API factory](rp_engine/api.py#L116)

Action và speech đã commit đi vào Timeline theo thứ tự event, gồm speaker lặp. Adventure và Story dùng chung transcript hiện có. Rà soát frontend xác nhận đường hiển thị này dùng lại được; việc đối chiếu chính xác giờ/vị trí của các micro-turn lặp trong Replay/Inspector cần dùng event ID, nằm ngoài thay đổi giao diện lần này. [Batch rendering](rp_engine/service.py#L521) · [Workbench](web/components/workbench.tsx#L986)

Nghiệm thu offline đạt **218 test và 8 subtest**. Đối chứng độc lập qua HTTP với `look` xác nhận Alice mở cửa, Bella nói cho Alice một fact, rồi Alice nhắc lại fact chỉ vừa biết ở round thứ ba. Ba round Decision fixture được đếm riêng và transcript bám thứ tự event. Ca hồi quy cho phép chín bước thoại khi tăng cap và kiểm tra Expression Retry rồi Decision Retry sau khi mở lại SQLite. [Nghiệm thu giới hạn](tests/test_action_queue.py#L247) · [Nghiệm thu checkpoint](tests/test_action_queue.py#L387) · [Fixture Decision Provider](tests/test_decision_provider.py)

### Phạm vi pilot live đã duyệt

Product Owner đã duyệt Jev làm ứng viên chính và Clef-flash làm đối chứng trong ngân sách bên dưới. Pilot đã trả dữ liệu native từ cả hai model qua OpenRouter. Runner nằm ở `scripts/decision_pilot.py`, báo cáo và log ở `.runtime/decision-pilot/`. Quyết định chọn model mặc định và biểu diễn context cần dữ liệu bổ sung.

Sau pilot, Product Owner chọn Jev 1.14 làm mặc định thử nghiệm và giữ Clef-flash làm đối chứng. Queue ở cấu hình ứng dụng chuẩn nhận sự kiện thật của người chơi, cơ hội hội thoại đã qua kiểm tra, mục tiêu NPC và Living World Events. [Kế hoạch nghiệm thu live](LIVE_ACCEPTANCE_PLAN.md)

Pilot dùng **12 snapshot tiếng Việt tổng hợp đã gắn nhãn** và database tạm cho hai model `typesafe/jev-1.14` và `cloudflare/clef-flash` qua OpenRouter Decisions. Cognition và Expression dùng mock trong các trace generation của pilot. [OpenRouter Decisions](https://openrouter.ai/docs/guides/features/decisions)

| Phép thử đã duyệt về mặt thiết kế | Đối chứng và chỉ số |
| --- | --- |
| State sensitivity | Giữ actor, lời hỏi và phương án, đổi đúng một biến liên quan như mục tiêu đã hoàn thành hoặc thời gian sắp hết. Đo chiều thay đổi P(Yes), thứ hạng hoặc lựa chọn. Hard constraints được kiểm tra riêng trước request. |
| Personality sensitivity | Giữ tình huống và quyền, đổi trait giữa hai actor profile, như kiên nhẫn hoặc xu hướng chủ động. Nhãn của người chấm ghi hướng thay đổi mong đợi và ca nào nên bất biến. |
| Option permutation | Giữ option ID và nghĩa, đảo thứ tự. So sánh phân phối theo ID, top choice và độ lệch xác suất. |
| Vietnamese paraphrase consistency | Hai cách diễn đạt tiếng Việt mang cùng ý, gồm xưng hô và câu nói gián tiếp. So phân phối và quyết định với ngưỡng chênh lệch định trước. Giữ một cặp khác nghĩa làm đối chứng. |
| Irrelevant context robustness | Bổ sung chi tiết trang trí mà actor được phép thấy nhưng không liên quan, rồi so với bản ngắn. Dữ liệu vượt quyền bị loại ngay ở packet builder và không vào biến thể gửi model. |
| Ordinal monotonicity | Giữ rubric và tăng dần mức độ của một tín hiệu có nhãn. Theo dõi mode, expected rank và phân phối theo từng mức. Kiểm tra một trường hợp hai cực để phân biệt phân phối phân tán với mức giữa đồng nhất. |
| Multi-step decision consistency | So A mở cửa thành công với bị chặn. B chỉ được hỏi sau khi action A đã giảm vào working state và B có quyền chứng kiến. Theo dõi bước C chờ, kết thúc hoặc tiếp tục hợp lệ. Kiểm tra chain bị từ chối, abort và retry bằng engine offline riêng. |

**Ngân sách đã duyệt.** Mỗi model tối đa 40 attempts, mỗi request tối đa 2.500 input token và ba câu hỏi cùng actor/snapshot. Hạn mức 80 attempts, 200.000 input token và **0,02 USD**. Lịch dùng 30 batch tĩnh mỗi model và các chuỗi phụ thuộc, gồm đợt đo lại sau khi phát hiện giới hạn `choice` của Clef-flash. Runner giữ mọi attempt trong sổ, kể cả lỗi cục bộ và HTTP. [Giá Jev trên OpenRouter](https://openrouter.ai/typesafe/jev-1.14) · [Giá Clef-flash trên OpenRouter](https://openrouter.ai/cloudflare/clef-flash)

**Telemetry và kết luận.** Ghi latency client theo từng HTTP attempt, từng batch và generation từ claim tới kết quả cuối, cùng provider ID, input tokens, trạng thái, số câu và kích thước batch. Ghi số round phải chờ kết quả của round trước theo quan hệ nhân quả và thời gian trên đường phụ thuộc dài nhất; không suy ra số round từ số request hoặc số micro-turn. Báo p50/p95 có kèm số mẫu, tách model lạnh/lặp lại và ghi rõ phần Cognition/Expression dùng mock. Mười hai snapshot chỉ trả lời câu hỏi khả thi và phát hiện sai lệch rõ. Chưa đủ cho kết luận hiệu chuẩn, chọn ngưỡng production hoặc tổng quát chất lượng roleplay.

## 1. P0 · Sửa phạm vi chứng kiến lời nói NPC

- **Product Intent.** NPC chỉ ghi nhớ hoặc truyền thông tin mà họ tiếp nhận được.
- **Expected Behavior.** Cùng luật nghe và chú ý áp dụng tới lời người chơi và lời NPC, tại thời điểm phát ngôn. Lời nói thường không đến được NPC đang ngủ. Phòng, đường âm thanh, âm lượng và đối tượng quyết định người nghe.
- **Current Implementation.** `_perceive` lọc câu người chơi. `plan_turn` dựng audience câu NPC từ NPC hiện diện. Service dùng audience cho event và memory. Đối chứng mới có commit chứa ký ức Khánh đang ngủ. [Projection](rp_engine/world.py#L160) · [Audience](rp_engine/world.py#L1355) · [Bằng chứng](LIVE_PLAYTEST_REPORT.md)
- **Problem.** Một người nhận thông tin sai có thể dùng và truyền nó ở các lượt sau, kể cả khi riêng cảnh hiện tại chỉ cho thấy NPC khác đang ngủ.
- **Technical Constraints.** Dùng quyền theo từng semantic event, giữ thứ tự và version nhánh. Quy tắc có tác dụng đồng thời lên event, knowledge, belief và memory. Hai lần gọi text tối đa vẫn áp dụng.
- **Non-goals.** Tái thiết kế model, NLP hoặc browser. Sửa save lịch sử cần quyết định riêng nếu được đề xuất.
- **Acceptance Criteria.** Cùng input trên ba snapshot trong đối chứng cho audience đúng cả hai chiều. Đối chứng thêm đường nói thầm và đường truyền tin hợp lệ. Kiểm tra event, memory, belief và kết quả truy hồi ở lượt sau, cả trên nhánh retry. Ca nhiều người nghe hợp lệ vẫn qua.
- **Required Evidence.** Diff source, kết quả trước/sau trên session mới, bảng witnesses từ event và SQLite snapshot, truy hồi theo NPC và branch.
- **Regression Risks.** Cảnh nhắc trực tiếp, nghe liền phòng, NPC vừa bước vào cảnh, nghe lời từ chối, chuyển giao fact của Golden và retry từ checkpoint cũ.

## 2. P0 · Chốt và kiểm chứng hợp đồng Decision Model

- **Product Intent.** Hành vi xuất phát từ trạng thái riêng và quyền của NPC, với vai trò Decision Model đúng định hướng.
- **Expected Behavior.** Ba loại câu hỏi `noul`, `choice`, `score` có schema, ngữ nghĩa, đầu ra xác suất và cách engine dùng đã được Product Owner xác nhận. Có thể truy vết kết quả từ candidate hợp lệ tới action được chọn.
- **Current Implementation.** Cognition chọn một intent chính từ options; Social Arbiter chấm utility/admission; nhánh Decision Retry có Softmax. [Runtime](rp_engine/world.py#L1243) · [Arbiter](rp_engine/decision.py#L459)
- **Problem.** Xác suất riêng của Decision Model hiện vắng mặt. Có nguy cơ thêm model phía sau khi Cognition đã thu hẹp còn một lựa chọn có ý nghĩa.
- **Technical Constraints.** Ba primitive giữ nguyên ngữ nghĩa trong Product Intent. Kiểm chứng native outputs và giới hạn provider trước khi khóa schema adapter và policy dùng kết quả. Mask, lỗi/timeout, tái lập theo seed và telemetry thuộc engine. Generative text tối đa hai lần.
- **Non-goals.** Lựa chọn provider triển khai, huấn luyện quy mô lớn, chuyển cả engine sang kiến trúc mới hoặc đổi điều kiện cho phép chỉ để pass test.
- **Acceptance Criteria.** Sau khi hợp đồng được duyệt, một thử nghiệm trên đường generation bình thường chứng minh đúng schema và masking. Cùng input, NPC, seed và các điều kiện ngoài state được giữ cố định; khác biệt state liên quan có thể đổi hành vi. Trace có câu hỏi, xác suất, lựa chọn hợp lệ, lý do filter và số call từng loại.
- **Required Evidence.** Quyết định đã duyệt, mapping contract → call site, paired trace, ca lỗi giữ nguyên thực tại và kiểm tra retry.
- **Regression Risks.** Đảo quyền của Cognition, utility hoặc Expression, khác biệt ngoài chủ ý giữa generation và retry, tăng request ngoài budget.

## 3. P0 · Chứng minh một vòng NPC tự khởi phát

- **Product Intent.** Người chơi nhận ra thế giới tiếp tục hoạt động và NPC có thể tạo tình huống bằng động cơ riêng.
- **Expected Behavior.** Khi đợi hay tương tác với nhân vật khác, một NPC có goal/need phù hợp tự chọn hành động hợp lệ. Một NPC khác tiếp nhận sự kiện, cập nhật state và có thể hành động tiếp trong cùng generation, kể cả khi người chơi không hiện diện. Người chơi khám phá hệ quả bằng một đường nhận thức hợp lệ.
- **Current Implementation.** Lịch thay đổi vị trí và hoạt động. Goal được đóng theo fact/question; ứng viên của lượt lấy từ evidence hiện tại do người chơi tạo. Director mở cơ hội đặt trước. [DES](rp_engine/living.py#L148) · [Goals](rp_engine/living.py#L228) · [Scopes](rp_engine/world.py#L946)
- **Problem.** Sự kiện theo lịch mô phỏng bối cảnh, nhưng chưa tạo được vòng mục tiêu → lựa chọn → hành động → hậu quả giữa NPC.
- **Technical Constraints.** Action Queue chạy tuần tự, có cấu hình cap và stop conditions. Từng bước kiểm tra preconditions và cập nhật working state trước khi bước sau được xét. Ưu tiên một world nhỏ chưa có preset hành vi. Mỗi sự kiện có nguồn, thời gian, witnesses và delta hợp lệ. Giữ ngân sách text, commit một lần sau validation.
- **Non-goals.** Scheduler phân tán, tick theo giờ thực, hệ thống cốt truyện quy mô lớn, asset hoặc NPC bổ sung cho đủ số lượng.
- **Acceptance Criteria.** `wait` hoặc một câu nói bất kỳ với NPC thứ nhất có thể trùng lúc NPC thứ hai và thứ ba tạo một chuỗi có hậu quả. Đối chứng chỉ đổi goal hoặc vật cản làm thay đổi hành vi. Người chơi chỉ học được hệ quả khi có đường hợp lệ. Retry ở cùng mốc tránh ghi trùng và hai mode hiển thị cùng thực tại.
- **Required Evidence.** World setup, inputs, event ledger, trace, state diff và hai phiên đối chứng. Trình bản thu gọn không phụ thuộc giao diện với hành vi do runtime quyết định.
- **Regression Risks.** NPC nói thay người chơi, Director áp đặt quyết định, hoạt động nền làm sai time/ACL, tăng độ trễ hoặc chi phí.

## 4. P1 · Củng cố ý nghĩa lời NPC và bằng chứng theo trạng thái

- **Product Intent.** Roleplay tiếng Việt phản ánh đúng ý định, biết gì và trạng thái của nhân vật, đồng thời cho người chơi đọc được hậu quả.
- **Expected Behavior.** Lời kể chưa xác minh, fact có quyền chia sẻ, lời hứa và hành động đã thực hiện có dấu vết riêng. Một lời xin lỗi, câu mỉa hoặc câu đùa có thể đổi hành vi phù hợp khi state/quan hệ đổi. Xưng hô và ngữ dụng dựa vào quan hệ trong cảnh.
- **Current Implementation.** Writer dùng plan và bộ kiểm tra chữ. C2 nói sẽ lấy hợp đồng trong lượt chỉ có `npc_say`. C3 dùng memory canon, step có `facts: []`. RAG/L7/ACC đi qua đường context; post-appraisal xuất hiện sau arbitration. [Render](rp_engine/service.py#L432) · [Runtime C2–C3](LIVE_PLAYTEST_REPORT.md)
- **Problem.** Người chơi dễ hiểu sai trạng thái sau một câu thoại. Một mẫu câu hay chưa đo được thay đổi về hành vi, fidelity của cách diễn đạt mới hay hiệu quả của context.
- **Technical Constraints.** Product Owner chốt nghĩa của cam kết và quyền công bố ký ức trước khi đổi hợp đồng. Giữ Cognition, decision, Expression và commit độc lập. Bảo toàn phân biệt consent/evidence và bảo vệ private thought.
- **Non-goals.** Phủ hết từ lóng, thêm lượt repair generative, chấm điểm tự động hoặc thay bộ model chỉ theo một ví dụ.
- **Acceptance Criteria.** Ca hứa lấy vật cho thấy đúng pending/complete theo contract đã duyệt. Cùng nghĩa viết khác chữ vẫn bám quyền nói và quyền nghe. Đối chứng state và bật/tắt từng nguồn context có trace cho thấy tác động lên input, diễn giải hoặc hành vi, theo giả thuyết đã ghi. Bằng chứng tiếng Việt có ít nhất hai người chấm độc lập khi có lượt live được duyệt.
- **Required Evidence.** Transcript, context đã lọc, plan, disposition của các utterance, event/delta, đối chứng và phiếu chấm kèm bất đồng.
- **Regression Risks.** Chặn lời thoại tự nhiên quá mức, làm lộ memory qua request dùng chung, tự đồng nhất cảm xúc với đồng thuận, đổi xưng hô sai vai.

## 5. P1 · Nghiệm thu lại vòng chơi bằng model thật

- **Product Intent.** Trả lời câu hỏi người chơi có cảm thấy sống cùng các cá thể độc lập khi bỏ giao diện hay không.
- **Expected Behavior.** Người nghiệm thu chơi bộ ca mới bằng tiếng Việt, có đối chứng cùng input khác state, tương tác tự phát, ký ức qua nhiều lượt và nhánh có hậu quả khác nhau. Cảnh có transcript, trace và state khớp với nhau.
- **Current Implementation.** Pilot 0.7 có sáu lượt, hai world, hoạt động vận hành đạt trên mẫu; một phần có preset, chưa chấm mù, chưa có đối chứng live cùng input. [Pilot hiện có](LIVE_PLAYTEST_REPORT.md)
- **Problem.** Commit rate và chất lượng diễn đạt trong cảnh chuẩn bị sẵn không xác nhận world sống trong chơi tự do.
- **Technical Constraints.** Duyệt trước backend/model thử nghiệm, số lượt, ngân sách, retry và dữ liệu. Dùng API hoặc runner sẵn có, SQLite riêng. Ghi chi phí thiếu là chưa xác định và đếm riêng generative, decision, embedding/aux. Test offline trước khi dùng ngân sách.
- **Non-goals.** Dùng save thật, mở QA framework, tối ưu benchmark quy mô lớn, đánh bóng UI để đạt gate.
- **Acceptance Criteria.** Hoàn thành và công bố cả lượt thành công, lượt lỗi, lượt bị bỏ. Các yêu cầu P0 có bằng chứng hành vi; hai người chấm mù tiếng Việt độc lập; còn sai lệch thì mô tả nguyên nhân và phạm vi chặn nghiệm thu.
- **Required Evidence.** Commit, world setup, cấu hình và prompt version, transcript, trace, state snapshot/diff, provenance, chi phí/độ trễ/tình trạng rate limit, điểm từng người và kết quả retry/nhánh.
- **Regression Risks.** Dữ liệu test lọt vào preset, ẩn lỗi bằng mock, tính thiếu lượt lỗi hoặc chi phí, kết luận về chất lượng từ mẫu nhỏ.
