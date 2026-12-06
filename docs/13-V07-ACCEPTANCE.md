# Báo cáo nghiệm thu mốc v0.7

**Ngày 06/12/2026 · Đạt tiêu chí vận hành trên mẫu pilot.** Cả sáu lượt ở hai world commit ngay lần đầu, mỗi lượt dùng đúng hai lần gọi model. Còn hai hạng mục cần đối soát riêng là tổng chi phí của cả hai nhà cung cấp và chất lượng thoại qua chấm mù độc lập.

## Phạm vi và điều kiện đo

Baseline V0.6 là commit `5f869336d8264d0f9fd2d72b3f7d19f07e955165`. Nhóm đã kiểm tra 125 tệp và lưu một save SQLite hai nhánh qua chuyển nhánh và khởi động lại. Bộ kiểm thử baseline đạt 187 test và 8 subtest. Mốc v0.7 bổ sung bộ đo sáu lượt và sửa cách writer trả lời cho kế hoạch nhiều nhân vật. [Kịch bản và cách chạy](0.7-dialogue-pilot.md)

Pilot cuối dùng OpenRouter `z-ai/glm-5.3-flash` cho Cognition và Google AI Studio `gemma-4-31b-it` cho Expression. Cấu hình đo dùng `RP_COGNITION_REASONING=low`, `RP_PROVIDER_TIMEOUT_SECONDS=90`, `RP_GENERATION_DEADLINE=190`. Hai chuỗi chính chạy trên phiên mới. Ca hỏi tin đồn dùng phiên quán riêng. Độ trễ đo từ lúc gửi lượt đến khi generation kết thúc.

## Kết quả live

| Tiêu chí | Mục tiêu | Quan sát | Nghiệm thu |
|---|---|---|---|
| Commit ngay lần đầu | ≥90% | 6/6 (100%) | Đạt trên sáu lượt |
| Số lần gọi model | ≤2/lượt | 12 lần gọi cho 6 lượt | Đạt |
| Độ trễ p90 | <60 giây | 14,203 giây, p50 9,922 giây | Đạt |
| Chi phí thực mỗi lượt commit | <0,003 USD | OpenRouter 0,00009230 USD/lượt. Google thiếu trường chi phí ở cả sáu lượt | Chờ đối soát Google |

| Lượt | Tình huống | Commit | Độ trễ (giây) | OpenRouter (USD) |
|---|---|---|---:|---:|
| Nhà 1 | Alice giải thích vì sao Bella buồn | Có | 12,484 | 0,00006749 |
| Nhà 2 | Bella nghe lời giải thích | Có | 11,953 | 0,00008447 |
| Nhà 3 | Celine hỏi, Bella giải thích, Alice đáp | Có | 14,203 | 0,00017775 |
| Quán 1 | Hỏi thăm Minh ở quầy | Có | 8,422 | 0,00006891 |
| Quán 2 | Xin xem hợp đồng | Có | 7,766 | 0,00008493 |
| Quán 3 | Hỏi về tin đồn đóng cửa | Có | 9,922 | 0,00007027 |

OpenRouter báo tổng 0,00055383 USD trong lần chạy cuối. Chi phí các lần chẩn đoán trước đó nằm ngoài tổng này.

## Lỗi đã xử lý và bằng chứng hồi quy

1. Lần đầu gửi được ba lượt độc lập. Cả ba chạm giới hạn 30 giây ở Cognition. Sau khi điều chỉnh timeout và mức reasoning, lần hai gửi đủ sáu lượt và commit 5/6. Thay đổi đồng thời hai yếu tố nên chưa xác định được đóng góp riêng của từng yếu tố.
2. Ở Nhà 3, checkpoint có đủ ba bước. Schema writer cũ cho phép trả mảng có số câu và ID tùy ý. Engine phát hiện `writer_plan_mismatch`. Log cũ chỉ ghi mã lỗi nên chưa xác định được câu hoặc ID sai. Adapter mới yêu cầu một trường thoại cho từng bước và ghép câu theo ID, người nói, thứ tự từ kế hoạch.
3. Sáu ca hồi quy kiểm tra kết quả đảo thứ tự trường, thiếu câu và thừa câu ở hai chế độ JSON và tool. Toàn bộ bộ offline đạt **193 test và 8 subtest**. Pilot cuối xác nhận cả ba câu ở Nhà 3 được lưu đúng người và thứ tự. [Adapter](../rp_engine/providers.py) · [Kiểm thử](../tests/test_providers.py)

## Ghi nhận về thoại tiếng Việt

Bella đáp lời giải thích bằng câu “Nhưng mà, tôi vẫn cần thêm chút thời gian để hết giận cậu chuyện này.” Câu thoại giữ được ranh giới cảm xúc. Ở Nhà 3, Celine gọi “chị Bella” và Bella đáp “em”, phù hợp với quan hệ trong cảnh. Ở Quán 3, câu trả lời của Minh về hợp đồng hai năm có căn cứ trong world.

Ở Quán 2, Minh nói “Để tôi đi lấy cho bạn xem.” Khi chấm cần phân biệt lời hứa của NPC với việc người chơi đã được xem hoặc nhận hợp đồng. Tỷ lệ commit phản ánh khả năng hoàn thành lượt. Chất lượng tiếng Việt và tính nhất quán của nhân vật vẫn cần hai người đọc chấm độc lập trên bộ mẫu lớn hơn.
