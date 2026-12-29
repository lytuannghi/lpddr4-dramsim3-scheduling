# M8. Đối chiếu với workload thật

## 1. Mục tiêu

Kiểm tra các kết luận của M7, vốn rút ra từ trace tổng hợp, trên workload thật:

- CPU: năm chương trình thật, ghi lại truy cập bộ nhớ bằng DynamoRIO rồi lọc qua mô hình cache;
- AI: một bước decode đầy đủ của model có thật, Qwen2.5-0.5B (24 layer và lm_head), thay cho 2 layer của M6.

Milestone này không có trong kế hoạch 12 tuần.
Nó được thêm vào để trả lời câu hỏi "kết luận có còn đúng với workload thật không" trước khi viết báo cáo tổng.

Điều kiện xong: mỗi kết luận của M7 được xác nhận hoặc điều chỉnh, kèm số liệu.

## 2. Việc đã làm

- Ghi trace của 5 chương trình CPU (`workloads/real/`, cách làm ở mục 3.1): `stream`, `gap_bfs`, `gap_pr`, `xz`, `sort`.
- Ma trận `configs/matrices/m08.json`: 6 workload × 16 cấu hình (2 row policy × 4 mapping × 2 scheduler).
  CPU chạy 1 lượt mỗi cấu hình (một trace cho mỗi chương trình), AI chạy 2 seed: tổng **112 lượt chạy**.
- Simulator commit `4007e70` cho cả 112 lượt.
- Đặc trưng các trace (`characterization.csv`), phân tích cặp write-back và read fill (`scripts/writeback_pairs.py`, kết quả `writeback_pairs.md`).
- Tổng hợp: `scripts/analyze_main.py` (`tables.md`, mọi bảng và hình theo từng workload) và `scripts/analyze_m08.py` (`summary.md`, `figures/m08_cpu_effects.png`).

## 3. Cách làm

### 3.1 Trace CPU thật

Chi tiết và lệnh tái tạo nằm ở `workloads/real/README.md`; tham số và sha256 của từng trace ở `workloads/real/params/real_traces.json`.

- **Ghi truy cập.**
  DynamoRIO 11.3.0, drmemtrace chạy online với một tool riêng (`refdump_tool.cpp`) ghi mọi truy cập dữ liệu (địa chỉ ảo, kích thước, đọc hay ghi).
  Mỗi chương trình chạy một luồng; bỏ qua phần khởi động, warm-up 20 triệu lệnh, rồi ghi một cửa sổ lệnh cố định.
- **Lọc qua cache** (`cache_filter.cc`):
  L1D 32 KiB 8 way và L2 1 MiB 16 way, dòng 64 B, LRU, write-back và write-allocate.
  Chỉ miss của L2 (đọc) và dòng bẩn bị đẩy ra (ghi) đi xuống DRAM.
- **Địa chỉ vật lý.**
  Mỗi trang 4 KiB được gán một khung trang ngẫu nhiên (có seed) trong 1 GiB, giống cách hệ điều hành cấp phát bộ nhớ.
- **Thời gian.**
  Mỗi lệnh 1 ns (CPU 1 GHz, CPI = 1); chu kỳ trong trace đổi sang chu kỳ DRAM (tCK = 0,9375 ns).
  Trace là trace mở (open-loop): chương trình không chậm lại khi bộ nhớ chậm, nên tải đưa vào là cận trên của tải mà một nhân thật tạo ra.

| Chương trình | Mô tả                                    | Hành vi bộ nhớ                                             |
| ------------ | ---------------------------------------- | ---------------------------------------------------------- |
| `stream`     | STREAM 5.10, 3 mảng 8 MiB                | Tuần tự, nhiều luồng song song, vượt khả năng phục vụ      |
| `gap_pr`     | GAP PageRank, đồ thị Kronecker 2^21 đỉnh | Gather bất quy tắc, gần như chỉ đọc                        |
| `gap_bfs`    | GAP BFS trên cùng đồ thị                 | Bất quy tắc, có pha tuần tự                                |
| `sort`       | `std::sort` 2^25 khóa 64 bit (256 MiB)   | Các luồng phân hoạch tuần tự, một nửa là ghi, rất theo đợt |
| `xz`         | xz 5.8.1 nén enwik8, dictionary 8 MiB    | Hỗn hợp, tải thấp                                          |

### 3.2 AI: Qwen2.5-0.5B, một bước decode đầy đủ

Cùng generator của M5 (`gen_ai_decode.py --model qwen05 --full`): hidden 896, KV dim 128 (GQA), MLP 4 864, 24 layer, lm_head 151 936 × 896.
Weights int8 đọc tuần tự cả 24 layer và lm_head; KV fp16 theo block 16 token (batch 8, context 2 048) đặt sau vùng weights.
Tổng 10 865 408 request (663 MiB), mọi request ở chu kỳ 0 (tải bão hòa).

### 3.3 So sánh

- Cấu hình tham chiếu là khuyến nghi CPU của M7: **open-page, RoBaCo, FR-FCFS**.
  Mỗi phương án đổi đúng một yếu tố so với tham chiếu.
- Chỉ số chính tùy trace:
  - trace mà tham chiếu không phục vụ kịp (served / offered dưới 98 %) bị giới hạn bởi bandwidth: chỉ số là **thời gian chạy hết trace** (nghich đảo của bandwidth phục vụ được);
  - các trace còn lại bị giới hạn bởi latency: chỉ số là **latency đọc p99**.
- Mỗi trace CPU là một lượt chạy (một cửa sổ chương trình), nên không có khoảng tin cậy.
  Hiệu số được tính trên cùng một trace; các khác biệt được dùng để kết luận đều lớn hơn nhiều lần mức dao động giữa các seed đo ở M6 (1–4 %), trừ những chỗ ghi rõ.

## 4. Kiểm tra dữ liệu

| Kiểm tra     | Kết quả                                                                                                                 |
| ------------ | ----------------------------------------------------------------------------------------------------------------------- |
| Lượt chạy    | 112/112, trạng thái `OK`, exit code 0                                                                                   |
| Simulator    | Một commit (`4007e70`) cho cả 112 lượt chạy                                                                             |
| Trace        | Mỗi (workload, seed) có đúng một sha256 trên cả 16 cấu hình                                                             |
| Lần chạy đầu | 32 lượt AI bị dừng vì vượt giới hạn RAM 768 MB của mỗi job (mục 7); chạy lại với giới hạn 3 GB, cùng commit, cùng trace |

## 5. Kết quả CPU

### 5.1 Đặc trưng trace

| Trace     | Request   | Đọc    | Tải đưa vào               | Request DRAM / 1000 lệnh | Row locality theo thứ tự trace: RoBaCo / XOR / BaRoCo / RoCoBa |
| --------- | --------- | ------ | ------------------------- | ------------------------ | -------------------------------------------------------------- |
| `stream`  | 1 819 072 | 71,2 % | 10,83 GB/s (126,9 % peak) | 169,2                    | 33,8 / 64,8 / 70,5 / 0,2 %                                     |
| `gap_pr`  | 2 367 321 | 99,4 % | 7,58 GB/s (88,8 %)        | 118,4                    | 21,1 / 21,2 / 21,2 / 4,0 %                                     |
| `gap_bfs` | 3 056 209 | 85,5 % | 1,34 GB/s (15,8 %)        | 21,0                     | 56,2 / 68,2 / 70,5 / 16,5 %                                    |
| `sort`    | 2 019 511 | 50,6 % | 0,65 GB/s (7,6 %)         | 10,1                     | 1,1 / 64,0 / 73,8 / 0,6 %                                      |
| `xz`      | 2 006 320 | 60,7 % | 0,51 GB/s (6,0 %)         | 8,0                      | 2,1 / 4,6 / 5,0 / 0,2 %                                        |

Năm trace phủ dải tải từ 6 % tới 127 % peak.
Với trace CPU tổng hợp, row locality thấp với mọi mapping (3,1–8,7 %) và XOR gần như bằng RoBaCo (8,7 so với 8,6 %, M5).
Với trace thật, row locality **phụ thuộc mạnh vào mapping**: `sort` có 1,1 % với RoBaCo nhưng 64,0 % với XOR.
Mục 5.4 giải thích nguyên nhân.

### 5.2 Cấu hình tham chiếu (open-page, RoBaCo, FR-FCFS)

| Trace     | Giới hạn bởi | Bandwidth  | Served / offered | Row hit | Latency đọc TB | p99      | E2E p99 |
| --------- | ------------ | ---------- | ---------------- | ------- | -------------- | -------- | ------- |
| `stream`  | bandwidth    | 6,787 GB/s | 62,7 %           | 91,6 %  | 627 ns         | 1 850 ns | 6,3 ms  |
| `gap_pr`  | bandwidth    | 6,722 GB/s | 88,7 %           | 25,5 %  | 688 ns         | 2 565 ns | 2,5 ms  |
| `gap_bfs` | latency      | 1,345 GB/s | 100 %            | 61,2 %  | 105 ns         | 2 162 ns | 654 µs  |
| `sort`    | latency      | 0,646 GB/s | 100 %            | 41,8 %  | 98 ns          | 339 ns   | 340 ns  |
| `xz`      | latency      | 0,514 GB/s | 100 %            | 4,8 %   | 92 ns          | 360 ns   | 378 ns  |

Latency end-to-end rất lớn của `stream` và `gap_pr` là hệ quả của trace mở khi tải vượt khả năng phục vụ: hàng đợi tăng cho tới cuối trace.
`gap_bfs` theo kịp tải trung bình, nhưng các đợt tải vượt khả năng phục vụ nên latency end-to-end p99 vẫn lên tới 654 µs.
Vì vậy chỉ số so sánh của các trace này là thời gian chạy và latency trong controller, không phải latency end-to-end.

### 5.3 Đổi từng yếu tố so với tham chiếu

Thay đổi của chỉ số chính (dương là xấu hơn), kèm thay đổi row hit (điểm phần trăm):

| Trace (chỉ số)            | FCFS                | Close-page           | RoBaCo-XOR          | RoCoBa          | BaRoCo              |
| ------------------------- | ------------------- | -------------------- | ------------------- | --------------- | ------------------- |
| `stream` (thời gian chạy) | **+54,4 %** (−10,8) | **+241,3 %** (−91,6) | −1,8 % (+1,1)       | −9,4 % (−28,9)  | −2,8 % (+1,5)       |
| `gap_pr` (thời gian chạy) | **+9,7 %** (−4,0)   | **+29,9 %** (−25,5)  | −1,1 % (+0,1)       | +12,0 % (−20,6) | −0,8 % (+0,1)       |
| `gap_bfs` (p99)           | **+19,6 %** (−1,0)  | **+111,7 %** (−61,2) | **−38,9 %** (+6,8)  | −21,6 % (−46,1) | **−42,2 %** (+8,2)  |
| `sort` (p99)              | **+1 141 %** (+1,3) | **+1 876 %** (−41,8) | **−15,2 %** (+32,7) | −1,7 % (−41,0)  | **−19,3 %** (+37,4) |
| `xz` (p99)                | +1,0 % (−0,3)       | **+31,5 %** (−4,8)   | −3,6 % (+0,3)       | −2,9 % (−4,3)   | −4,7 % (+0,3)       |

![Real CPU traces: one factor changed against the reference](figures/m08_cpu_effects.png)

Cấu hình tốt nhất trong 16 cấu hình, theo chỉ số chính của từng trace (`summary.md` mục 4):

| Trace     | Tốt nhất                              | Tham chiếu (RoBaCo) | Open-page, XOR, FR-FCFS                    |
| --------- | ------------------------------------- | ------------------- | ------------------------------------------ |
| `stream`  | open-page, RoCoBa, FR-FCFS: 15 546 µs | 17 153 µs, hạng 4   | 16 846 µs (+8,4 % so với tốt nhất), hạng 3 |
| `gap_pr`  | open-page, XOR, FR-FCFS: 22 300 µs    | 22 539 µs, hạng 3   | tốt nhất, hạng 1                           |
| `gap_bfs` | open-page, BaRoCo, FR-FCFS: 1 249 ns  | 2 162 ns, hạng 9    | 1 320 ns (+5,7 %), hạng 3                  |
| `sort`    | open-page, BaRoCo, FR-FCFS: 274 ns    | 339 ns, hạng 7      | 288 ns (+5,1 %), hạng 2                    |
| `xz`      | open-page, BaRoCo, FR-FCFS: 343 ns    | 360 ns, hạng 9      | 347 ns (+1,1 %), hạng 2                    |

Cả 5 cấu hình tốt nhất đều là open-page và FR-FCFS.

### 5.4 Nguyên nhân: write-back và read fill rơi vào cùng bank

Khi một dòng bẩn bị đẩy khỏi L2, cache filter ghi một WRITE (dòng bị đẩy) cùng chu kỳ với READ (dòng mới nạp vào chỗ đó).
Hai dòng này cùng một set của L2, tức trùng bit địa chỉ 6–15, và chỉ khác ở các bit tag phía trên.

- Với RoBaCo, bit bank là bit 12–14 và bit row bắt đầu từ bit 15.
  Bit bank nằm trong chỉ số set, nên dòng bị đẩy và dòng mới luôn cùng bank; bit row khác nhau, nên khác row.
- Với RoCoBa (bit bank 6–8), điều tương tự xảy ra.
- XOR đổi bank theo bit row 0–2 (bit địa chỉ 15–17); bit 15 vẫn thuộc chỉ số set, nên chỉ còn 2 bit khác nhau, và khoảng 1/4 số cặp vẫn trùng bank.
- BaRoCo lấy bank từ bit cao nhất; với khung trang ngẫu nhiên, hai dòng trùng bank với xác suất khoảng 1/8.

Đo trên toàn bộ các trace (`writeback_pairs.md`), mọi WRITE đều đi cặp với một READ cùng chu kỳ, cùng set L2:

| Trace     | Số WRITE | Cùng bank, khác row: RoBaCo | RoCoBa | BaRoCo | RoBaCo-XOR |
| --------- | -------- | --------------------------- | ------ | ------ | ---------- |
| `stream`  | 524 432  | 100 %                       | 100 %  | 12,9 % | 25,6 %     |
| `gap_bfs` | 443 034  | 100 %                       | 100 %  | 12,5 % | 25,8 %     |
| `gap_pr`  | 14 594   | 100 %                       | 100 %  | 12,1 % | 24,4 %     |
| `xz`      | 787 496  | 100 %                       | 100 %  | 12,4 % | 25,0 %     |
| `sort`    | 998 006  | 100 %                       | 100 %  | 12,4 % | 25,9 %     |

Với RoBaCo, mỗi lần đẩy dòng bẩn là một row conflict chắc chắn trong bank đó, dù scheduler làm gì.
Đây đúng là trường hợp XOR mapping được thiết kế để xử lý (Zhang và cộng sự, MICRO 2000).
Trace CPU tổng hợp không có hiện tượng này, vì dòng ghi ở đó là dòng đã đọc trước đó, không phải dòng cùng set bị đẩy ra; vì vậy M6 không thấy khác biệt giữa XOR và RoBaCo.

`sort` cho thấy rõ nhất: một nửa request là ghi, nên với RoBaCo row locality theo thứ tự trace chỉ còn 1,1 %, so với 64,0 % với XOR và 73,8 % với BaRoCo.
Row hit đo được tăng tương ứng (41,8 % lên 74,5 % với XOR), và p99 giảm 15,2 %.

### 5.5 Nguyên nhân của các khác biệt khác

- **FCFS với `sort` (p99 gấp 12,4 lần).**
  Row hit gần như không đổi (43,1 % so với 41,8 %), nhưng write drain kéo dài hơn nhiều:
  tổng số chu kỳ drain là 5 517 233 so với 1 214 489, và có 4 450 lần drain vì write buffer đầy so với 0 lần.
  `sort` rất theo đợt (hệ số biến thiên của khoảng cách request là 171) với một nửa là ghi.
  FCFS chỉ phục vụ request ở đầu mỗi hàng đợi bank, nên trong một đợt ghi, write buffer đầy trước khi xả kịp, và các lần đọc phải chờ các đợt drain dài.
- **FCFS với `stream` (+54,4 % thời gian chạy).**
  Bandwidth giảm từ 6,787 xuống 4,396 GB/s; row hit giảm 10,8 điểm và số lần đổi chiều bus tăng từ 39 521 lên 46 161.
  Ba mảng và các dòng ghi xen kẽ nhau trong hàng đợi; FR-FCFS gom các request cùng row, FCFS thì không.
- **Close-page.**
  Xấu hơn ở cả 5 trace, từ +29,9 % (`gap_pr`, row hit thấp sẵn) tới gấp 19,8 lần (`sort`).
  Với `sort`, các luồng phân hoạch tuần tự nằm trong một bank (RoBaCo, 4 KiB mỗi row); close-page bắt mỗi burst có một ACTIVATE, nên trong mỗi đợt bank đó bị giới hạn bởi tRC (khoảng 1 GB/s, M4).
- **RoCoBa với `stream` (−9,4 %, tốt nhất cho `stream`).**
  Mỗi luồng tuần tự được rải ngay trên cả 8 bank, nên cả 8 bank cùng phục vụ; row hit giảm (62,7 % so với 91,6 %) nhưng song song giữa các bank bù lại ở tải bão hòa.
  Với `gap_pr` thì ngược lại (+12,0 %): truy cập bất quy tắc không hưởng lợi từ việc rải, mà mất 20,6 điểm row hit.
- **BaRoCo không còn bị dồn bank.**
  Với khung trang ngẫu nhiên trên 1 GiB, bank bận nhất chỉ nhận 12,9–13,9 % request (`characterization.csv`), so với 60 % ở trace tổng hợp (vùng 256 MB liên tục chỉ phủ 2 bank, M5).
  Kết quả kém của BaRoCo ở M6 là hệ quả của **bộ nhớ vật lý liên tục**, không phải của bản thân BaRoCo.

## 6. Kết quả AI: Qwen2.5-0.5B

Bảng đầy đủ ở `summary.md` mục 5 và `tables.md`; trung bình 2 seed (seed quyết định vị trí các block KV).

| Row policy | Mapping    | FR-FCFS         | FCFS  | Row hit | Thời gian một bước decode | So với M6 (2 layer TinyLlama) |
| ---------- | ---------- | --------------- | ----- | ------- | ------------------------- | ----------------------------- |
| Open-page  | RoBaCo     | **7,980 GB/s**  | 7,980 | 97,8 %  | 87,1 ms                   | 7,998 GB/s                    |
| Open-page  | RoCoBa     | 7,986           | 7,987 | 83,4 %  | 87,1 ms                   | 7,987                         |
| Open-page  | BaRoCo     | 7,787 (−2,4 %)  | 7,787 | 98,1 %  | 89,3 ms                   | 7,776 (−2,8 %)                |
| Open-page  | RoBaCo-XOR | 7,974           | 7,974 | 97,8 %  | 87,2 ms                   | 7,992                         |
| Close-page | RoBaCo     | 2,400 (−69,9 %) | 2,400 | 0 %     | 289,8 ms                  | 2,441 (−69,5 %)               |
| Close-page | RoCoBa     | 5,809           | 5,809 | 0 %     | 119,7 ms                  | 5,809                         |
| Close-page | BaRoCo     | 1,396           | 1,396 | 0 %     | 498,2 ms                  | 1,371                         |
| Close-page | RoBaCo-XOR | 2,351           | 2,351 | 0 %     | 295,8 ms                  | 2,380                         |

Kết quả của model thật khớp với M6 ở mọi kết luận:

- **Open-page vượt trội**: close-page làm bandwidth giảm 69,9 % (RoBaCo), so với 69,5 % ở M6.
- **Scheduler không có tác dụng**: FR-FCFS và FCFS cho cùng kết quả ở 7 trong 8 cặp; cặp còn lại (open-page, RoCoBa) lệch 0,001 GB/s.
- **Mapping**: RoCoBa và XOR cách RoBaCo dưới 0,1 % (RoCoBa − RoBaCo: +0,006 ± 0,005 GB/s; XOR − RoBaCo: −0,006 ± 0,004 GB/s, nửa khoảng tin cậy 95 % với 2 seed).
  BaRoCo vẫn mất 2,4 %.
  Với model đầy đủ, weights trải trên nhiều vùng 128 MB nên bank bận nhất chỉ nhận 19,3 % request cả bước (72 % ở M6, `characterization.csv`).
  Dù vậy, tại mỗi thời điểm luồng weights vẫn nằm trong một bank, nên mỗi lần đổi row vẫn tốn PRECHARGE và ACTIVATE trên đường dữ liệu, như M7 đã giải thích.
- **Ý nghĩa thực tế**: một bước decode đọc 663 MiB (341 MiB weights của 24 layer, 130 MiB lm_head, 192 MiB KV cache).
  Ở 7,98 GB/s, bước này mất 87,1 ms, tức khoảng 11,5 bước mỗi giây, hay 92 token mỗi giây cho batch 8.
  Với close-page và RoBaCo, cùng bước đó mất 289,8 ms, chậm hơn 3,3 lần.

## 7. Đối chiếu với kết luận của M7

| Kết luận M7                                   | Workload thật                                                                           | Kết quả                                                                                      |
| --------------------------------------------- | --------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------- |
| AI: open-page vượt trội; close-page −69,5 %   | Qwen2.5-0.5B: −69,9 %                                                                   | **Xác nhận**                                                                                 |
| AI: RoBaCo hoặc XOR tốt nhất; BaRoCo −2,8 %   | RoBaCo, RoCoBa, XOR trong 0,1 %; BaRoCo −2,4 %                                          | **Xác nhận**                                                                                 |
| AI: scheduler không có tác dụng, FCFS là đủ   | Giống nhau ở 7/8 cặp, lệch 0,001 GB/s ở cặp còn lại                                     | **Xác nhận**                                                                                 |
| CPU: FR-FCFS giảm p99 khoảng 22 % so với FCFS | FCFS xấu hơn ở 4/5 trace: +9,7 % tới gấp 12,4 lần; `xz` (tải 6 %) +1,0 %                | **Xác nhận**, tác dụng lớn hơn trên trace thật                                               |
| CPU: open-page tốt hơn close-page             | Close-page xấu hơn ở 5/5 trace, +29,9 % tới gấp 19,8 lần                                | **Xác nhận**                                                                                 |
| CPU: RoBaCo và XOR như nhau                   | XOR tốt hơn RoBaCo ở 5/5 trace: −1,1 % tới −38,9 %                                      | **Điều chỉnh**: XOR tốt hơn, vì cặp write-back và read fill luôn trùng bank với RoBaCo       |
| CPU: RoCoBa làm hại (+60 % p99)               | Tùy trace: −21,6 % (`gap_bfs`), −9,4 % (`stream`), +12,0 % (`gap_pr`)                   | **Điều chỉnh**: hại do luồng bước 4 KB dồn bank ở trace tổng hợp, không phải tính chất chung |
| CPU: BaRoCo quá tải (dồn tải vào 2 bank)      | Tốt nhất ở 3/5 trace; bank bận nhất 12,9–13,9 %                                         | **Điều chỉnh**: chỉ đúng khi bộ nhớ vật lý liên tục; với khung trang ngẫu nhiên BaRoCo tốt   |
| Dùng chung: open-page, RoBaCo-XOR, FR-FCFS    | Hạng 1–3 trong 16 ở cả 5 trace CPU, cách tốt nhất tối đa 8,4 %; AI −0,1 % so với RoBaCo | **Xác nhận và củng cố**                                                                      |

Khuyến nghi sau M8:

- AI: open-page, RoBaCo hoặc XOR (hoặc RoCoBa); scheduler nào cũng được. Tránh close-page và BaRoCo khi weights nằm trong vùng nhớ vật lý liên tục.
- CPU: open-page, **RoBaCo-XOR**, FR-FCFS. XOR không bao giờ kém RoBaCo, và tránh được row conflict của cặp write-back.
- Một controller dùng chung: open-page, RoBaCo-XOR, FR-FCFS.

## 8. Đánh giá

Điều kiện xong được đáp ứng: mỗi kết luận của M7 có một dòng xác nhận hoặc điều chỉnh, kèm số liệu từ 112 lượt chạy, mỗi lượt có file truy vết trong `cases/`.

## 9. Vấn đề và giới hạn

- **RAM của lượt chạy AI.**
  Trace Qwen có 10,9 triệu request đều ở chu kỳ 0, nên thời gian chờ của mỗi request khác nhau; phân bố accept delay và latency end-to-end có hàng triệu giá trị khác nhau.
  Một lượt chạy cần 1,37 GB RAM (đo bằng `/usr/bin/time -v`), vượt giới hạn 768 MB mỗi job lúc chạy ban ngày.
  `run_cases.py` có thêm tùy chọn `--mem-gb` (giới hạn RAM riêng cho mỗi job) và tự chạy lại các lượt có trạng thái `FAILED`.
- **Mỗi trace CPU là một cửa sổ của một chương trình**, không có seed; khác biệt nhỏ hơn khoảng 5 % (ví dụ XOR so với RoBaCo ở `gap_pr`, −1,1 %) chỉ là chỉ dấu, không dùng để kết luận.
- **Trace mở:** tải đưa vào là cận trên (CPI = 1, chương trình không chờ bộ nhớ).
  Với `stream` và `gap_pr` tải vượt khả năng phục vụ, nên latency end-to-end không có ý nghĩa; M10 đo lại bằng mô phỏng vòng kín.
- **Mô hình cache** là một L2 riêng của một nhân, không có prefetcher và không mô hình instruction cache.
  Cặp write-back và read fill cùng set là tính chất của mọi cache set-associative, nên kết luận ở mục 5.4 không phụ thuộc vào chi tiết này; tỉ lệ 1/4 của XOR phụ thuộc vào số bit chỉ số set (L2 1 MiB, 16 way).
- **XOR của DRAMsim3 dùng bit row 0–2.**
  Với L2 này, bit row 0 (bit địa chỉ 15) nằm trong chỉ số set.
  Tính trên trace, nếu XOR dùng bit row 1–3 (bit địa chỉ 16–18, chỉ thuộc tag), tỉ lệ cặp trùng bank giảm từ 25,6–25,9 % xuống 12,4–12,8 % (`stream`, `sort`, `gap_bfs`), bằng BaRoCo.
  Đây là ước lượng trên trace, chưa mô phỏng; DRAMsim3 hiện chưa cho chọn bit XOR.

## 10. Đầu vào cho milestone sau

- M9 khảo sát thêm các tham số của controller và của workload trên trace tổng hợp, với cấu hình gốc open-page, RoBaCo, FR-FCFS.
- M10 kiểm tra lại bằng mô phỏng vòng kín (gem5, 4 nhân RISC-V, L2 dùng chung): FR-FCFS so với FCFS, open so với close, và XOR so với RoBaCo, với chỉ số là thời gian chạy của chương trình.
- Báo cáo tổng (M11) dùng khuyến nghi đã điều chỉnh ở mục 7.
