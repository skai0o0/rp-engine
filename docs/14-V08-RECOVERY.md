# Mốc 0.8 · Phục hồi lượt và nâng cấp save

## Bốn tình huống trên Chromium

Các ca chạy qua giao diện production, proxy, API và SQLite cục bộ. Provider mô phỏng cho phép dừng tại đúng bước hoặc trả về dữ liệu sai kiểu. Trước mỗi lỗi, bài kiểm tra lưu lại cảnh, nhánh, phiên bản, lịch sử, dữ liệu export và danh sách sự kiện đã commit để đối chiếu sau đó.

| Tình huống | Hành vi được kiểm tra |
|---|---|
| Timeout trong Cognition | Deadline thật của engine hết trước khi có kế hoạch thoại. Trạng thái vẫn ở lượt trước. Sau khi tải lại trang, người chơi có thể chọn **Thử lại toàn bộ lượt**. Lượt mới dùng đầu vào gốc và commit sang nhánh mới. |
| Hủy trong Expression | Người chơi hủy khi kế hoạch đã lưu. Lượt dừng với mã `cancelled`. Thử lại riêng bước viết thoại tái sử dụng đúng kế hoạch và chỉ gọi model một lần. |
| Mất kết nối khi đang xử lý | Tải lại trang khi backend còn chạy. Khi cả SSE và truy vấn trạng thái đều gián đoạn, giao diện hiển thị cảnh đã lưu và cảnh báo mất kết nối. Khi truy vấn hoạt động trở lại, giao diện nhận đúng lượt đang chạy, cập nhật một lần trên nhánh hiện tại và giữ kết quả sau reload. |
| Model trả sai định dạng | Writer trả dữ liệu sai kiểu cho danh sách câu thoại. Bản nháp bị từ chối trước khi lưu. Người chơi thử lại từ kế hoạch đã có sang nhánh mới. Nội dung lỗi không xuất hiện trong nhật ký. |

Bản sửa bổ sung `can_full_retry` vào trạng thái generation. Nếu đã lưu đầu vào nhưng chưa có kế hoạch thoại, giao diện có thể chọn thử lại từ đầu, kể cả sau khi mở lại phiên. Hai lần thử lỗi liên tiếp rồi restart được kiểm tra riêng qua API. Nếu đã có kế hoạch thoại, giao diện ưu tiên thử lại riêng bước viết thoại. [Kiểm thử trình duyệt](../web/tests/recovery.spec.ts) · [Kiểm thử API](../tests/test_api.py)

## Tiếp tục một save V0.6

Save mẫu là SQLite hai nhánh từ baseline V0.6 tại commit `5f869336`. Bản nén và hai bản export được lưu trong thư mục fixture. Test xác minh SHA-256 của SQLite sau giải nén, mở một bản sao qua API và so sánh toàn bộ trạng thái cùng hội thoại của từng nhánh với export V0.6.

| Nhánh | Khi mở trên 0.8 | Sau khi chơi tiếp |
|---|---|---|
| Main | Phiên bản 2, Nhà bếp | Phiên bản 3, giữ lịch sử cũ và có câu thoại mới riêng |
| Retry 1 | Phiên bản 1, Phòng khách, là nhánh đang hoạt động | Phiên bản 2, giữ điểm rẽ từ Main phiên bản 0 và lịch sử riêng |

Sau khi backend khởi động lại, hai nhánh vẫn giữ đúng trạng thái và hội thoại. Kiểm tra bổ sung qua Chromium dùng backend cài từ wheel 0.8.0 đã mở cả hai nhánh, gửi một câu riêng trên mỗi nhánh, tải lại trang và quay về nhánh cũ. Save gốc giữ SHA-256 `acdfe3739a549f6f4c3dcc649625ace292b515361ae2a0195d040f6a4d606b11`. [Kiểm thử nâng cấp](../tests/test_m08_upgrade.py) · [Nguồn gốc fixture](../tests/fixtures/v06_branched/README.txt)

## Chạy lại

Kết quả ngày 06/12/2026: 4/4 ca phục hồi trên Chromium production và 16/16 ca Playwright hồi quy hiện có đạt. Bộ Python đạt 195 test và 8 subtest. Build production, kiểm tra TypeScript và Ruff đạt. Test nâng cấp save cũng đạt khi chạy riêng trên wheel 0.8.0 đã cài vào thư mục sạch.

Từ thư mục gốc, chạy `python -m pytest -q tests/test_m08_upgrade.py tests/test_api.py` bằng môi trường Python của dự án. Từ thư mục `web`, chạy `npm run test:recovery` sau khi đã cài các phụ thuộc và Playwright Chromium. Bộ phục hồi tự khởi động backend test và giao diện production trên loopback.
