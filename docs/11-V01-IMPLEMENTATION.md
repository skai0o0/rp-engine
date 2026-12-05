# V0.1 — Kế hoạch triển khai và điều kiện nghiệm thu

Mục đích: kiểm chứng luồng chơi chạy được trước khi làm toàn bộ Core V1 hoặc Release A. Đây là phạm vi thực thi V0.1; các đặc tả 01–10 tiếp tục là thiết kế mục tiêu dài hạn.

| Việc | Điều kiện xong |
|---|---|
| Mô phỏng | World mẫu Alice/Bella/Celine; composer có kiểu và thứ tự; dự phóng open → move → say trên bản nháp; cửa khóa không mở quyền nghe; thought không đi vào provider hoặc history. |
| SQLite | Một generation đang chạy mỗi session; S0 lưu version, S2 lưu kế hoạch và state dự phóng; chỉ publish S3 và nhánh active khi đã validate và commit; retry Expression tạo nhánh từ đúng S0 gốc, kể cả lượt cũ. |
| Model | Mock chạy offline. Cognition chọn profile OpenRouter với GLM mặc định thử nghiệm, DeepSeek và GPT-OSS có cấu hình; Expression chọn một Gemma qua Google AI Studio. Một dispatch mỗi vai trò, không tự đổi model/dùng tool loop. |
| Workbench | Chat chỉ lấy message đã commit; progress qua SSE; xem vị trí/cửa/người gần; retry từ S2, chọn nhánh; mobile dùng được. Không gửi raw trace, raw knowledge hoặc key xuống client. |
| Hồi quy | Golden 3 lượt, locked-door, thought/visibility, rollback, lịch sử nhánh, idempotency, restart; production build; live pilot khi có credential project. |

## Quyết định cắt phạm vi

- Input gồm thao tác có kiểu; văn bản nằm trong `say` hoặc `thought`. Không dự đoán một đoạn văn tự do thành hành động có thẩm quyền. Thought bị bỏ ngay tại biên backend và không lưu; thiết kế private owner-only store được hoãn.
- Bản nháp có thể xử lý trước các hành động vật lý chắc chắn. Kết quả phụ thuộc ý chí NPC chỉ tới từ candidate và quy tắc agency. Transcript chỉ phản ánh hành động có hiệu lực; phát hiện failure trước khi gán người nghe.
- Một SQLite file ở local, một Uvicorn worker. Snapshot đầy đủ cho world nhỏ; không copy bản ghi với PK toàn cục. Không giữ SQLite write lock trong lúc gọi model. `client_request_id` có idempotency, và write dùng branch/version kỳ vọng. Lượt lỗi giữ checkpoint, không tăng phiên bản active.
- `ExecutionContract` khóa speaker, intent, audience và fact được công bố. Đối thoại tự do chỉ cấp cho bước writer một trích đoạn lời nói hợp lệ mà speaker thực sự nghe, không cấp toàn bộ composer, history hay suy nghĩ riêng. Các preset có kiểu trong fixture chỉ sinh claim/cue đã soạn khi khớp cả ID, người được gọi và câu preset (chuẩn hóa Unicode/khoảng trắng); nếu sửa câu thì xử lý như lời nói thông thường, không sinh fact từ tag. Model viết thoại không tạo mutation, không tạo quyền biết fact. Text tự do vẫn chỉ có thể kiểm tra ngữ nghĩa ở mức best effort; không tuyên bố cách ly inference tuyệt đối trong request gom NPC.
- Chỉ đưa vào Memory tối thiểu: fact/claim có căn cứ, quyền theo NPC, truyền knowledge, fixture có kiểm tra. Hoãn vector search, general scheduler, Local NLI, free-text parser, Full/Decision Retry UI, L7/L8/Release A. Bảo toàn hợp đồng mở rộng, không đòi hoàn tất để nghiệm thu slice.

## Trạng thái và ngưỡng đo

- Kiểm chứng V0.1: 54 test Python và 8 subtest qua; Ruff check/format qua; đóng wheel xác nhận world fixture được đóng gói; Golden HTTP mock qua 9/9 lượt trong ba phiên độc lập.
- Next.js production build và TypeScript qua; 4/4 ca Playwright Chromium qua trên production preview nối backend mock. Bộ Playwright kiểm tra Golden, retry/đổi nhánh, phục hồi khi mất phản hồi POST, cửa khóa, thought, bàn phím và layout hẹp. Cách chạy xem [web/README.md](../web/README.md).
- Mock và transport giả lập phục vụ nghiệm thu chức năng, không chứng minh chất lượng thoại hoặc khả năng của endpoint thật.
- Pilot: ≥90% lượt hợp lệ chạy xong trong tối đa hai call, ngay lần đầu; mục tiêu p90 dưới 60 giây và chi phí thực dưới `USD 0.003` trên mỗi lượt commit. Không ghi một con số đạt được nếu chưa có lượt đo live; xem [protocol](05-TESTING-BENCHMARKS-AND-ROADMAP.md#benchmark-model-profiles-v01).
