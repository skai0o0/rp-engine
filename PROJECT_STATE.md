# Trạng thái RP Lab · Stabilization

Baseline nghiệm thu là commit 1288ff5. Workbench đang phục vụ Product Owner ở port 3078. Development ở worktree codex/stabilization, không dùng DB, runtime, port hoặc khóa của phiên đang chơi.

| Agent | Việc giao | Trạng thái |
| --- | --- | --- |
| Engine Engineer | Phân tích Expression, Decision coverage và latency/usage từ bản chụp nghiệm thu | Được giao độc lập |
| Frontend Engineer | Rà soát trải nghiệm và bổ sung Inspector ở debug scope, giữ chung dữ liệu Adventure/Story | Được giao độc lập |
| QA Engineer | Behavioral regression độc lập và đối chứng tiếng Việt | Được giao độc lập |
| Technical Lead | Khóa baseline, điều phối, review diff và nghiệm thu offline | Đang thực hiện |

Live baseline có 16 request OpenRouter nhận HTTP 200, chi phí được báo 0,002471336178 USD. Một generation lỗi output Expression, Full Retry commit ở nhánh mới. Kết quả ổn định hiện tại dựa vào test offline, kết quả roleplay còn cần phản hồi trực tiếp.
