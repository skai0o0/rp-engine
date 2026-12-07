# Trạng thái RP Lab · Stabilization

Baseline nghiệm thu là 1288ff5, đã push lên codex/playtest-baseline. Workbench của Product Owner tiếp tục ở 3078, backend ở 8077. Development dùng codex/stabilization, DB riêng dưới .runtime/stabilization và API mock ở 8088. Đã xác minh API dev không có khóa OpenRouter và dùng SQLite riêng. Hai listener của Playtest giữ cùng PID trước và sau vòng này.

| Agent | Việc giao | Kết quả |
| --- | --- | --- |
| Engine Engineer | Expression, Decision coverage, performance và seam Debug | Audit trace baseline. Bổ sung model thực trả và finish_reason, gợi ý sắc thái speaker→addressee, giới hạn đoạn lời gốc theo witnesses của cả batch viết, và projection debug cho attempt/queue. |
| Frontend Engineer | Roleplay, Inspector | Audit Adventure/Story, recovery và Replay. Bổ sung diagnostics trên Inspector hiện có, lọc theo scope/branch/version/attempt và giữ nguyên transcript của Player. |
| QA Engineer | Behavioral regression và đối chứng tiếng Việt | Bổ sung 8 ca core và bản đồ kiểm thử, gồm causal action từ categorical, gate noul, ordinal trace, tư cách người nghe, điều kiện giả định và provenance. Kiểm chứng lỗi whisper và yêu cầu hậu kiểm ACL. |
| Technical Lead | Khóa baseline, tổ chức worktree, review và nghiệm thu | Tách môi trường, đối chiếu patch và ledger live lịch sử. Chạy core suite, full suite và kiểm tra cuối các ca liên quan đến ACL. |

## Bằng chứng kiểm thử

- Bộ suite toàn phần offline trước bản chặn whisper cuối cùng đạt 244 test và 8 subtest. Technical Lead chạy lại 95 test liên quan sau bản chặn, tất cả đạt. TypeScript và ca Chrome HTTP fixture của Inspector đạt.
- Live baseline lịch sử có 16 request HTTP 200 và chi phí 0,002471336178 USD. Số liệu này đến từ bản chụp nghiệm thu trước stabilization. Vòng hiện tại không có gọi inference live hoặc chi phí development.

## Sai lệch và quyết định còn mở

- Mẫu Expression lỗi có 4.096 output token. Chưa có finish_reason lịch sử để xác minh truncation. Bản bổ sung telemetry và context chưa được đo lại trên model live.
- Cognition giới hạn một đề xuất mỗi actor. Jev có thể chọn giữa các goal đủ điều kiện trong ca offline, nhưng live baseline chỉ có nhánh noul với một ứng viên. Score mới phục vụ trace trong lát cắt cũ. Thay hợp đồng Cognition hoặc dùng score làm policy cần Product Owner duyệt.
- Xưng hô lịch sự nhưng sai cặp, mỉa mai và độ khác giọng cần đánh giá tiếng Việt thực tế. Replay hiện còn suy vị trí/thời điểm từ actor và lượt. Context assembly và SQLite chưa có span tách riêng.
- Chờ Product Owner duyệt trước khi áp dụng lên Workbench đang chơi. Không có thay đổi nào được merge hoặc triển khai vào instance đó.

[Audit Engine](docs/STABILIZATION_ENGINE.md) · [Audit Frontend](docs/STABILIZATION_FRONTEND.md) · [Hồi quy QA](docs/STABILIZATION_QA.md) · [Sổ playtest](PLAYTEST_ISSUES.md)
