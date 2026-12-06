# RP Workbench V0.1

Bàn nhập vai tiếng Việt: nhật ký và hàng đợi hành động ở bên trái, cảnh và nhánh câu chuyện ở bên phải. Trên điện thoại, hai cột xếp dọc.

## Chạy trên máy cá nhân

Yêu cầu Node.js ≥20.9. Từ thư mục gốc dự án, chạy backend mô phỏng:

```sh
RP_MODE=mock .venv/bin/python -m uvicorn rp_engine.api:app --host 127.0.0.1 --port 8000
```

Mở terminal khác:

```sh
cd web
npm ci
npm run dev
```

Mở [http://127.0.0.1:3000](http://127.0.0.1:3000) hoặc [http://localhost:3000](http://localhost:3000). Proxy chỉ nhận `Host` trực tiếp là `127.0.0.1` hoặc `localhost` (có thể kèm cổng), không tin các header chuyển tiếp về host hay giao thức. Có thể đặt `RP_BACKEND_URL` trong `.env.local` hoặc môi trường của tiến trình Next.js (mặc định `http://127.0.0.1:8000`). Không đưa API key vào biến `NEXT_PUBLIC_*`. Workbench V0.1 không có xác thực người dùng riêng. Mặc định chỉ dùng HTTP trên loopback; triển khai riêng qua Tailscale Serve có thể cho phép đúng một origin HTTPS `.ts.net` bằng `RP_WEB_TAILNET_ORIGIN`, giữ Next.js/FastAPI bind loopback. Không dùng Funnel cho Workbench. Xem [cấu hình VietRP-Server](../deploy/systemd/README.md).

## Chạy thử

- Chọn **Kịch bản vàng → Mở phiên**. Lần lượt chọn và nạp ba lượt mẫu **01 · Hỏi Alice**, **02 · Sang bếp**, **03 · Mời vào bếp**, rồi bấm **Gửi lượt** sau mỗi lần nạp. Chờ nhật ký ghi nhận xong trước lượt tiếp theo. Giờ cảnh lần lượt là `19:00:20`, `19:01:00`, `19:01:45`.
- Bấm **Viết phản hồi khác** sau một lượt đã ghi nhận để tạo nhánh phản hồi. Chọn nhánh gốc rồi bấm **Mở nhánh đã chọn** để quay lại mà không xóa nhánh mới.
- Đổi sang **Cửa bếp bị khóa → Phiên mới** rồi nạp mẫu **Thử đi qua cửa khóa**. Sau khi lượt ghi nhận, cửa vẫn khóa và vị trí vẫn là Phòng khách. Lời nói nhắm đến Bella sau thao tác bị chặn không xuất hiện.
- Để tự soạn, chọn hành động, điền trường cần thiết và **Thêm vào hàng đợi**. Chọn đối tượng từ cảnh hiện tại hoặc dùng **Nhập ID** khi đối tượng chỉ xuất hiện sau một bước trước đó. **Suy nghĩ** không xuất hiện trong nhật ký hay chẩn đoán và không thể gửi thành một lượt độc lập.
- Tải lại trang trong cùng tab để khôi phục phiên đang mở. **Phiên mới** tạo một phiên riêng; không xóa phiên trước trên máy chủ.

## Kiểm tra

```sh
npm run build
npx playwright install chromium
# Chạy Next.js và backend mô phỏng trước khi chạy kiểm thử.
npm run test:e2e
# Nếu chạy Next.js trên cổng khác:
RP_WEB_TEST_URL=http://127.0.0.1:3071 npm run test:e2e
npm run test:recovery
```

`test:recovery` tự build Workbench, chạy server loopback ở cổng 38108 và backend mô phỏng ở cổng 38107 với SQLite tạm. Bốn ca kiểm tra timeout Cognition, hủy ở Expression, kết nối lại sau khi ngắt SSE và polling, và đầu ra Expression không hợp lệ. Lệnh ưu tiên Python trong `.venv` của dự án, sau đó dùng `python` trên PATH.

Proxy cùng nguồn chỉ chuyển tiếp các endpoint cần thiết. SSE chỉ dùng để cập nhật trạng thái xử lý; nhật ký, cảnh và nhánh luôn lấy từ bản đọc phiên đã ghi nhận. Khi SSE ngắt, Workbench đọc trạng thái định kỳ. Nếu không biết yêu cầu ghi đã tới backend hay chưa, **Gửi lại yêu cầu** dùng lại cùng mã yêu cầu trong tab hiện tại.
