# Playtest Issues

Khi nhận phản hồi, ghi generation, branch, version, kỳ vọng và hành vi quan sát. Thu transcript, event ledger, Execution Contract và Decision trace được phép đọc. Tái hiện trên DB/fixture development, phân loại Cognition, Decision, Simulation, Expression, Context, Frontend hoặc Product Intent. Giao Engineer, yêu cầu QA kiểm chứng, rồi Lead nghiệm thu trước khi đề nghị cập nhật playtest. Giữ nguyên session nguồn.

| ID | Severity | Bằng chứng | Nguyên nhân | Agent | Regression | Trạng thái |
| --- | --- | --- | --- | --- | --- | --- |
| PT-01 | P1 | Live có câu đáp lặp và giọng tương tự. Cần đánh giá xưng hô theo đích từng câu | Queue thiếu sắc thái quan hệ hướng người nghe. Validator chỉ chặn một số trường hợp rõ | Engine | Đối chứng đổi một trường quan hệ, cùng cặp, cùng ledger | Khôi phục ngữ cảnh hẹp trên dev. Chất lượng live còn mở. |
| PT-02 | P1 | Một Expression lỗi output ở 4.096 token, state nguồn giữ nguyên | Nghi chạm cap. Artifact cũ thiếu finish_reason | Engine, QA | Length, sai schema, rollback, Full Retry | Có telemetry trên dev. Nguyên nhân lịch sử chưa được xác minh. |
| PT-03 | P1 | 10 batch Jev live dùng một phương án | Cognition giới hạn một proposal mỗi actor. Queue chỉ hỏi choice khi có nhiều phương án hợp lệ cùng batch | Engine, QA | Giữ request cố định, lật phân phối rồi so action và state commit | Tác động policy đã chứng minh offline bằng fixture. Choice live và cách dùng score còn mở. |
| PT-04 | P2 | Inspector thiếu queue và chi phí theo lần chạy | Trace đã tồn tại nhưng thiếu phép chiếu phù hợp | Frontend, Engine | Player/Author/Debug, lỗi cùng version, Adventure/Story | Đã triển khai và kiểm tra offline trên dev. |
| PT-05 | P1 | Ca offline người chơi thì thầm với Alice. Bella không chứng kiến nguồn, nhưng lời gốc có thể vào gói viết chung | heard_speech được chuyển từ option vào shared Expression mà thiếu phép giao witnesses toàn batch | Engine, QA | Cặp đối chứng nguồn nghe chung và nguồn whisper; so ordered steps và event ledger | Bản chặn trong dev. Chờ duyệt cập nhật playtest. |
| PT-06 | P2 | Replay suy thời gian và địa điểm từ actor và lượt | Chưa đối chiếu event_id cho từng dòng khi actor lặp | Frontend | Nhiều micro-turn cùng actor, thời điểm hoặc vị trí khác nhau | Ghi nhận trong audit. |

[Engine](docs/STABILIZATION_ENGINE.md) · [Frontend](docs/STABILIZATION_FRONTEND.md) · [QA](docs/STABILIZATION_QA.md)
