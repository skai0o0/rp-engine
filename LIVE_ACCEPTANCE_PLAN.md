# Nghiệm thu live · Ca trực phòng đọc

Product Owner đã duyệt phạm vi và ngân sách. Đợt live hoàn tất sau khi các kiểm tra offline đạt. Báo cáo, ledger chi phí và SQLite phiên nằm trong `.runtime/reading-room-acceptance/`. Đây là đợt riêng với pilot Decision Model trước đó.

## Phiên thử

- Tạo world mới từ [Buổi trực phòng đọc](scripts/fixtures/rp_live_reading_room.yaml) trong thư mục world riêng. Tạo SQLite mới cho lần nghiệm thu và bàn giao session đã chơi, cùng đường mở Workbench. World có nhân vật, mục tiêu, vật thể và lịch. Lời thoại do model sinh trong lượt. World không chứa preset thoại hoặc preset phản ứng.
- OpenRouter dùng khóa hiện có cho Cognition `z-ai/glm-5.3-flash`, Decision `typesafe/jev-1.14`, và Expression `google/gemma-4-31b-it`. Dùng tiếng Việt nguyên bản trong perception snapshot. Clef-flash vẫn chọn được trong Model Settings.
- Chơi tối đa sáu lượt tự nhiên. Gồm người chơi đặt câu hỏi cho một NPC, thao tác vật thể hoặc di chuyển, để NPC có cơ hội hành động và phản ứng khi lịch bàn giao tới hạn. Dành tối đa hai generation cho retry hợp lệ. Lịch và preconditions quyết định khi nào sự kiện xuất hiện. Tiêu chí kiểm tra là hệ quả, witnesses và quan hệ nhân quả, không cố định lời thoại hay buộc NPC chọn Yes.
- Kiểm tra từng pipeline qua request ID, model, usage, cost, trace Decision và event ledger. Cùng generation có bằng chứng Cognition, Decision native và Expression. Kiểm tra riêng action của người chơi, hành động NPC tự khởi phát, phản ứng NPC, living event, giới hạn text và kiểm soát tri thức. Khi lỗi, đối chiếu version và event ledger trước khi dùng lượt retry đã dự phòng.

## Ngân sách đề xuất

Tối đa **8 generation**, **16 text calls**, **32 Decision requests** và **0,15 USD** tiền inference. Mỗi generation tối đa 8 micro-turn và 4 Decision requests trong đợt này. Chặn trước mỗi lần gửi bằng giới hạn lượt và ngân sách đã giữ. Áp trần route theo bảng dưới, chặn ngoài model và endpoint đã duyệt. Tính số byte UTF-8 của payload cộng dự phòng framing để giữ ngân sách input bảo thủ. Mọi request lỗi đã dispatch vẫn nằm trong sổ. Không tự đổi model hoặc gọi lại khi transport lỗi.

| Model | Số lần tối đa | Dự phòng input / output mỗi lần | Trần giá input / output theo triệu token | Chi phí dự phòng |
| --- | ---: | ---: | ---: | ---: |
| GLM 5.3 Flash | 8 | 28.000 / 4.096 | 0,15 / 0,45 USD | 0,0484 USD |
| Gemma 4 31B IT | 8 | 28.000 / 4.096 | 0,20 / 0,60 USD | 0,0645 USD |
| Jev 1.14 | 32 | 4.000 / 0 tính phí | 0,042 / 0 USD | 0,0054 USD |

Tổng dự phòng khoảng **0,1183 USD**. Dừng nếu model, route, kích thước input, số attempts hoặc usage vượt mức trước khi tiếp tục. Chi phí báo theo OpenRouter `usage.cost`, kèm các request thiếu usage. Lượt chơi thêm sau nghiệm thu cần giới hạn riêng nếu vẫn dùng model live. [GLM](https://openrouter.ai/z-ai/glm-5.3-flash) · [Gemma](https://openrouter.ai/google/gemma-4-31b-it) · [Jev](https://openrouter.ai/typesafe/jev-1.14/)
