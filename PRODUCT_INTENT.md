# Định hướng sản phẩm RP Lab

## Tầm nhìn và trải nghiệm cốt lõi

RP Lab là engine nhập vai tiếng Việt, nơi người chơi sống trong một thế giới có thời gian, quy luật, thực thể và hậu quả. Người chơi có thể trò chuyện với lớp trưởng trong khi lớp phó tiếp tục việc riêng. Bí thư ở phòng khác chỉ biết cuộc trò chuyện nếu có đường tiếp nhận thông tin hợp lệ. Khi họ gặp lại nhau, những gì từng người biết, tin và muốn làm có thể khác nhau. Sự khác biệt đó phải tạo ra hành vi mà người chơi nhận thấy được.

Một cảnh đạt yêu cầu khi bỏ giao diện và thanh chỉ số mà người chơi vẫn thấy NPC có đời sống riêng. NPC có thể tiếp tục công việc, từ chối, chủ động bắt chuyện, bất đồng, đổi mục tiêu hoặc rời đi vì lý do có thể truy về trạng thái và sự kiện. Tình tiết có thể khởi đầu từ NPC và tạo hậu quả về sau. Narrative Director được mở cơ hội và điều chỉnh nhịp, trong phạm vi quyền tự quyết của từng nhân vật.

## Hợp đồng kiến trúc

| Thành phần | Trách nhiệm |
| --- | --- |
| Engine | Giữ World State và đồng hồ mô phỏng. Dùng Action Queue có giới hạn để thực thi micro-turn theo nhân quả. Xác nhận hành động, người tiếp nhận, hậu quả và quyền commit. Cô lập các dòng thời gian. |
| Cognition | Diễn giải dữ liệu có quyền truy cập theo NPC, phân biệt bằng chứng sự kiện với tri thức tham khảo, đề xuất nhiều ứng viên và phản ứng có điều kiện. |
| Decision Model | Đánh giá câu hỏi nhị phân `noul`, phân phối lựa chọn `choice` và mức có thứ tự `score` từ ngữ cảnh đúng quyền. Engine chịu trách nhiệm về preconditions, policy, quyết định thực thi và World State. |
| Expression | Nhận ordered Execution Contract của cả generation và diễn đạt bằng tiếng Việt theo giọng và xưng hô của nhân vật. Engine giữ quyền thay đổi thực tại và kiểm tra toàn bộ generation trước commit. |
| RAG, Cognitive Knowledge và ACC | Ký ức được truy xuất theo quyền và dòng thời gian. Tri thức tham khảo giúp diễn giải hàm ý, văn hóa và tình huống. ACC điều khiển context theo quyền, phạm vi và ngân sách. Cả ba cần có tác động kiểm chứng được trên đường chạy. |
| Presentation | Adventure và Story đọc cùng state, ký ức, thời gian và logic mô phỏng. Adventure ưu tiên hành động và khám phá. Story ưu tiên diễn biến cảnh, quan hệ và cảm xúc. |

Generation thông thường có tối đa hai lần gọi generative text. Đếm riêng số lần gọi Decision Model, embedding và dịch vụ phụ trợ, kể cả lần gọi thất bại. Giữ dấu vết để phân biệt quyết định, diễn đạt, validation và commit.

### Gateway inference

OpenRouter là gateway mặc định cho mọi inference từ xa, gồm Cognition, Expression, Decision Model và embedding từ xa nếu được bật cho runtime chuẩn. Backend dùng chung `OPENROUTER_API_KEY` và tài khoản thanh toán OpenRouter. Cognition và Expression dùng Chat Completions, với Expression mặc định `google/gemma-4-31b-it`. Giai đoạn thử nghiệm dùng `typesafe/jev-1.14` qua Decisions API theo mặc định, với `cloudflare/clef-flash` là đối chứng. Model Settings chọn độc lập ba vai trò.

Engine chỉ nhận hợp đồng trung lập theo vai trò. Adapter quản lý model ID, endpoint, xác thực, lỗi và mapping usage. Trace ghi loại inference, model, latency, số token và chi phí thực tế do gateway báo nếu có. Adapter trực tiếp có thể giữ cho thí nghiệm bật rõ ràng. Cấu hình chuẩn chỉ cần một khóa. Embedding ONNX hoặc hash vẫn chạy cục bộ.

### Nhịp hoạt động và ngân sách

| Đơn vị | Ý nghĩa |
| --- | --- |
| User Turn | Một lượt đóng góp của người chơi, như nói, di chuyển hoặc đợi. Retry có thể khởi chạy một generation khác từ checkpoint của cùng User Turn. |
| Generation | Một lần thử từ input hoặc checkpoint đến validation, rồi commit hoặc abort. Một generation có thể chạy nhiều micro-turn và chứa nhiều World Tick. |
| Micro-turn | Một bước thực thi có thứ tự của một actor, với hành động và kết quả có thể phát sinh event để actor khác phản ứng. Hai micro-turn vẫn có thể có cùng thời điểm mô phỏng nếu thứ tự nhân quả rõ ràng. |
| World Tick | Một lần mô phỏng xử lý khoảng thời gian đã tiến và các sự kiện đến hạn. Tiến độ phụ thuộc thời lượng hành động và lịch, độc lập với số micro-turn và số request. |
| API Call | Một request tới dịch vụ, với loại và chi phí riêng. Một Decision Model request có thể chứa nhiều câu hỏi, còn mỗi generation thông thường có tối đa hai request generative text. |

NPC có thể tự bắt đầu hành động và NPC khác có thể phản ứng **ngay trong cùng generation**, kể cả khi người chơi đợi hoặc đang chú ý tới việc khác. Cùng NPC có thể hành động lại trong generation nếu ứng viên mới hợp lệ. Sau mỗi micro-turn, engine cập nhật working state, nhận thức, tri thức có nguồn và belief trước khi đánh giá lại tính hợp lệ của các ứng viên. Khi thực thi, engine kiểm tra preconditions và quyền nhận thức theo trạng thái tại thời điểm đó. Giới hạn số bước MVP và sức chứa hàng đợi là cấu hình, với điều kiện dừng để kết thúc chuỗi. State chính thức chỉ đổi khi toàn bộ generation vượt qua validation.

### Primitive của Decision Model

| Primitive | Ngữ nghĩa |
| --- | --- |
| `noul` | Xác suất Yes cho một câu hỏi nhị phân mềm, ví dụ NPC có muốn phản ứng, chủ động nói chuyện, tiếp tục hoạt động, chấp nhận lời mời hay kết thúc tương tác. World State, hard constraints và quyền đã thiết lập được engine kiểm tra trực tiếp. |
| `choice` | Phân phối trên các phương án loại trừ lẫn nhau do engine cấp, ví dụ người nói, hành động, đích, hoạt động hoặc cách diễn giải. Engine dựng và lọc ứng viên, sau đó xác thực kết quả. |
| `score` | Đánh giá trên thang ordinal do engine định nghĩa, ví dụ mức nghi ngờ hoặc độ quan trọng của ký ức. Giữ phân phối theo mức khi model cung cấp. Expected score, mode hoặc sampling là cách engine sử dụng kết quả theo mục đích. |

Ba primitive dùng interface chung. Batch khi provider hỗ trợ và chỉ gộp câu hỏi dùng cùng ngữ cảnh được phép. Action Queue có thể gọi Decision Model nhiều lần trong một generation. Trace tách xác suất model, utility score, confidence, state value, số request và latency. Utility AI có thể kết hợp tín hiệu và thực hiện policy. Mức hiệu chuẩn cần được đo trên dữ liệu RP Lab.

## Yêu cầu bất biến

- **Cá thể độc lập.** Mỗi NPC có danh tính, tính cách, nhận thức, tri thức, niềm tin, ký ức, cảm xúc, nhu cầu, quan hệ, mục tiêu và quyền tự quyết. Giá trị của các trường này được kiểm chứng qua hành vi.
- **Thực tại và nhận thức.** Phân biệt thực tại, tri thức có nguồn và điều NPC tin. Tách suy nghĩ riêng, lời nói, hành động, giả định, ý định và OOC. Thông tin qua lời nói, quan sát và truyền tin phải có nhân chứng hoặc đường tiếp nhận hợp lệ.
- **Hành vi phụ thuộc trạng thái.** Cùng input và cùng NPC có thể dẫn đến hành vi khác khi điều kiện liên quan thay đổi. So sánh action, có tham gia hay không, đích, sự kiện và delta cùng với lời thoại.
- **Hiểu tình huống có căn cứ.** Ngữ cảnh và văn hóa ảnh hưởng đến cách đọc tình huống. Động cơ, cảm xúc, hành vi, bằng chứng và quyền đồng thuận giữ ý nghĩa riêng.
- **Hậu quả bền vững.** Các thay đổi hợp lệ tồn tại qua lượt, khởi động lại và chuyển nhánh. Retry và rollback giữ đúng mốc gốc và cô lập các khả năng.
- **Tiếng Việt tự nhiên.** Xưng hô theo từng cặp và quan hệ, giọng riêng, biết xử lý hàm ý, đùa và mỉa mai trong ngữ cảnh.
- **Thế giới sống và tình tiết tự phát.** NPC có thể tạo ra hành động và tương tác ngoài yêu cầu trực tiếp của người chơi. Tiến trình diễn ra theo thời gian mô phỏng hợp lệ. Hoạt động có thể quan sát sau đó qua hệ quả.

## Phạm vi MVP đề xuất để nghiệm thu

Một thế giới nhỏ kiểu lớp đại học với khoảng ba NPC có giọng, lịch, thông tin riêng và mục tiêu khác nhau. Người chơi quan sát, di chuyển, nói, thực hiện hành động đơn giản và đợi. Trong ít nhất một generation, NPC thứ nhất tự khởi phát, NPC thứ hai thực sự tiếp nhận kết quả và phản ứng bằng micro-turn tiếp theo. Hậu quả có thể được chứng kiến hoặc khám phá hợp lệ. Đối chứng cùng input trên hai trạng thái, rồi thử hậu quả qua retry, nhánh và mở lại. Đo trên world mới với thoại, lựa chọn và kết thúc do lượt chơi tạo ra. Adventure và Story có thể dùng text, CSS, SVG và icon.

Giá trị MVP nằm ở đường chơi này. Hạ tầng phân tán, HA, marketplace, tối ưu hóa quy mô, asset, âm thanh, animation, gameplay nâng cao và framework kiểm thử mới thuộc các ưu tiên phát triển sau khi đã nghiệm thu trải nghiệm cốt lõi.

## Các quyết định cần Product Owner xác nhận

| Quyết định | Bằng chứng và hệ quả |
| --- | --- |
| Model và policy dùng kết quả | Ba primitive đã có ngữ nghĩa sản phẩm. Cần đo model thực tế rồi chọn model, vị trí gọi, cách kết hợp utility, ngưỡng, timeout và hành vi khi lỗi. Đặc tả lõi ghi Utility AI local; Level 9 mô tả model riêng. [Level 9](docs/10-LEVEL9-UX-UI-PRESENTATION.md#phần-iv--kiến-trúc-tổng-thể) · [Đề xuất tích hợp](DEVELOPMENT_PRIORITIES.md#đề-xuất-action-queue-và-decision-model) |
| Biên giới cách ly inference với hai lượt text | Đặc tả ACC thừa nhận request nhiều NPC có thể lẫn thông tin. Cần xác nhận dữ liệu nào được phép vào request dùng chung, tiêu chuẩn kiểm chứng từng speaker và hành vi khi không xác minh được quyền công bố. [ACC](docs/09-LEVEL8-ADVANCED-CONTEXT-CONTROL.md#7-authority-và-conflict-resolution) |
| Nhịp mô phỏng và hành động ngoài cảnh | Phản ứng trong cùng generation là yêu cầu. Cần chọn giới hạn số bước, thời gian mô phỏng và phạm vi hoạt động ngoài cảnh, cùng chính sách khi hàng đợi còn việc hợp lệ lúc generation dừng. [Lifecycle](docs/02-ARCHITECTURE-AND-LIFECYCLE.md) · [Đề xuất tích hợp](DEVELOPMENT_PRIORITIES.md#đề-xuất-action-queue-và-decision-model) |
| Ý nghĩa của lời hứa và giới hạn của Expression | Cần chốt khi nào lời hứa trở thành cam kết được theo dõi, ai được thực hiện hậu quả và cách biểu đạt ý định chưa có hành động tương ứng. [Hợp đồng và validation](docs/02-ARCHITECTURE-AND-LIFECYCLE.md#chặng-05--gemma-expression-expression) |
| Thought, OOC và nghĩa mặc định của nút thử lại | Thiết kế có kho thought owner-only và quyền tác giả qua OOC; runtime bỏ thought khỏi save và OOC trong lượt chơi không sửa state. Thiết kế chọn Full Retry mặc định; Workbench chọn Expression khi có plan. Cần chốt riêng trải nghiệm xem lại thought, cách author chỉnh world có chủ đích, và tác vụ mà nút retry mặc định cam kết thực hiện. [Lifecycle](docs/02-ARCHITECTURE-AND-LIFECYCLE.md#chặng-01--input--authority-engine-input) · [Workbench](web/components/workbench.tsx#L711) |
| Thành phần của MVP và tiêu chí live | Release A trong Level 9 gồm cả Creator Studio và tiêu chí UI rộng. Yêu cầu mới ưu tiên world sống trước. Cần chốt world đánh giá, bộ đối chứng, ngưỡng chất lượng tiếng Việt, ngân sách, profile và quyền dùng backend thử nghiệm riêng. [Release A](docs/10-LEVEL9-UX-UI-PRESENTATION.md#22-release-a--mvp-definition-of-done) · [Pilot 0.7](docs/0.7-dialogue-pilot.md) |

Khi đặc tả khác nhau, ghi cả hai và tác động đến hành vi trước khi đề xuất thay đổi. [Sai lệch đang mở](SPEC_DEVIATIONS.md)
