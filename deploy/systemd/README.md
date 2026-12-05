# RP Workbench trên VietRP-Server

Địa chỉ dành cho thiết bị đang kết nối vào cùng tailnet: **https://<host>.<tailnet>.ts.net:3321/**. Dùng **Tailscale Serve**, không dùng Funnel. Cổng 3321 không công khai ra Internet. Workbench V0.1 không có đăng nhập riêng: thành viên/thiết bị được chính sách tailnet cho phép tới cổng này có thể dùng ứng dụng.

- `rp-engine-api.service`: một Uvicorn worker tại `127.0.0.1:8071`, đọc cấu hình từ `/root/rp-engine/.env` (hiện đang bật `live` với `.runtime/live.sqlite3`; có thể đổi lại `RP_MODE=mock` trong `.env` rồi `systemctl restart rp-engine-api.service`).
- `rp-engine-workbench.service`: Next.js production tại `127.0.0.1:3071`; Tailscale Serve chỉ chuyển tiếp đến cổng này. Origin HTTPS duy nhất được phép nằm ở `/etc/rp-engine-workbench.env`. Không đặt API key ở frontend.
- Hai unit được enable trong systemd. Các Serve/Funnel khác trên máy không thay đổi.

```bash
systemctl status rp-engine-api.service rp-engine-workbench.service
journalctl -u rp-engine-api.service -u rp-engine-workbench.service -n 50
tailscale serve status
```

Để build lại giao diện trên máy:

```bash
cd /root/rp-engine/web
RP_WEB_BUILD_DIR=.next-tailnet NEXT_TELEMETRY_DISABLED=1 npm run build
systemctl restart rp-engine-workbench.service
```

Để tắt riêng truy cập từ tailnet nhưng vẫn giữ Workbench local, chạy `tailscale serve --https=3321 off`. Không dùng `serve reset` vì máy có các proxy khác.
