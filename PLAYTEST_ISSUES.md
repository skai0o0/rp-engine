# Playtest Issues

Khi nhận phản hồi, ghi generation, branch, version và thời điểm. Thu transcript, event ledger, Execution Contract và Decision trace được phép đọc. Tái hiện trên DB/fixture development, phân loại Cognition, Decision, Simulation, Expression, Context, Frontend hoặc Product Intent. Giao Engineer, yêu cầu QA kiểm chứng, rồi Lead nghiệm thu trước khi đề nghị cập nhật playtest.

| ID | Severity | Bằng chứng | Nguyên nhân | Agent | Regression | Trạng thái |
| --- | --- | --- | --- | --- | --- | --- |
| PT-01 | P1 | Live có câu đáp lặp, giọng tương tự và đổi xưng hô | Cần tách prompt, context, character profile, model và validation | Engine | Đối chứng theo cùng cặp speaker/listener và lượt nhiều bước | Đang điều tra |
| PT-02 | P1 | Một Expression trả lỗi output, generation giữ nguyên version nguồn | Cơ chế lỗi xác nhận. Chưa lưu raw body để xác định sai lệch hợp đồng chính xác | Engine, QA | Output thiếu bước, rollback, Full Retry | Đang điều tra |
| PT-03 | P1 | 10 batch Jev của phiên nghiệm thu dùng một phương án | Cần truy candidate pool qua Cognition, hard constraints và Social Arbiter | Engine, QA | Lật phân phối với cùng input và nhiều phương án hợp lệ | Đang điều tra |
| PT-04 | P2 | Inspector cần quan sát micro-turn, quyết định và chi phí | Cần đối chiếu dữ liệu debug hiện có với đường hiển thị | Frontend | So Player và Debug, retry và kỳ vọng trace | Đang điều tra |
