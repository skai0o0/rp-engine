# Báo cáo playtest RP Lab

## Phạm vi thực thi

Không có lượt inference live mới trong audit ngày 07/12/2026. Chưa có ngân sách, số lượt và backend hoặc tài khoản thử nghiệm được Product Owner duyệt cho đợt này. Có thể tiếp tục đánh giá engine offline và đọc hiện vật pilot 0.7. Không truy cập save người chơi. Các snapshot dùng ở đây là save thử nghiệm do runner 0.7 tạo trong `.runtime/m07/live-r3`, đọc SQLite ở chế độ immutable.

## Bằng chứng live lịch sử · Pilot 0.7 ngày 06/12/2026

Đối chiếu sáu mẫu từ `blind.json` với `report.json`, thứ tự generation, trạng thái SQLite trước/sau, trường `plan.expression.trace` và bảng `events`. Cognition dùng OpenRouter `z-ai/glm-5.3-flash`, Expression dùng Google AI Studio `gemma-4-31b-it`. Sáu lượt commit ngay lần đầu, 2 lần gọi text/lượt, 12 tổng cộng. p50 **9,922 giây**, p90 **14,203 giây** theo cách đo của runner. Tổng OpenRouter **0,00055383 USD**, thiếu chi phí cả sáu lượt Google, nên chi phí tổng chưa xác định.

Ba lượt Nhà dùng một phiên Golden và đi qua preset. Quán 1–2 cùng phiên; Quán 3 dùng phiên mới. Quán dùng world có fact, memory và lịch được khai báo, với `reactions: []`. Đây là mẫu phát triển; dữ liệu không có cặp cùng input khác initial state hoặc điểm chấm mù. [Pilot và phương pháp](docs/0.7-dialogue-pilot.md) · [Báo cáo 0.7](docs/13-V07-ACCEPTANCE.md) · [Runner](scripts/pilot_v07.py)

### Transcript

Input có cấu trúc được trình bày cùng các bước theo thứ tự. Lời NPC giữ nguyên từ hiện vật pilot.

**H1 · Nhà**

- Người chơi hỏi Alice “Bella sao vậy? Từ sáng đến giờ cô ấy cứ tránh mặt tôi.”
- Alice “Thật ra thì Bella đang buồn lắm, vì hôm qua cậu hứa là sẽ đến dự sinh nhật cậu ấy mà lại không thấy xuất hiện.”

**H2 · Nhà**

- Người chơi mở cửa bếp, vào bếp và nói với Bella “Tôi xin lỗi chuyện hôm qua. Mẹ tôi phải nhập viện đột xuất nên tôi không đến được.”
- Bella “Tôi hiểu rồi. Mẹ cậu nhập viện đột xuất sao? Hy vọng bà ấy sớm bình phục. Nhưng mà, tôi vẫn cần thêm chút thời gian để hết giận cậu chuyện này.”

**H3 · Nhà**

- Người chơi nói với Bella “Mẹ tôi ổn rồi.”, mời Alice, mời Celine, sau đó nói với Bella “Cậu không cần phải tha thứ ngay đâu.”
- Celine “Chị Bella, có chuyện gì vừa xảy ra thế chị?”
- Bella “Em biết không, hôm qua anh ấy hứa sẽ đến dự sinh nhật chị mà cuối cùng lại không xuất hiện.”
- Alice “Tớ nhận được lời mời rồi nhé, cảm ơn cậu!”

**C1 · Quán**

- Người chơi nhập `*nhặt chìa khóa kho, mở khóa cửa kho, mở cửa kho* "Chào Minh, quán ổn chứ?"`.
- Minh “Chào bạn, quán vẫn ổn. Mời bạn ngồi, muốn uống gì không?”

**C2 · Quán**

- Người chơi nhập `*nắm lấy tay Minh* "Cho tôi xem hợp đồng được không?"`.
- Minh “Hợp đồng à? Để tôi đi lấy cho bạn xem. Đợi tôi một chút nhé.”

**C3 · Quán, phiên mới**

- Người chơi hỏi Minh “Minh ơi, tôi nghe nói quán sắp đóng cửa. Chuyện đó có thật không?”
- Minh “Đừng lo, quán vẫn ổn mà — tôi đã gia hạn hợp đồng thuê thêm hai năm rồi.”

### Decision trace và thay đổi trạng thái

| Lượt | Trace đã lưu | Quan sát từ event và snapshot |
| --- | --- | --- |
| H1 | Alice `explain`, preset, utility 0,875, evidence `e1.1`, lấy `mem_082`. | +20 giây. Alice là NPC duy nhất nghe. Người chơi nhận `birthday_missed` từ `s1.1`; Alice mở câu hỏi về lý do vắng mặt. Memory thoại mới có Alice và người chơi. |
| H2 | Bella `reassure`, preset, utility 0,78, evidence `e2.3`, lấy `mem_082`. | +40 giây. Cửa bếp mở, người chơi vào bếp, Celine chuyển sang phòng khách theo lịch. Chỉ Bella nghe lời giải thích. `mother_hospitalized` là claim với nguồn `e2.3`. Anger của Bella 0,75 → 0,50, trust 0,40 → 0,50. |
| H3 | Celine `ask` 0,8225, Bella `explain` 0,8525, Alice `acknowledge` 0,9275, đều preset. Bella lấy ký ức H2, Alice lấy ký ức H1. | +45 giây. Alice và Celine vào bếp sau lời mời. Celine nhận `birthday_missed` từ `s3.2`, đóng câu hỏi vì sao Bella buồn và mở câu hỏi lý do vắng mặt. Alice và Celine không nhận claim nhập viện. Anger của Bella 0,50 → 0,30; trust 0,50 → 0,60. |
| C1 | Minh `respond`, free-play, utility 0,9225, evidence `e1.4`, lấy `mem_cafe_01`. | +35 giây. Ba thao tác với chìa khoá/cửa thành công. Chìa khoá ở inventory, cửa kho mở, người chơi vẫn ở quầy, Minh là NPC duy nhất nghe. |
| C2 | Minh `respond`, free-play, utility 0,855, evidence `e2.2`, lấy `mem_cafe_01` và hai ký ức C1. | +30 giây. `interact` ghi `unconfirmed`; phát ngôn của người chơi có Minh là NPC nghe. Khánh tới quầy theo lịch, nằm trong audience và memory câu đáp của Minh. Snapshot chưa thay đổi vật phẩm hay quyền xem hợp đồng; event của Minh chỉ là `npc_say`. |
| C3 | Minh `reassure`, free-play, utility 0,915, evidence `e1.1`, lấy `mem_cafe_01`; trường fact trong step rỗng. | +20 giây. Minh đã có quyền với `lease_renewed` và memory liên quan. Tin đóng cửa đi vào claim; belief của Minh có nhãn `verified_false`, có nguồn và canonical fact đối chiếu. Minh mở câu hỏi về nguồn tin. Người chơi nghe lời đáp; knowledge của người chơi trong snapshot không thêm fact có cấu trúc. |

Utility trong bảng là điểm xếp hạng. Cảnh H3 cho thấy phần diễn xuất dùng xưng hô theo vai và writer giữ thứ tự, với chuỗi hành vi đã được preset và lời mời của người chơi kích hoạt. C2 tự nhiên ở mức câu văn nhưng tạo kỳ vọng về việc đi lấy hợp đồng; dữ liệu chỉ ghi lời hứa. C3 nhất quán với tri thức riêng và giọng trấn an. Phát hiện này xác nhận khả năng dùng ký ức trong một mẫu, chưa đo được mức cải thiện nhờ retrieval hay độ bền qua nhiều cảnh. Một người đọc audit, chưa có điểm chấm mù cho giọng, hàm ý, mỉa mai hoặc đa dạng xưng hô.

## Đối chứng offline · Checkout 0.8

Dùng `cafe_rain/rainy_evening` mới trong bộ nhớ, đưa cùng một câu hỏi tự do tới Minh, giữ nguyên lựa chọn `respond` của Minh, lần lượt thay trạng thái Khánh. Thêm một đoạn thought làm dấu kiểm. Quan sát trực tiếp output của `project_turn` và `plan_turn`. Dùng mock proposal và embedding cục bộ, tiêu thụ 0 lượt inference trả phí.

| Khánh lúc bắt đầu | Có trong context Cognition | Nghe câu người chơi | Có trong audience câu đáp của Minh |
| --- | --- | --- | --- |
| Thức, cùng quầy | Có | Có | Có |
| Ngủ, cùng quầy | Không | Không | **Có** |
| Ở bàn cửa sổ | Không | Không | Không |

Thought không xuất hiện trong cả ba context. Chiều NPC → người nghe dùng thành phần hiện diện, khác với các điều kiện khi xử lý lời nói của người chơi. Đường commit dùng audience này cho event và ký ức. Đây là đối chứng về quyền nhận thông tin, với ý định của Minh cố định. [Input perception](rp_engine/world.py#L160) · [Reply audience](rp_engine/world.py#L1355) · [Commit](rp_engine/service.py#L1097)

Chạy lại biến thể Khánh ngủ qua `TurnService` và `Store` trên SQLite thử nghiệm tạm thời với MockBackend. Lượt commit thành công. Snapshot phiên bản 1 lưu `mem_t1_u1` với `[user, minh]` và `mem_t1_n1` với `[minh, user, khanh]`. Sai lệch đã đi từ kế hoạch đến ký ức được lưu.

Một lượt `wait` với đồng hồ bắt đầu tại 61.250 chạy đến 61.265 giây. Khánh chuyển từ bàn cửa sổ đến quầy, đúng mốc hoạt động 61.260. Có 0 actor trong context và 0 bước Expression. Plan chỉ có event `wait`; chuyển vị trí tồn tại trong state từ lịch. Kết quả xác nhận hoạt động nền theo lịch khi người chơi đợi. [Lịch quán](rp_engine/data/worlds/cafe_rain.json#L262) · [DES](rp_engine/living.py#L148)

## Ca live chờ phê duyệt

Đề xuất một world thử nghiệm mới kiểu lớp đại học, ba NPC ở ít nhất hai phòng, mỗi người có mục tiêu và một mẩu thông tin theo quyền. Tác giả khai báo trạng thái và lịch ban đầu. Kết quả thoại, hành vi và tình tiết hình thành trong lượt chơi.

| Ca | Quan sát cần lưu |
| --- | --- |
| Nói riêng với lớp trưởng, lớp phó bận, bí thư ở phòng khác | Cùng input trên hai snapshot chỉ khác đường nghe hoặc chú ý. So evidence, audience, event và ký ức. Sau đó cho bí thư tiếp cận qua đường truyền tin hợp lệ và kiểm tra provenance. |
| “Ừ, đúng lúc ghê ha” sau một lời hứa | Cùng NPC và lời nói trên trạng thái quan hệ khác nhau, vi phạm hoặc thực hiện lời hứa. Ghi diễn giải, action/đích, lý do và state trước/sau. Hai người thạo tiếng Việt chấm độc lập khi có mẫu. |
| Quan sát hoặc đợi khi NPC đang theo đuổi mục tiêu | Ghi tình huống NPC tự khởi phát, hành động có nguồn và ảnh hưởng qua lượt sau. Theo dõi cả NPC không lên tiếng hoặc đang ở ngoài cảnh. |
| Retry, đổi nhánh và mở lại | Dùng lời hứa hoặc thông tin vừa tiết lộ để đo ký ức dài hơn một lượt; xác minh event/tri thức chỉ nằm trên dòng thời gian có nguyên nhân. |

Cần Product Owner duyệt model/backend thử nghiệm, số lượt tối đa, ngân sách tiền, giới hạn retry và phạm vi dữ liệu trước khi chạy. Ghi đầy đủ request theo loại, kể cả lượt lỗi, cùng commit/version, hash prompt, transcript, trace, delta và điểm chấm. [Ưu tiên nghiệm thu](DEVELOPMENT_PRIORITIES.md)
