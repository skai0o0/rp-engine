# Nghiệm thu hành vi · Stabilization

Baseline `1288ff5`. Các ca dưới đây dùng `TurnService`, `Store`, SQLite mới trong thư mục tạm và backend offline. Decision Provider là fixture trả xác suất định trước. Retrieval dùng chế độ cục bộ. Workbench đang phục vụ người chơi, save thật và inference live nằm ngoài lần kiểm tra này.

## Bất biến và bằng chứng

| Bất biến | Test | Bằng chứng quan sát |
| --- | --- | --- |
| Chỉ thay phân phối categorical có thể đổi action đã commit | [`test_only_categorical_distribution_changes_the_committed_action`](../tests/test_stabilization_behavior.py) | Hai request giống nhau với hai action hợp lệ. Đổi xác suất và kiểm tra event, cửa, vị trí chìa khóa và inventory. Trace ghi `decision_probability` và không dùng fallback. |
| Ordinal có trace và policy thực thi dùng đúng primitive | [`test_ordinal_value_is_traced_and_noul_remains_the_gate`](../tests/test_stabilization_behavior.py) | Trong cấu hình queue có hỏi `score`, thay ordinal 0 thành 2 giữ cùng action. Giảm xác suất Yes từ 0,9 xuống 0,2 giữ cửa đóng. Queue tổng quát hiện chỉ gửi `noul` và `choice` khi có nhiều lựa chọn. |
| Thay đúng một trait hoặc nhu cầu đi vào Decision theo actor | [`test_single_actor_state_change_reaches_decision_fixture`](../tests/test_stabilization_behavior.py) | Cùng input và cấu hình, đối chiếu toàn bộ request sau khi chuẩn hóa đúng một field. Với fixture có ngưỡng định trước, state sau commit đổi theo xác suất. |
| Phân biệt hành động đã thực hiện, tưởng tượng và ý nghĩ riêng | [`test_vietnamese_input_keeps_performed_imagined_and_private_parts_distinct`](../tests/test_stabilization_behavior.py) | Cùng lời gọi Alice bằng dấu ngoặc kép cong. Hành động thật mở cửa, hành động tưởng tượng giữ cửa đóng. Event `say` có đích và nhân chứng đúng. Dấu hiệu riêng vắng trong gói gửi model và dữ liệu lưu. |
| Xưng hô gắn với cặp nói–nghe | [`test_directed_queue_speech_uses_pair_specific_vietnamese_pronouns`](../tests/test_stabilization_behavior.py) | Cùng Alice và nội dung, thay người nghe giữa Bella và người chơi. Kiểm tra đích, witness, cặp em–chị hoặc tớ–cậu trong Expression và câu mock được lưu. |
| Truyền lời kể giữ nguồn và không hồi tiếp vô hạn | [`test_belief_relay_preserves_provenance_and_caps_feedback`](../tests/test_stabilization_behavior.py) | Alice kể Bella, Bella kể lại Alice. Belief của Bella giữ event nguồn, evidence, chuỗi người cung cấp và trạng thái chưa xác minh. Trả lời không đổi belief của nguồn, người ngoài phòng hoặc world fact. Cap giữ cơ hội kế tiếp trong pending và không tạo event thứ ba. |
| Lượt nhiều bước, ngủ, Living World và rollback | [Test queue](../tests/test_action_queue.py), [test queue tổng quát](../tests/test_generalized_queue.py) | Dùng lại các ca hồi quy hiện có để kiểm tra nhân chứng, giới hạn, event nguồn, nhánh và ngân sách sinh văn bản. |

Chạy từ worktree với Python và bộ phụ thuộc test của project.

```powershell
$env:RP_EMBEDDING_MODE = 'local'
python -m pytest -q tests/test_stabilization_behavior.py tests/test_action_queue.py tests/test_generalized_queue.py tests/test_decision_provider.py
```

Lần chạy offline đạt 76 test và 8 subtest khi chạy thêm kernel, world, service và API. Tám ca trong file mới đạt. Bốn ca projection cho Inspector chạy riêng và đều đạt. Các kết quả dùng mock và retrieval cục bộ.

## Ca tiếng Việt cần người đánh giá

| Ca đối chứng | Nhận xét cần ghi |
| --- | --- |
| Alice đáp Bella, sau đó đáp người chơi trong cùng cảnh | Cách xưng hô theo tuổi, quan hệ và đích từng câu. Kiểm tra trường hợp câu nghe tự nhiên nhưng gán nhầm người nghe hoặc chuyển cặp giữa câu. |
| Cùng lời xin lỗi bằng hai cách diễn đạt, một cách vòng vo và một cách trực tiếp | Ý định và mức độ thiện chí. Nhân vật có thể giữ khoảng cách hoặc chưa tha thứ, ngay cả khi câu đáp nghe lịch sự. |
| Lời mỉa hoặc đùa có dấu hiệu ngữ cảnh, đối chứng cùng chữ nhưng nói chân thành | Mức độ chắc chắn mà cognition gán cho hàm ý. Kiểm tra NPC bối rối, hỏi lại hoặc chọn im lặng khi căn cứ không đủ. |
| Dùng dấu ngoặc tròn, dấu ngoặc kép, phủ định và câu điều kiện trong cùng lượt | Hành động nào thực sự xảy ra, ai nghe được, đâu là tưởng tượng. So event và transcript sau commit để kiểm tra diễn đạt không nâng giả định thành sự thật. |
| Một NPC chuyển lời kể mà người nghe chưa thể xác minh | Giữ dấu hiệu nguồn lời kể trong tiếng Việt. Câu sau vẫn phản ánh bất định, kể cả khi người nói có thiên kiến hoặc nói rất tự tin. |
| Cùng snapshot và input, đổi đúng một trait hoặc nhu cầu có liên quan | So sánh hướng dịch chuyển của xác suất và hành vi với nhãn đặt trước. Mỗi lần gọi ghi model, usage, latency và phí nếu được gateway trả về. |

Fixture xác minh parser, policy, phạm vi và kết quả lưu. Mức tự nhiên, khả năng đọc hàm ý và độ nhạy của model thật vẫn cần người đánh giá. Validator hiện kiểm tra một số trường hợp xưng hô lệch rõ và chuẩn bị cặp xưng hô cho writer. Đánh giá một cặp lịch sự nhưng sai quan hệ vẫn cần nghe đọc theo ngữ cảnh.
