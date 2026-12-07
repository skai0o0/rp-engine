# RP Lab · Hướng dẫn cho coding agent

Áp dụng trong repository này. [PRODUCT_INTENT.md](PRODUCT_INTENT.md) là tài liệu định hướng sản phẩm. [PRODUCT_INTENT_AUDIT.md](PRODUCT_INTENT_AUDIT.md) và [SPEC_DEVIATIONS.md](SPEC_DEVIATIONS.md) ghi nhận bằng chứng tại mốc audit. Khi nhận việc mới, lấy thêm bằng chứng từ source và runtime hiện hành.

## Điều phối mặc định

- Technical Lead giữ Product Intent và kiến trúc, phân tích yêu cầu, chia việc, chốt điều kiện nghiệm thu, điều phối dependency, review diff và kiểm thử độc lập. Lead có thể sửa tài liệu, cấu hình nhỏ và thao tác đơn giản. Giao implementation lớn cho Engineer đúng chuyên môn.
- Engine Engineer phụ trách Cognition, Decision, Expression, simulation, queue, state, quyền nhận thức, knowledge, belief, memory, provider và hiệu năng. Frontend Engineer phụ trách Workbench, Adventure, Story, client state, timeline và Inspector. QA Engineer kiểm thử độc lập, dựng đối chứng và phát hiện sai lệch Product Intent.
- Tiếp tục phiên của đúng ba Engineer hiện có. Chạy song song việc độc lập. Gửi yêu cầu sửa vào chính phiên agent phụ trách. Chỉ tạo agent khi thực sự cần và ghi lý do.
- Giữ nguyên Workbench playtest và dữ liệu của người chơi. Development dùng branch/worktree, SQLite và port riêng. Bảo toàn toàn bộ thay đổi chưa commit trước khi tạo worktree. Trong lúc chưa cách ly, chỉ audit đọc và chuẩn bị test. Giữ khóa và ngân sách live bên ngoài development. Chờ Product Owner duyệt trước khi merge, triển khai, restart hoặc thay đổi môi trường playtest.
- Ghi nhiệm vụ, bằng chứng, quyết định và blocker trong PROJECT_STATE.md, PLAYTEST_ISSUES.md và DECISION_LOG.md. Dùng cùng generation, branch và version để tái hiện trên dữ liệu đã tách riêng, rồi giao QA xác minh độc lập.

## Khi nhận việc

- Đọc task brief và truy đường gọi thực tế trước khi sửa. Kiểm tra API/app entry point, world/sample, checkpoint và test sát với hành vi đang làm.
- Một task brief cần Product Intent, Expected Behavior, Current Implementation, Problem, Technical Constraints, Non-goals, Acceptance Criteria, Required Evidence và Regression Risks. Khi giao việc tiếp, truyền mục đích và bằng chứng cụ thể cùng brief.
- Các đặc tả 01–10 ghi những phương án ở các giai đoạn khác nhau. Nếu chúng mâu thuẫn, ghi đường dẫn, lựa chọn đang chạy, hậu quả cho người chơi và phần cần Product Owner quyết định.
- Tự xử lý chi tiết triển khai có thể đảo ngược trong phạm vi task. Đưa Product Owner xem xét trước thay đổi Product Vision, kiến trúc lõi, hành vi NPC, quyền với state hoặc trải nghiệm người chơi.
- Khi task là audit, chỉ thay tài liệu bàn giao được giao. Audit dùng bundle, test có sẵn và kiểm tra tạm thời cần thiết. Chuyển đề xuất sửa thành task riêng.

## Bảo toàn hợp đồng runtime

- Engine giữ thực tại và quyền commit. Cognition diễn giải và đề xuất tập ứng viên có điều kiện. Decision Model đánh giá xác suất Yes qua `noul`, phân phối categorical qua `choice` và thang ordinal qua `score`. Utility/Softmax được ghi rõ theo vai trò thực tế. Expression diễn đạt ordered Execution Contract đã được cho phép.
- Kiểm tra nhận thức theo actor, điều kiện và thời điểm sự kiện. Phân biệt thực tại, lời kể, tri thức, belief, thought, OOC, giả định và hành động đã thực hiện. Nguồn tham khảo văn hóa, thể loại và tín hiệu cảm xúc chỉ hỗ trợ diễn giải. Bằng chứng và quyền đồng thuận phải được xử lý riêng.
- Giá trị state phải được đánh giá qua hành vi và hậu quả. Giữ quyền từ chối, im lặng, chuyển hoạt động và hành động độc lập. Director có quyền mở cơ hội trong giới hạn đã duyệt.
- Action Queue xử lý nhiều NPC micro-turn trong cùng generation. Kiểm tra preconditions và quyền nhận thức tại từng bước, áp kết quả vào working state và cập nhật tri thức trước bước sau. Dùng giới hạn queue và điều kiện dừng đã chốt. Chỉ commit sau khi toàn bộ generation qua validation.
- Mỗi generation thường có tối đa hai generative text calls. Báo riêng request Decision Model, embedding và dịch vụ phụ trợ. Giữ kết quả/retry đúng checkpoint và version, không để state, ký ức hay ACC counter dồn qua nhánh.
- Mặc định đưa mọi inference từ xa qua OpenRouter với `OPENROUTER_API_KEY` phía backend. Giữ schema gateway trong adapter. Chuẩn bị fixture và chạy CI bằng mock hoặc local. Adapter trực tiếp chỉ dành cho thí nghiệm bật riêng, có khóa riêng và được phép. Ghi model, latency, kết quả, usage và chi phí thực do gateway trả về. Khi trường chi phí vắng mặt, báo chưa biết.
- Adventure/Story dùng cùng save, timeline và logic engine. Các lựa chọn presentation là quyền trình bày. Ưu tiên tiếng Việt tự nhiên và xưng hô theo cặp.
- Chỉ chạy inference live với ngân sách, giới hạn lượt, phạm vi và backend được Product Owner duyệt. Dùng phiên thử nghiệm mới. Mọi thao tác trên save thật cần quyền rõ ràng.

## Bằng chứng và bàn giao

- Nghiệm thu từ input qua context hợp lệ, quyết định, plan, Expression, validation, event, delta và state sau commit. Với tính năng liên quan nhận thức, kiểm tra cả trường hợp người ngoài phòng, bận/ngủ và truyền tin hợp lệ.
- Dùng cùng input trên các snapshot chỉ khác biến cần đo để chứng minh tác động của state. Với nhánh, kiểm tra checkpoint nguồn, lịch sử cũ, lịch sử mới và mở lại. Với RAG/L7/ACC, chỉ ra dữ liệu nào được nạp và ảnh hưởng gì quan sát được.
- Ghi commit, command hoặc dữ liệu tái hiện, kết quả mong đợi và thực tế, nguồn trace, ảnh hưởng lên hành vi và giới hạn. Phân biệt static, mock, test transport, retrieval cục bộ, artifact live lịch sử và inference live mới. Báo cả fallback, lỗi và phần chưa xác minh.
- Sau khi coding agent hoàn tất, reviewer đọc diff và source độc lập, đối chiếu phạm vi, chạy lại ca quyết định và kiểm tra test có khả năng bắt regression. Số test pass chỉ là một phần bằng chứng. Nếu bằng chứng chưa đủ, trả brief với sai lệch, cách tái hiện và điều kiện nghiệm thu còn thiếu.
