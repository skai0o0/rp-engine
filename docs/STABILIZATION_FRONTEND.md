# Ổn định Workbench và Live Inspector

Phạm vi là checkout ổn định từ `1288ff5`. Adventure và Story tiếp tục đọc cùng session, transcript và checkpoint. Thay đổi giao diện nằm trong tab **Quyết định** của Live Inspector khi chọn **Chẩn đoán**.

## Đường hiển thị hiện hành

| Bề mặt | Hành vi và giới hạn |
| --- | --- |
| Adventure và Story | Sau trạng thái kết thúc, Workbench tải session mới. Timeline hiển thị từng dòng theo thứ tự `session.messages`, kể cả khi một NPC xuất hiện liên tiếp. Hành động và lời thoại giữ nhãn riêng. Story dùng cùng Timeline và thêm đầu chương, bố cục đọc. Engine chiếu kết quả hàng đợi vào transcript theo witnesses của từng micro-turn. [Commit render](../rp_engine/service.py) · [Workbench](../web/components/workbench.tsx) · [Timeline](../web/components/panels.tsx) |
| Đang xử lý và khôi phục | SSE theo dõi generation, polling tiếp quản khi stream lỗi hoặc dừng phản hồi. Trạng thái kết thúc kích hoạt đọc lại session và thử tải lại nếu đồng bộ lỗi. Yêu cầu gửi chưa được xác nhận được gửi lại cùng ID. Giữ transcript đã commit trong lúc chờ. [Luồng theo dõi và đồng bộ](../web/components/workbench.tsx) · [Ca recovery](../web/tests/recovery.spec.ts) |
| Live Inspector | Phản hồi được gắn với scope, nhánh, version và ID lần chạy nếu có. Việc đối chiếu ID tránh hiển thị lần thất bại cũ khi lần mới cũng thất bại tại cùng version. Payload cũ thiếu `last_attempt` vẫn được dùng. Chế độ Người chơi không gọi endpoint Inspector. Một lỗi riêng của GET Inspector hiện có thể giữ thông báo tải đến lần làm mới tiếp theo. [Client](../web/components/workbench.tsx) · [Nguồn dữ liệu](../rp_engine/service.py) |
| Cinematic Replay | Replay giữ thứ tự transcript. Baseline suy thời gian và vị trí từ actor và lượt, nên cần đối chiếu event ID trong ledger để kiểm chứng từng micro-turn. Kiểm tra riêng việc tự đọc thoại nếu cần phát mọi dòng trong một batch, vì Cinematic Stage chọn dòng NPC mới nhất. [Replay](../rp_engine/presentation.py) · [Cinematic Stage](../web/components/cinematic-stage.tsx) |

## Chẩn đoán thêm

- Hiện generation, trạng thái, tổng request tạo văn bản, độ trễ, lỗi và nguồn retry nếu có. Đếm request Decision riêng. Cognition và Expression hiển thị số lần gọi stage theo dấu vết thực thi.
- Hiện model được yêu cầu và model gateway trả về khi có, độ trễ, token và chi phí USD. Chi phí thiếu hiển thị «Chi phí chưa biết». Chi phí `0` được giữ nếu provider báo giá trị đó.
- Hiện các câu hỏi và kết quả của từng Decision request cùng ID nguồn và độ sâu nhân quả khi có. Gợi ý của model và bước thực thi được hiển thị riêng. Ordered trace hiện ID event, actor, loại, thời điểm, địa điểm, đích, witnesses, nguyên nhân và kết quả có trong payload. Lượt lỗi có chú thích về việc chưa commit. Phần bỏ qua hiển thị lý do theo ứng viên.
- Frontend chỉ chiếu trường có kiểu từ Inspector. Hai scope Tác giả và Người chơi không render phần chẩn đoán mới. [Thành phần](../web/components/inspector-diagnostics.tsx) · [Hợp đồng client](../web/lib/api.ts)

## Nghiệm thu

Ca `web/tests/inspector-diagnostics.spec.ts` chạy Workbench cục bộ với HTTP fixture chặn request trước backend. Ca kiểm tra hai bước của cùng NPC theo thứ tự, quan hệ nguyên nhân, lý do bỏ qua, retry, chi phí bằng `0` và chi phí thiếu, ẩn lần thất bại cũ cùng version, cách ly scope và cùng transcript qua Adventure và Story. Đây là bằng chứng browser và hợp đồng client. Việc kiểm tra sản sinh payload, quyền witnesses và commit thuộc ca Engine/QA của cùng lát cắt. [Browser fixture](../web/tests/inspector-diagnostics.spec.ts)

Kết quả tại checkout ổn định gồm TypeScript pass (`npm run typecheck -- --incremental false`) và một ca Playwright pass trên Chrome, Workbench riêng ở cổng `3084`. Ca browser dùng fixture HTTP và không chạy inference.
