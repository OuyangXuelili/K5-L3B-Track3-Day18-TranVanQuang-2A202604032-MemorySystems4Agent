# Day 18 · Bộ nhớ hội thoại qua nhiều phiên

Trần Văn Quang · 2A202604032 · K5-L3B, Track 3

Trong dự án này, mình muốn trả lời hai câu hỏi: khi mở cuộc trò chuyện mới, trợ lý còn nhớ thông tin nào về người dùng? Khi cuộc trò chuyện kéo dài, nén lịch sử giúp giảm bao nhiêu token mà vẫn nhớ đúng?

## Phiên bản và môi trường

Bài chạy trên Windows 11 x64, Python 3.13.14, pytest 8.4.2, tabulate 0.9.0 và python-dotenv 1.0.1. Commit gốc của đề là `fab9df1fdb1654067011e421e7fe56078792d5dc`. Commit chứa code, test và log thực nghiệm là `c726fb0d7883d981360398bd72aa3b16f6163fbe`. SHA-256 của bộ bốn module và file test cá nhân tại lần đo offline cuối là `f258547e5174afd3a5f57ea4b968738496faebcfe58b44ebddbc88732c245955`. Cách tính là sắp đường dẫn tương đối theo tên, ghép lần lượt đường dẫn UTF-8, byte NUL, nội dung chuẩn LF và byte NUL. [Fork cá nhân](https://github.com/OuyangXuelili/K5-L3B-Track3-Day18-TranVanQuang-2A202604032-MemorySystems4Agent)

Chạy từ thư mục gốc, sau khi kích hoạt môi trường Python riêng cho core.

```powershell
python -m pip install -r lab/config/requirements.txt
python lab/tools/check_frozen.py
python lab/tools/test_lab.py lab/tests/autograder -q
python lab/tools/test_lab.py lab/tests/student -q
python lab/tools/test_lab.py -q
python lab/src/benchmark.py
python lab/src/benchmark.py
```

## Bộ nhớ hoạt động thế nào?

**Trong một phiên.** Baseline gắn lịch sử với cặp `(user_id, thread_id)`. Mỗi lượt, agent đưa toàn bộ lịch sử và câu hỏi hiện tại vào prompt. Khi người dùng mở thread khác, Baseline trả lời thiếu thông tin. Hai người đặt cùng tên thread vẫn có lịch sử riêng. [BaselineAgent](../../lab/src/agent_baseline.py)

**Qua nhiều phiên.** Advanced lưu tám loại thông tin trong `User.md`, mỗi trường giữ một giá trị hiện hành. Đường dẫn hồ sơ dùng SHA-256 của user ID để tách cả hai ID chỉ khác chữ hoa, chữ thường. File dùng UTF-8 và được thay nguyên tử sau khi ghi xong. Mỗi lượt, agent lọc thông tin từ câu của người dùng rồi cập nhật hồ sơ trước khi tạo prompt. Khi mở lại chương trình, instance mới đọc được hồ sơ cũ. Test sử dụng dữ liệu giả lập và thư mục tạm. [UserProfileStore](../../lab/src/memory_store.py) · [AdvancedAgent](../../lab/src/agent_advanced.py)

**Khi hội thoại dài.** Advanced ước lượng kích thước summary và recent bằng `ceil(len(text.strip()) / 4)`, chuỗi rỗng cho 0. Khi vượt 600 token ước lượng và có hơn 4 message, agent nén phần cũ, giữ nguyên 4 message gần nhất. Summary kế thừa các trường đã biết và tối đa hai đoạn trích 70 ký tự. Prompt gồm system, hồ sơ nếu có, summary nếu có và recent có câu hỏi hiện tại. Ngưỡng 600 dùng để kích hoạt nén. Một message dài vẫn có thể vượt ngưỡng. [CompactMemoryManager](../../lab/src/memory_store.py)

**Đính chính và nhiễu.** Khi thử riêng với câu “Mình đang ở Huế, nhưng đó chỉ là câu đùa”, bộ tách ban đầu ghi đè nơi ở là Bắc Ninh. Test tái hiện được lỗi. Sau khi sửa, bộ tách xét mệnh đề rút lại trước khi ghi và vẫn xử lý mệnh đề đúng theo sau. Lỗi khác xuất hiện ở câu “Tôi sống tại Bảo Lộc chứ không còn sống ở Vinh”: phủ định chỉ áp dụng với Vinh. Bản sửa giữ Bảo Lộc. Cũng có test cho trường hợp chuyển nghề và chuyến công tác cùng xuất hiện trong một phiên. [Test hồi quy](../../lab/tests/student/test_agents.py)

## Benchmark offline

Mỗi tổ hợp agent và bộ dữ liệu bắt đầu bằng một thư mục tạm trống. Hai agent nhận cùng hội thoại, cùng thứ tự. Sau mỗi hội thoại, runner hỏi ngay từng câu recall trên một thread mới riêng, rồi mới chuyển sang hội thoại tiếp. Chỉ bước chấm được đọc `expected_contains`. Hai lần chạy trên state sạch cho output trùng nhau. [Runner](../../lab/src/benchmark.py) · [Output hai bộ dữ liệu](../../lab/results/benchmark.txt)

**Standard** gồm 10 hội thoại, 101 lượt huấn luyện và 14 câu recall.

| Agent | Token user + assistant | Token prompt tích lũy | Recall | Quality / 5 | Tăng hồ sơ (byte) | Lần compact |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2.194 | 13.481 | 0,000 | 0,000 | 0 | 0 |
| Advanced | 2.368 | 21.727 | 0,893 | 4,657 | 377 | 0 |

**Stress** gồm 1 hội thoại dài, 16 lượt huấn luyện và 3 câu recall.

| Agent | Token user + assistant | Token prompt tích lũy | Recall | Quality / 5 | Tăng hồ sơ (byte) | Lần compact |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2.517 | 21.534 | 0,000 | 0,000 | 0 | 0 |
| Advanced | 2.591 | 9.054 | 1,000 | 5,000 | 340 | 7 |

**Cách tính.** Cột token đầu cộng nội dung user và assistant một lần mỗi lượt. Cột prompt cộng toàn bộ nội dung được đưa vào mỗi lượt trước khi trả lời, kể cả system và lịch sử đã dùng ở các lượt trước. Cả hai tính cả câu recall bằng cùng estimator. Memory growth là tổng byte của các hồ sơ sau suite trừ trước suite. Compactions cộng số lần nén của mọi thread, kể cả thread recall. Token offline là ước lượng theo ký tự. [Hợp đồng phép đo](../../docs/contracts.md)

Câu trả lời và các chuỗi kỳ vọng được chuẩn hóa Unicode NFC, gộp khoảng trắng và chuyển bằng `casefold()`. Gọi `p` là tỷ lệ các chuỗi kỳ vọng phân biệt xuất hiện trong câu trả lời. Khi danh sách rỗng, `p = 0`. Recall bằng 1 khi khớp đủ, 0,5 khi khớp một phần, còn lại bằng 0. Quality bằng `4 × p + 1` nếu có ít nhất một chuỗi khớp và câu trả lời dài tối đa 60 từ, các trường hợp khác bằng `4 × p`. Mỗi câu có trọng số như nhau. Nếu thiếu dữ kiện, agent offline báo “Chưa có thông tin để trả lời.” [Hàm chấm](../../lab/src/benchmark.py)

**Phân tích.** Ở Standard, Advanced xử lý thêm 8.246 token prompt (+61,2%) vì hồ sơ được chèn nhiều lần trong các thread ngắn, chưa cần nén. Advanced đạt 12,5/14 điểm recall. Chẳng hạn yêu cầu trả lời bằng “bullet ngắn” có thể thay cụm sở thích cũ “ngắn gọn”, làm mất một chuỗi mong đợi. Ở Stress, 7 lần nén tiết kiệm 12.480 token prompt (58,0%) so với Baseline và Advanced vẫn trả lời đủ cả ba câu recall. Hồ sơ tăng lần lượt 377 và 340 byte. Hai số này chỉ đo dữ liệu trên đĩa, không bao gồm lịch sử và summary trong RAM.

**Giới hạn.** Câu trả lời sai nghĩa vẫn có thể chứa đúng từ khóa. Một cách diễn đạt tương đương có thể mất điểm. Bộ tách dựa trên mẫu tiếng Việt chỉ nhận một số cách phát biểu, còn summary có thể bỏ chi tiết không nằm trong tám trường. Cơ chế thay file nguyên tử tránh đọc trúng file viết dở. Lab chưa kiểm tra hai worker ghi đồng thời vào cùng hồ sơ. Stress có một hội thoại nên mức giảm 58,0% chỉ áp dụng cho đầu vào đã đo.

## Kiểm thử

| Ca kiểm tra cá nhân | Điều được kiểm tra |
|---|---|
| Đọc, ghi, sửa Markdown | Đếm byte UTF-8, sửa đúng một lần, tìm hụt trả False, hai ID khác hoa/thường được tách và đường dẫn nằm dưới thư mục profile |
| Kích hoạt compact | Giữ nguyên ba message gần nhất trong cấu hình test, còn tên đã dạy sau nhiều lần nén, thread thứ hai giữ nguyên |
| Recall qua phiên | Cùng tên thread ở hai user, đính chính nơi ở, Baseline quên khi đổi thread, Advanced đọc đúng sau khi tạo instance mới |
| Prompt trên thread dài | Tổng prompt khớp từng lượt, cả ba cấu hình nhớ tên, Advanced có nén xử lý ít prompt hơn cả Baseline và Advanced tắt nén |
| Hai test hồi quy | Câu đùa được rút lại, chuyển nghề, đi công tác và phủ định địa chỉ cũ |
| Hai test bonus | So hai ngưỡng confidence và so tắt/bật decay sau cùng số lượt |

Kết quả cuối là 27/27 autograder, 8/8 test cá nhân và 55/55 khi chạy toàn bộ, bao gồm 20 test hạ tầng. Checker xác nhận 39/39 file khóa trùng manifest. [Log core](../../lab/results/pytest-core.txt) · [Log test cá nhân](../../lab/results/pytest-student.txt)

## Ba bonus

**B1 · Ngưỡng ghi hồ sơ.** Câu có dấu hiệu do dự như “có lẽ” nhận confidence 0,5. Một phát biểu trực tiếp nhận 0,95. Khi hạ ngưỡng từ 0,7 xuống 0,4, hồ sơ mới nhận nơi ở thử nghiệm “Hội An”. Tên được khẳng định vẫn được lưu ở cả hai ngưỡng. Một suy đoán mới không ghi đè địa chỉ đã xác nhận. Đây là điểm quy ước theo mẫu câu, chưa hiệu chuẩn trên dữ liệu gán nhãn. [Đối chứng hai ngưỡng](../../lab/results/bonus-offline.txt)

**B2 · Hết hạn thông tin yếu.** Thông tin yếu đã qua ngưỡng nhận một bộ đếm lượt trong hồ sơ. Mặc định là 6. Nhắc lại thông tin sẽ đặt lại bộ đếm. Test hạ TTL xuống 3 để kiểm tra chính xác lượt hết hạn. Sau ba lượt tiếp theo của cùng user, trường địa chỉ biến mất ở TTL 3 và vẫn còn ở TTL 0 (tắt decay). Tên đã xác nhận vẫn còn. Chính sách xử lý *hồ sơ bền vững* nên câu gốc vẫn có thể nằm trong recent của phiên hiện tại. Cách này hạn chế suy đoán cũ nhưng có thể làm quên địa chỉ còn đúng nếu user ít nhắc lại. [Đối chứng hai TTL](../../lab/results/bonus-offline.txt)

**B3 · OpenAI thật.** Mỗi agent nhận cùng một phát biểu chứa tên giả lập “Hải Miên”, sau đó một instance mới hỏi tên ở thread khác. Baseline thiếu thông tin cả offline lẫn live. Advanced trả đúng tên ở cả hai chế độ. Bốn lần gọi `gpt-4o-mini` dùng tổng cộng 244 input token và 47 output token do provider trả về. Với giá dùng để ước tính là 0,15 USD/triệu input và 0,60 USD/triệu output, chi phí là 0,0000648 USD. Log live được lấy trước lần chỉnh riêng quy tắc phủ định nơi ở. Hội thoại live chỉ hỏi tên. Phép thử một tên giả lập chỉ kiểm tra được đường đi qua provider và khả năng đọc hồ sơ sau khi mở phiên mới. Mạng, model hoặc giá có thể thay đổi. [Log live](../../lab/results/bonus-live.txt) · [Giá OpenAI](https://openai.com/api/pricing/)

Để chạy lại bonus offline, dùng `python lab/tools/test_lab.py lab/tests/student -q -s -k "confidence_threshold or weak_memory_decay"`. Để chạy live, dùng một môi trường riêng có dependency core cùng `langchain-openai==1.8.5`. Cấp `OPENAI_API_KEY` qua biến môi trường, đặt `LLM_PROVIDER=openai`, `LLM_MODEL=gpt-4o-mini`, `LLM_TEMPERATURE=0`, `LAB_FORCE_OFFLINE=0` rồi chạy `python lab/src/benchmark.py --live-demo`. Mỗi câu trả lời OpenAI trong demo giới hạn 96 token sinh.

## Đối chiếu rubric

Đây là ước lượng **kỹ thuật** trên bản local. Coach quyết định điểm và tính hợp lệ của bài cá nhân. [Rubric](../../docs/RUBRIC.md) · [Quy định bài cá nhân](../../docs/RULES.md)

| Tiêu chí | Ước lượng | Căn cứ |
|---|---:|---|
| C1 · Estimator | 5/5 | Hai agent dùng cùng hàm và core test đạt |
| C2 · CRUD | 10/10 | Byte, sửa một lần, tách ID và bảo vệ đường dẫn đều được test |
| C3 · Compact | 15/15 | Bảo toàn recent và tên sau nhiều lần nén, giảm prompt trong đối chứng |
| C4 · Baseline | 10/10 | Tách thread, đo cả lượt hỏi lại, không ghi hồ sơ |
| C5 · Persistent recall | 14/15 | Đọc lại qua instance mới, đạt 12,5/14 ở Standard |
| C6 · Correction và nhiễu | 9/10 | Test câu đùa, địa điểm tạm thời, chuyển nghề và phủ định đạt; cách diễn đạt ngoài mẫu vẫn có thể sai |
| C7 · Chỉ số | 10/10 | Có đủ sáu cột và hai công thức chấm |
| C8 · Giao thức benchmark | 10/10 | State riêng và hai lần chạy ra cùng output |
| C9 · Test cá nhân | 5/5 | Đủ bốn ca chính và bốn test mở rộng |
| C10 · Báo cáo | 9/10 | Có hai bảng, phân tích, log và mã commit đã chạy |
| **Tổng bắt buộc** | **97/100** | Chỉ tính nội dung kỹ thuật |
| B1 · Confidence | 3/3 | So hai ngưỡng |
| B2 · Decay | 3/3 | So hai TTL, có làm mới thông tin |
| B3 · Live | 4/4 | Chạy thật, có đối chứng và usage |
| **Bonus** | **10/10** | Điểm đề xuất tách riêng |

## Công cụ và nguồn

Mình dùng Codex để triển khai bốn module, viết tám test. Số liệu trong hai bảng lấy từ log chạy thử. Dữ liệu, bộ chấm và giao diện lập trình do đề bài cung cấp. [Repo nguồn](https://github.com/VinUni-AI20k/K5-L34-Track3-DAY18-MemorySystems4Agent) · [Các checkpoint](../../docs/CHECKPOINTS.md)
