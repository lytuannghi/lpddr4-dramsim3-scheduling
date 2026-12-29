# M5. Workload AI và CPU

## 1. Mục tiêu

Tạo hai workload của đề tài, mỗi workload có script sinh trace và seed:

- AI: pha decode của LLM, gồm truy cập weights và KV cache;
- CPU: lưu lượng bộ nhớ của một CPU thông thường.

Đề tài cho phép dùng trace tổng hợp (synthetic) nếu không có trace thật, với điều kiện ghi rõ giả định.
Đối chiếu với workload thật nằm ở M8 (trace CPU thật, kịch bản AI theo model có thật) và M10 (gem5).
Milestone này ứng với tuần 4 của kế hoạch.

Điều kiện xong: hai generator có seed; số request và tỉ lệ đọc/ghi kiểm được.

## 2. Việc đã làm

- `workloads/gen_ai_decode.py`: một bước decode của LLM.
- `workloads/gen_cpu_mix.py`: lưu lượng dưới cache cuối của CPU.
- `workloads/characterize.py`: đo đặc trưng của một trace mà không cần chạy simulator.
- `scripts/characterize_cases.py`: đo đặc trưng đúng các file trace mà M6 dùng (cùng bộ đệm trace của `run_cases.py`), 5 seed mỗi workload.
  Kết quả ở `characterization.csv`.

## 3. Cách làm

### 3.1 Workload AI: một bước decode của LLM

Ở pha decode, mỗi token mới cần đọc lại toàn bộ weights và toàn bộ KV cache của các token trước, nên pha này bị giới hạn bởi bandwidth bộ nhớ.

| Thông số          | Giá trị                                                                                                            | Lý do                                                                                                      |
| ----------------- | ------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------- |
| Hình dạng model   | hidden 2048, KV dim 256 (4 KV head × 64, GQA), MLP 5632                                                            | Cỡ 1B tham số (giống TinyLlama-1.1B)                                                                       |
| Kiểu dữ liệu      | weights int8, KV fp16                                                                                              | Phổ biến khi suy luận trên thiết bị biên                                                                   |
| Số layer mô phỏng | 2                                                                                                                  | Các layer giống hệt nhau; 2 layer đủ đại diện và giữ trace ở 1,9 triệu request                             |
| Batch, context    | 8 chuỗi, 2 048 token                                                                                               | KV chiếm khoảng 27 % lưu lượng; với batch 1, weights chiếm trên 95 % và workload chỉ còn một luồng tuần tự |
| Cách xếp KV cache | block 16 token đặt ở vị trí ngẫu nhiên trong vùng 512 MB                                                           | Như PagedAttention (Kwon và cộng sự, SOSP 2023); seed quyết định vị trí                                    |
| Ghi               | K và V của token mới, mỗi chuỗi, mỗi layer                                                                         | 256 request ghi                                                                                            |
| Cách phát         | Hai DMA (weights và KV) song song, xen kẽ theo đợt 2 KB, chia bandwidth theo tỉ lệ dữ liệu; mọi request ở chu kỳ 0 | Tải bão hòa: decode bị giới hạn bởi bộ nhớ                                                                 |

Bản đồ bộ nhớ: weights từ địa chỉ 0 (42 MiB mỗi layer), vùng KV từ 256 MB tới 768 MB.

### 3.2 Workload CPU

Trace biểu diễn những gì xuống tới DRAM sau cache cuối: đọc khi cache miss và ghi khi đẩy dòng bẩn (dirty eviction) ra khỏi cache.

| Thành phần           | Tỉ lệ đọc            | Mô tả                                                                                                        |
| -------------------- | -------------------- | ------------------------------------------------------------------------------------------------------------ |
| Ngẫu nhiên           | 40 %                 | Đều trên 256 MB: duyệt con trỏ, bảng băm                                                                     |
| Bốn luồng duyệt mảng | 40 %                 | Hai luồng tuần tự (bước 64 B), một bước 256 B, một bước 4 KB; mỗi luồng chạy 64 KB–1 MB rồi nhảy tới chỗ mới |
| Vùng nóng            | 20 %                 | Đều trên 4 MB, mô phỏng một working set lớn hơn cache một chút                                               |
| Ghi                  | 30 % tổng số request | Mỗi dòng đọc có xác suất trở thành bẩn; ghi lại sau 100–5 000 request                                        |

Thời điểm phát theo các đợt (ON/OFF): mỗi đợt trung bình 32 request, trong đợt cách nhau trung bình 4 chu kỳ, giữa các đợt là khoảng nghỉ.
Tải trung bình bằng 40 % peak (một request mỗi 20 chu kỳ).
Trong một đợt, tốc độ phát gấp đôi peak, nên tạo hàng đợi và đuôi latency; đây là điều cần đo với CPU.

## 4. Kết quả

Đặc trưng đo trên đúng các trace M6 dùng (5 seed mỗi workload; giá trị là trung bình, trong ngoặc là khoảng min–max nếu có khác biệt):

| Đặc trưng                                      | AI                         | CPU                                         |
| ---------------------------------------------- | -------------------------- | ------------------------------------------- |
| Số request                                     | 1 900 800                  | 1 000 000                                   |
| Đọc / ghi                                      | 99,987 % / 0,013 %         | 70,06 % / 29,94 % (29,90–29,98 %)           |
| Footprint                                      | 116,0 MiB                  | 33,5 MiB (32,6–34,0)                        |
| Số page 4 KB chạm tới                          | 29 728                     | 65 256                                      |
| Tải                                            | Bão hòa                    | 39,9 % peak = 3,40 GB/s (39,6–40,1 %)       |
| Hệ số biến thiên khoảng cách giữa request      | – (mọi request ở chu kỳ 0) | 6,34 (rất từng đợt; phân phối Poisson là 1) |
| Request đi liền sau một request gần đó (+64 B) | 98,3 %                     | 12,7 %                                      |

Row locality theo thứ tự trace, tức tỉ lệ request rơi đúng vào row vừa dùng của bank đó.
Đây là trần row hit mà một controller không đổi thứ tự có thể đạt với open-page.
Đi kèm là tỉ lệ request của bank bận nhất (8 bank đều nhau là 12,5 %):

| Mapping    | AI: row locality | AI: bank bận nhất | CPU: row locality | CPU: bank bận nhất |
| ---------- | ---------------- | ----------------- | ----------------- | ------------------ |
| RoBaCo     | 98,3 %           | 12,6 %            | 8,6 %             | 12,5 %             |
| RoCoBa     | 85,5 %           | 12,5 %            | 3,5 %             | 25,0 %             |
| BaRoCo     | 98,4 %           | **72,4 %**        | 3,1 %             | **60,4 %**         |
| RoBaCo-XOR | 98,3 %           | 12,6 %            | 8,7 %             | 12,6 %             |

Nhận xét:

- Hai workload khác nhau đúng như thiết kế.
  AI gần như chỉ đọc, gần như hoàn toàn tuần tự và có row locality rất cao.
  CPU có 30 % ghi, phần lớn ngẫu nhiên, và phát theo từng đợt.
- **BaRoCo dồn tải vào ít bank.**
  Với AI, 84 MiB weights nằm trong vùng 128 MB đầu, tức bank 0, nên 72 % request vào bank 0.
  Với CPU, vùng 256 MB của chương trình chỉ phủ bank 2 và 3, nên 60 % request vào một bank.
  Dự đoán: BaRoCo sẽ kém nhất ở cả hai workload vì mất song song giữa các bank.
- **RoCoBa làm giảm row locality của AI** (85,5 % so với 98,3 %): mỗi request 64 B liên tiếp sang bank khác, nên hai luồng DMA xen kẽ đè lên row của nhau thường xuyên hơn.
  Với CPU, luồng stride 4 KB dồn vào bank 0 (bit bank là bit [8:6], không đổi khi bước 4 KB), nên bank bận nhất nhận 25 % request.
- Các seed của AI chỉ khác vị trí đặt các block KV, nên các đặc trưng gần như trùng nhau.
  Các seed của CPU khác toàn bộ chuỗi ngẫu nhiên nhưng đặc trưng chỉ dao động dưới 1 %.

## 5. Đánh giá

Điều kiện xong được đáp ứng:
hai generator có seed, tái lập được từng byte (`run_cases.py` lưu sha256 của mỗi trace),
số request và tỉ lệ đọc/ghi khớp tham số (CPU: 29,94 % ghi so với 30 % đặt ra; AI: 256 request ghi đúng như tính tay 2 layer × 8 chuỗi × 2 × 8 dòng).

## 6. Vấn đề và giới hạn

AI:

- Chỉ mô phỏng 2 decoder layer.
  Không có đọc embedding (một hàng mỗi token, không đáng kể), cũng không có lm_head (một ma trận vocab × hidden đọc một lần mỗi token, khoảng 6 % lưu lượng ở TinyLlama).
  M8 kiểm tra kịch bản đầy đủ hơn.
- Không có khoảng tính toán giữa các layer.
  Pha decode bị giới hạn bởi bộ nhớ nên giả định này hợp lý cho bandwidth, nhưng latency của từng request không mang nghĩa "thời gian chờ của ứng dụng".
- Activation (vài KB mỗi layer) không được mô phỏng.

CPU:

- Là mô hình tổng hợp của lưu lượng dưới cache, không phải một chương trình cụ thể.
  Tỉ lệ thành phần, độ dài đợt và thời gian dòng bẩn ở trong cache là giả định.
  M8 thay bằng trace của chương trình thật.
- Trace mở (open-loop): CPU không chậm lại khi bộ nhớ chậm.

## 7. Đầu vào cho milestone sau

M6 chạy hai workload này (5 seed mỗi workload) trên 16 tổ hợp: 2 row policy × 4 mapping × 2 scheduler.
