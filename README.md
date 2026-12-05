# RP Engine V0.6

Vertical slice nhập vai tiếng Việt, local-first hoàn chỉnh (Level 1–9): Dual Presentation (`Adventure Mode` `#10151E` ↔ `Story Reading Mode` `#211814`), 3-tier Visibility Resolver (`Player` / `Author` / `Debug`), Bản đồ vị trí tương tác, Đồ thị quan hệ & Nhật ký mục tiêu/ký ức, Creator Studio (`World/Character Editor` + `char-v2`/`world-v2` Importer + Model Profiles Viewer), Level 8 ACC, Level 7 Cognitive Knowledge (`120` bản ghi `vi-VN`), Hybrid RAG và Living World DES. [Kế hoạch nền V0.1](docs/11-V01-IMPLEMENTATION.md) · [Lộ trình](docs/05-TESTING-BENCHMARKS-AND-ROADMAP.md).

## Tính năng qua các phiên bản

### V0.6 (Level 9: Client Presentation & Creator Studio)
- **Dual Presentation (`Adventure` ↔ `Story`) & 3-tier Visibility (`presentation.py`):** chuyển mượt giữa bảng điều khiển thám hiểm `#10151E` và chế độ đọc tiểu thuyết `#211814` với `0` API call; backend lọc chặt dữ liệu ở `player` / `author` / `debug` (`GET /api/v1/sessions/{id}/presentation?scope=...`).
- **Tương tác thế giới & Hành động gợi ý (`world-views.tsx`):** Bản đồ SVG nối phòng bấm di chuyển qua engine (không teleport), Đồ thị quan hệ, Quest Checklist, Memory Album và gợi ý hành động `0` LLM call, cùng tùy chọn TTS trình duyệt & Portrait fallback.
- **Creator Studio (`creator-studio.tsx`, `worlds.py`):** tạo, xuất/xóa thế giới riêng vào thư mục cục bộ (`POST/DELETE /api/v1/worlds`, `RP_CUSTOM_WORLDS_DIR`), nhập `char-v2`/`world-v2` JSON, đổi tên phiên (`POST /sessions/{id}/rename`), và xem Model Profiles (`GET /api/v1/models/profiles`, không lộ API key).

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
- **Hybrid Memory RAG (`FTS5 + Semantic/RRF`) & Nén ký ức dài hạn:** truy xuất đồng thời FTS5 BM25 + vector ngữ nghĩa 256 chiều (hoặc opt-in Google Embedding `RP_EMBEDDING_MODE=google`) gộp RRF với tiền lọc Knowledge ACL, kèm `Context Budget Manager (L0–L4)` và `compress_old_memories` cho phiên >100 lượt.
- **Living World DES & Chuỗi niềm tin (`Provenance`):** sự kiện nền và mục tiêu NPC tiến triển theo `World Clock` với 0 LLM call; niềm tin lưu `source_chain` và kiểm chứng mâu thuẫn với `world_truths`.
- **Quản lý phiên, 3 chế độ Retry & Benchmark:** `GET/DELETE /api/v1/sessions`, `export`/`import`, thử lại theo chế độ `expression` (S2), `decision` (S1) hoặc `full` (S0), cùng trọn bộ `15/15 Simulation Test Suite` và `scripts/benchmark.py` (7 chỉ số).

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

## Chạy với model thật (opt-in, có thể tính phí)

```bash
.venv/bin/python -m pip install -e '.[live,test]'
cp .env.example .env
# Sửa .env: đặt RP_MODE=live và nhập key project cho cả hai provider.
.venv/bin/python -m uvicorn rp_engine.api:app --host 127.0.0.1 --port 8000 --env-file .env
```

- **Cognition:** `RP_COGNITION_MODEL=z-ai/glm-5.3-flash` là cấu hình thử đầu tiên. Có thể đổi sang `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `deepseek/deepseek-v4.1-flash-1017`; `RP_COGNITION_ROUTE` có thể pin một route OpenRouter.
- **Writer:** `RP_EXPRESSION_MODEL=gemma-4-31b-it` (mặc định) hoặc `gemma-4-26b-a4b-it`.
- **Reasoning:** `RP_COGNITION_REASONING=auto` để provider tự chọn. GLM-5.3-Flash hỗ trợ `low`, `medium`, `high` (khuyến nghị `medium` ở chế độ live để giới hạn độ trễ suy luận; OpenRouter từ chối `off`). GPT-OSS cho phép `low`, `medium`, `high`; DeepSeek cho phép `off`.
- **Output:** `RP_COGNITION_OUTPUT=json` / `RP_EXPRESSION_OUTPUT=json` mặc định. `RP_PROVIDER_TIMEOUT_SECONDS` mặc định 30 giây (khuyến nghị 35 giây khi live); `RP_GENERATION_DEADLINE` mặc định 65 giây toàn lượt.

## Kiểm thử & Benchmark

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check rp_engine tests scripts
# Benchmark 7 chỉ số offline (hoặc --port 8071 --allow-live nếu đo live):
.venv/bin/python scripts/benchmark.py --inprocess
# Production build giao diện & Browser E2E:
(cd web && npm run build && npx playwright install chromium && npm run test:e2e)
```
