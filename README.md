# RP Engine V0.8

V0.8 khôi phục lượt từ đầu nếu timeout xảy ra trước khi lập kế hoạch thoại. Khi đã lưu kế hoạch, người chơi có thể thử lại riêng bước viết thoại. [Kiểm thử phục hồi và nâng cấp save](docs/14-V08-RECOVERY.md)

[Báo cáo nghiệm thu mốc v0.7](docs/13-V07-ACCEPTANCE.md) ghi kết quả pilot live trên hai world, kiểm thử cảnh nhiều nhân vật và các tiêu chí còn chờ đối soát.

Vertical slice nhập vai tiếng Việt chạy cục bộ. Bản hiện tại gồm giao diện Adventure và Story, phân quyền Player/Author/Debug, bản đồ và nhật ký, Creator Studio, ACC, Cognitive Knowledge, Hybrid RAG và Living World DES. Trạng thái từng hạng mục server và client được ghi trong ma trận đối chiếu. [Ma trận nghiệm thu V1](docs/12-INDEPENDENT-ACCEPTANCE-MATRIX.md) · [Lộ trình](docs/05-TESTING-BENCHMARKS-AND-ROADMAP.md) · [Kế hoạch nền V0.1](docs/11-V01-IMPLEMENTATION.md).

## Tính năng qua các phiên bản

### V0.6 (Level 9: Client Presentation & Creator Studio)
- **Dual Presentation (`Adventure` ↔ `Story`) & 3-tier Visibility (`presentation.py`):** chuyển mượt giữa bảng điều khiển thám hiểm `#10151E` và chế độ đọc tiểu thuyết `#211814` với `0` API call; backend lọc chặt dữ liệu ở `player` / `author` / `debug` (`GET /api/v1/sessions/{id}/presentation?scope=...`).
- **Tương tác thế giới & Hành động gợi ý (`world-views.tsx`):** Bản đồ SVG nối phòng bấm di chuyển qua engine (không teleport), Đồ thị quan hệ, Quest Checklist, Memory Album và gợi ý hành động `0` LLM call, cùng tùy chọn TTS trình duyệt & Portrait fallback.
- **Creator Studio (`creator-studio.tsx`, `worlds.py`):** tạo, xuất/xóa thế giới riêng vào thư mục cục bộ (`POST/DELETE /api/v1/worlds`, `RP_CUSTOM_WORLDS_DIR`), nhập `char-v2`/`world-v2` JSON, đổi tên phiên và chọn model Cognition, Expression. Gói cục bộ có bản xem trước, phiên bản, SHA-256 và tải JSON trong tab **Cộng đồng & Xuất bản**. Gói xuất chỉ chứa dữ liệu thiết kế thế giới và tham chiếu tài nguyên công khai.

### V0.5 (Level 8: Advanced Context Control — ACC)
- **Unified Injection Registry & Presets (`acc.py`, `data/acc/presets.json`):** hợp nhất Lorebook, Author's Note, Style, Example Dialogue theo 3 mức (`automatic` mặc định tắt, `advanced`, `expert`), kiểm tra an toàn chống code execution/ReDoS và phân tách trust boundary `untrusted_data` (`allow_core_prompt_override: false`).
- **Typed Trigger Evaluator & Compiler 2 chặng (`0` LLM call phụ trợ):** hỗ trợ `always`, `keyword`, `regex`, `semantic`, `entity`, `location`, `emotion`, `activity`, `speaker` và `recursive` có visited set/giới hạn độ sâu; ngân sách tùy chọn (`1,000` Cognition / `800` Expression) nằm hoàn toàn trong ngân sách tổng.
- **Branch-Scoped Persistence & Local Prompt Inspector:** bảng SQLite `acc_branch_states` sao chép theo Copy-on-Fork, `POST /api/v1/sessions/{id}/acc/preview` (0 LLM call, ẩn dữ liệu bí mật theo góc nhìn), vô hiệu hóa checkpoint S1/S2 khi sửa Cognition ACC (`recompile_acc`).

### V0.4 (Level 7: Cognitive Knowledge & Interpretation Engine)
- **Kho tri thức ngữ dụng tiếng Việt (`rp_engine/data/knowledge/`, `knowledge.py`):** 120 bản ghi `vi-VN` được duyệt (`culture_vi`, `situations`, `psychology`, `procedures`, `contrastive_examples`), phân tách rạch ròi `scope=simulator_reference` khỏi ký ức nhân vật và `world_truths`.
- **BoundaryResolver & Epistemic Policy (`epistemic_and_agency_v1`):** tách biệt sắc thái thể loại (`slice_of_life`, `romance_slice_of_life`, `drama`, `comedy`, `mystery`, `horror`, `fantasy`) khỏi quyền đồng thuận vật lý (`genre_is_not_permission`, `observed_emotion_is_not_permission`); hỗ trợ đổi thể loại theo phiên qua `POST /api/v1/sessions/{id}/genre` và tra cứu trạng thái `GET /api/v1/knowledge/status`.
- **Cognitive Knowledge Router & Appraisal Reducer:** truy xuất theo ACL với `reference_token_budget <= 1,200` (nằm trong ngân sách Cognition `8,000` token, 0 LLM call phụ trợ) và bộ kiểm thử Level 7 `16` danh mục + Ablation (`tests/cognitive_knowledge/`).

### V0.3 (V0.3a + V0.3b)
- **Đa thế giới & Character Packs (`worlds.py`):** tích hợp sẵn `Ngôi nhà chung` (`house.json`) và `Quán cà phê chiều mưa` (`worlds/cafe_rain.json`), hỗ trợ nạp thêm gói JSON từ `RP_WORLDS_DIR` và API `GET /api/v1/worlds`.
- **Vật phẩm, âm lượng & NPC Agency:** hỗ trợ `take`/`drop`/`use` (nhặt chìa khóa mở cửa khóa), `interact` (`resolve_physical_agency` để NPC từ chối tiếp xúc ép buộc), và nhận thức `whisper` / `normal` / `shout` + trạng thái `awake` / `busy` / `sleeping`.
- **Hybrid Memory RAG & nén ký ức dài hạn:** FTS5 BM25 và sqlite-vec lưu trong SQLite theo nhánh và NPC, gộp kết quả bằng RRF. ACL xác định corpus của từng NPC trước khi xếp hạng. Mặc định dùng E5-small ONNX INT8 384 chiều từ cache, với fallback hash cục bộ 256 chiều. `Context Budget Manager (L0–L4)` và `compress_old_memories` quản lý bộ nhớ dài hạn.
- **Living World DES & Chuỗi niềm tin (`Provenance`):** lịch hoạt động và cơ hội trong cảnh tiến triển theo `World Clock` với 0 LLM call. Attention lọc kích thích theo tầm nhận biết và chú ý của NPC. Thế giới có thể cho phép khám phá thực thể theo vùng. `EntityProposal` đi qua bước Cognition hiện có, được kiểm duyệt và lưu theo nhánh. Thói quen, trait, quan hệ, niềm tin và cảm xúc cập nhật theo nhịp riêng, với Core Identity ổn định.
- **Quản lý phiên, 3 chế độ Retry & Benchmark:** `GET/DELETE /api/v1/sessions`, `export`/`import`, thử lại theo chế độ `expression` (S2), `decision` (S1) hoặc `full` (S0), cùng các ca kiểm thử mô phỏng và báo cáo benchmark offline.

### V0.2
- **Nhập tự do (`ADR-006`):** tách `*hành động*`, `"lời nói"`, cử chỉ (`emote`), đóng/mở/đẩy cửa tự nhiên theo thứ tự và lọc bỏ `(...)` cục bộ trước cả 2 LLM.
- **Live Inspector & Retry lịch sử:** theo dõi vị trí, cảm xúc, niềm tin, câu hỏi mở, ký ức và trace quyết định; thử lại từ các lượt trước theo nhánh.

## Chạy offline (mặc định)

Yêu cầu: Python 3.11+, Node.js 20.9+ và npm. Chạy các lệnh từ thư mục dự án. Terminal 1:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python -m uvicorn rp_engine.api:app --host 127.0.0.1 --port 8000
```

Terminal 2:

```bash
cd web
npm ci
npm run dev
```

Mở [Workbench](http://127.0.0.1:3000). SQLite nằm ở `.runtime/rp.sqlite3` mặc định. UI dùng backend `127.0.0.1:8000`; nếu port bận, có thể chọn `--port 8071` cho Uvicorn và khởi chạy UI bằng `RP_BACKEND_URL=http://127.0.0.1:8071 npm run dev -- --port 3071`. **Chạy đúng một backend worker, bind loopback; phiên bản này không phải dịch vụ Internet hay multi-user.**

## Chọn model trong Creator Studio

Mở **Creator Studio → Cấu hình Model**, chọn model **Cognition** và **Expression**, rồi bấm **Lưu cấu hình model**. Máy chủ kiểm tra cả hai ID theo danh sách của từng vai trò và lưu cặp ID vào SQLite tại `RP_DB_PATH`. Lựa chọn dùng chung cho mọi phiên trên máy chủ và được khôi phục khi khởi động lại với cùng cơ sở dữ liệu. `RP_COGNITION_MODEL` và `RP_EXPRESSION_MODEL` là cấu hình khởi tạo nếu cơ sở dữ liệu chưa có lựa chọn.

Lượt mới dùng cặp model đang lưu tại thời điểm tiếp nhận. Lượt đang xử lý giữ cặp model đã chụp khi tiếp nhận. Thử lại dùng cấu hình hiện hành cho các chặng được chạy lại, còn kế hoạch và checkpoint được tái sử dụng theo chế độ retry. Khi model mới thiếu mức reasoning đặt trong môi trường, Cognition dùng `auto`. Chế độ `mock` ghi model đã chọn vào trace mô phỏng và chạy cục bộ. Chế độ `live` dùng OpenRouter cho cả hai chặng theo mặc định.

`GET` và `POST /api/v1/models/profiles` yêu cầu mức `author` trở lên theo `RP_MAX_CLIENT_SCOPE` và đi qua proxy cùng origin. `POST` nhận `cognition_model`, `decision_model` và `expression_model`. Client cũ bỏ trường Decision sẽ giữ lựa chọn đã lưu. Trình duyệt nhận tên adapter và trạng thái cấu hình khóa từ backend.

## Chạy với model thật (opt-in, có thể tính phí)

```bash
.venv/bin/python -m pip install -e '.[live,test]'
cp .env.example .env
# Sửa .env để đặt RP_MODE=live và OPENROUTER_API_KEY.
.venv/bin/python -m uvicorn rp_engine.api:app --host 127.0.0.1 --port 8000 --env-file .env
```

- **Cognition:** `RP_COGNITION_MODEL=z-ai/glm-5.3-flash` là cấu hình thử đầu tiên. Có thể đổi sang `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `deepseek/deepseek-v4.1-flash-1017`; `RP_COGNITION_ROUTE` có thể pin một route OpenRouter.
- **Decision** dùng `RP_DECISION_MODEL=typesafe/jev-1.14` mặc định hoặc `cloudflare/clef-flash`. Action Queue gom câu hỏi theo cùng NPC và perception snapshot. Decision được đếm riêng khỏi hai chặng sinh văn bản. `RP_DECISION_TIMEOUT_SECONDS` và `RP_MAX_DECISION_REQUESTS` mặc định đều là 8.
- **Writer** dùng `RP_EXPRESSION_MODEL=google/gemma-4-31b-it` mặc định hoặc `google/gemma-4-26b-a4b-it`. ID Gemma cũ vẫn hợp lệ cho cấu hình và save. Thí nghiệm trực tiếp dùng `RP_EXPRESSION_PROVIDER=google_ai_studio` và khóa dành riêng cho nhánh đó.
- **Reasoning:** `RP_COGNITION_REASONING=auto` để provider tự chọn. GLM-5.3-Flash hỗ trợ `low`, `medium`, `high` (khuyến nghị `medium` ở chế độ live để giới hạn độ trễ suy luận; OpenRouter từ chối `off`). GPT-OSS cho phép `low`, `medium`, `high`; DeepSeek cho phép `off`.
- **Output:** `RP_COGNITION_OUTPUT=json` / `RP_EXPRESSION_OUTPUT=json` mặc định. `RP_PROVIDER_TIMEOUT_SECONDS` mặc định 30 giây (khuyến nghị 35 giây khi live); `RP_GENERATION_DEADLINE` mặc định 65 giây toàn lượt.

## Kiểm thử & Benchmark

### Hai môi trường Python sạch

Cài phụ thuộc từ PyPI hoặc từ wheelhouse đã chuẩn bị cho hệ điều hành và phiên bản Python đang dùng. Sau bước cài đặt, cả hai bộ test chạy offline với SQLite cục bộ và dữ liệu đi kèm repo.

| Extra | Phạm vi |
|---|---|
| `test` | Engine, API mock, SQLite/Vec, fallback khi thiếu model ONNX và benchmark mock. Pytest báo skip các bài cần SDK hoặc FastEmbed. |
| `test-full` | Toàn bộ bộ cơ bản, hai SDK provider qua `httpx.MockTransport`, và nhánh FastEmbed qua fixture embedding cục bộ. |

Windows PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m pytest -q -rs

py -3.11 -m venv .runtime/venv-test-full
.\.runtime\venv-test-full\Scripts\python.exe -m pip install -e ".[test-full]"
.\.runtime\venv-test-full\Scripts\python.exe -m pytest -q -rs
.\.runtime\venv-test-full\Scripts\python.exe -m ruff check rp_engine tests scripts
```

macOS/Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python -m pytest -q -rs

python3 -m venv .runtime/venv-test-full
.runtime/venv-test-full/bin/python -m pip install -e '.[test-full]'
.runtime/venv-test-full/bin/python -m pytest -q -rs
.runtime/venv-test-full/bin/python -m ruff check rp_engine tests scripts
```

Các test SDK dùng khóa giả. Bài test ONNX kiểm tra chọn adapter, tiền tố query/passage, cache và truy xuất bằng fixture.

### Embedding cục bộ và index ký ức

`RP_EMBEDDING_MODE=onnx` là mặc định. Để bật E5-small 384 chiều, cài `.[onnx]` hoặc `.[test-full]`, tải trọng số vào cache một lần khi có mạng rồi đặt `FASTEMBED_CACHE_PATH=.runtime/embedding-cache` trong môi trường backend. Chạy lệnh dưới đây với Python của venv. [Bản ONNX INT8 của E5-small](https://huggingface.co/Xenova/multilingual-e5-small/blob/main/onnx/model_quantized.onnx)

```text
python -c "from huggingface_hub import snapshot_download; snapshot_download('Xenova/multilingual-e5-small', cache_dir='.runtime/embedding-cache', allow_patterns=['*.json','onnx/model_quantized.onnx'])"
```

Nếu thiếu SDK hoặc trọng số, backend dùng vector hash cục bộ 256 chiều. Chọn `RP_EMBEDDING_MODE=local` để dùng profile hash trực tiếp. `GET /api/v1/config/policies` hiển thị profile yêu cầu, profile phát hiện được và lý do fallback. `metrics.memory_retrieval` trong kết quả generation ghi provider, model, số chiều và đường đọc hoặc đồng bộ thực tế.

`RP_EMBEDDING_MODE=google` chỉ dùng cho thí nghiệm adapter trực tiếp và cần khóa Google riêng. Cấu hình chuẩn giữ embedding cục bộ trong khi các vai trò inference từ xa dùng gateway OpenRouter.

Index được tạo hoặc đồng bộ khi một NPC truy xuất ký ức từ checkpoint. Snapshot vẫn là dữ liệu gốc cho fork, retry, import và database cũ. Index giữ mỗi corpus theo nhánh/NPC, tái sử dụng qua restart và cập nhật khi có thay đổi nội dung, quyền đọc hoặc profile embedding.

### Benchmark offline

Chạy từ thư mục gốc với Python trong venv.

```bash
.venv/bin/python -m scripts.benchmark --inprocess
.venv/bin/python -m scripts.benchmark --ablation --runs 1 --blind-output .runtime/benchmark-blind.json
.venv/bin/python -m scripts.benchmark_knowledge
.venv/bin/python -m scripts.benchmark_rag --embedding local
```

```powershell
.\.venv\Scripts\python.exe -m scripts.benchmark --inprocess
.\.venv\Scripts\python.exe -m scripts.benchmark --ablation --runs 1 --blind-output .runtime/benchmark-blind.json
.\.venv\Scripts\python.exe -m scripts.benchmark_knowledge
.\.venv\Scripts\python.exe -m scripts.benchmark_rag --embedding local
```

`benchmark_knowledge` dùng truy vấn giữ riêng ở `tests/cognitive_knowledge/retrieval_cases.json`. Tập nhỏ hiện truy xuất đúng 4/4 nhãn tiếng Anh và 3/4 nhãn tiếng Việt trong top 3. Truy vấn tiếng Việt về hoãn lịch lịch sự chưa trả về ID mục tiêu. Hai ca âm tính đều giữ đúng bộ lọc metadata. Điểm chấm đối thoại của người đánh giá đang chờ.

Ablation chạy cùng 9 lượt cho cả 5 cấu hình Core và 5 cấu hình Level 7, mỗi lượt tối đa 2 lần gọi model. Các đối chứng model-only dùng snapshot thế giới ban đầu và ghi nhận `model_output`. Level 7 chạy qua API in-process với ACL và Boundary Resolver luôn hoạt động. Cấu hình B–D khớp từ khóa trên từng nhóm bản ghi đã duyệt. Cấu hình E và Core 5 dùng chung runtime đầy đủ. Bộ case gồm kịch bản vàng, cách ly sau cửa khóa, vật phẩm và agency tại quán cà phê, cùng các câu kiểm thử ngữ dụng tiếng Việt giữ riêng dưới `tests/cognitive_knowledge/`.

JSON báo cáo 7 chỉ số gồm lỗi nhận thức, sai trạng thái, đảo ý định, sai xưng hô, độ trễ, token và chi phí, cùng điểm chất lượng lời thoại do người chấm. Báo cáo kèm mẫu số, profile từng stage, trace thành phần và kết quả từng lượt. Token ước lượng trong mock nằm ở trường riêng với usage do provider báo. Chi phí còn thiếu có giá trị `null` và được tính trong `unknown_cost_calls`. `--blind-output` xuất file lời thoại để người đọc chấm độc lập. Điểm chất lượng lời thoại ở trạng thái `pending`. `first_attempt_commit_rate` và lỗi diễn giải có nhãn nằm trong `diagnostics`.

Để đo backend thật đã chạy trên loopback, dùng `python -m scripts.benchmark --port 8071 --allow-live`. Lệnh `--ablation` hỗ trợ chế độ mock.

Chạy `python -m scripts.benchmark_rag --embedding local` để so truy xuất tạm thời và SQLite bền vững trên cùng 61 ký ức. Dùng `--embedding onnx` với cache đã chuẩn bị để đo E5-small. Báo cáo tách lần đồng bộ lạnh, lần đọc index đã có, top-5 và lỗi ACL.

### Build giao diện và Browser E2E

```bash
cd web
npm ci
npm run build
npx playwright install chromium
npm run test:e2e
```
