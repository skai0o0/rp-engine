# RP Engine V0.1

Vertical slice nhập vai tiếng Việt, local-first: một người chơi, Alice/Bella/Celine, SQLite và Workbench hai cột. [Kế hoạch và giới hạn](docs/11-V01-IMPLEMENTATION.md) · [Model Profiles](docs/06-ADR.md#adr-002-thu-gọn-llm-provider-về-openrouter--google-ai-studio--mockadapter).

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

Mở [Workbench](http://127.0.0.1:3000). Dùng cảnh mẫu; trong một lượt có thể xếp **mở cửa → di chuyển → nói**. Cảnh cửa khóa cho thấy hành động sau thất bại không có hiệu lực. Giao diện chỉ đọc lời thoại đã commit; dùng retry để tạo nhánh mới từ kế hoạch đã khóa. SQLite nằm ở `.runtime/rp.sqlite3` mặc định. UI dùng backend `127.0.0.1:8000`; nếu port bận, có thể chọn `--port 8071` cho Uvicorn và khởi chạy UI bằng `RP_BACKEND_URL=http://127.0.0.1:8071 npm run dev -- --port 3071`. **Chạy đúng một backend worker, bind loopback; phiên bản này không phải dịch vụ Internet hay multi-user.**

## Chạy với model thật (opt-in, có thể tính phí)

```bash
.venv/bin/python -m pip install -e '.[live,test]'
cp .env.example .env
# Sửa .env: đặt RP_MODE=live và nhập key project cho cả hai provider.
.venv/bin/python -m uvicorn rp_engine.api:app --host 127.0.0.1 --port 8000 --env-file .env
```

- **Cognition:** `RP_COGNITION_MODEL=z-ai/glm-5.3-flash` là cấu hình thử đầu tiên. Có thể đổi sang `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `deepseek/deepseek-v4.1-flash-1017`; `RP_COGNITION_ROUTE` có thể pin một route OpenRouter. Qwen4 là backlog.
- **Writer:** `RP_EXPRESSION_MODEL=gemma-4-31b-it` (mặc định) hoặc `gemma-4-26b-a4b-it`.
- **Reasoning:** `RP_COGNITION_REASONING=auto` để provider tự chọn. GPT-OSS cho phép `low`, `medium`, `high`; DeepSeek cho phép `off`; GLM giữ `auto` cho đến khi route được xác nhận hỗ trợ điều khiển riêng. Không có `temperature` chung cho Cognition.
- **Output:** `RP_COGNITION_OUTPUT=json` / `RP_EXPRESSION_OUTPUT=json` mặc định. `tool` là chế độ thay thế được cấu hình trước khi chạy, không phải fallback tự động. Model trả arguments kết thúc bước; ứng dụng không thực thi tool do model chọn.
- Chỉ đọc `OPENROUTER_API_KEY` và `GOOGLE_AI_STUDIO_API_KEY` ở backend. `RP_PROVIDER_TIMEOUT_SECONDS` mặc định 30 giây mỗi provider; `RP_GENERATION_DEADLINE` mặc định 65 giây toàn lượt. Không gửi key, chain-of-thought hay raw provider payload xuống trình duyệt.

## Kiểm thử

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check rp_engine tests scripts
# Nếu backend đang chạy:
.venv/bin/python scripts/pilot.py
# Production build giao diện:
(cd web && npm run build)
# Browser regression, khi backend và Workbench đang chạy:
(cd web && npx playwright install chromium && npm run test:e2e)
```

`pilot.py` chạy Golden ba lượt với dữ liệu mẫu và không tự retry. Với backend live, script yêu cầu `--allow-live` rõ ràng. Kết quả mock không xác nhận SLA, chi phí live hay chất lượng ngữ nghĩa. Cần đo endpoint thật và tập tình huống tiếng Việt giữ lại trước khi tuyên bố đạt ≥90%, dưới 60 giây hoặc dưới `USD 0.003` mỗi lượt commit.
