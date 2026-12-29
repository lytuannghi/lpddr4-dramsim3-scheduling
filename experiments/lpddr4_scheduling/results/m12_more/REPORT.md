# M12: Mở rộng làm thêm

## 1. Mục tiêu

M11 kết thúc với năm việc nên làm tiếp.
M12 làm cả năm việc đó:

| #   | Câu hỏi                                                                                                 | Cách làm                                                          |
| --- | ------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------- |
| E1  | Cấu hình khuyến nghi cho MC dùng chung, chạy đủ mọi thành phần cùng lúc, cho kết quả như kỳ vọng không? | DRAMsim3 (trace) và gem5, thêm từng thay đổi một                  |
| E2  | Policy đóng row sau một khoảng rỗi có lấy được lợi ích của cả open-page lẫn close-page không?           | Thêm `row_idle_timeout` vào DRAMsim3; trace và gem5               |
| E3  | Với nhân out-of-order và prefetcher, open-page và FR-FCFS có lấy lại ưu thế trong vòng kín không?       | gem5 RiscvO3CPU, StridePrefetcher trên L2, đủ 16 cấu hình của M10 |
| E4  | Khi AI và CPU dùng chung một MC, luồng AI làm latency của CPU tăng bao nhiêu, và cấu hình nào đỡ hơn?   | Trace trộn AI và CPU, tách latency theo vùng địa chỉ              |
| E5  | XOR với bit row 1–3 (bit địa chỉ 16–18) có tốt hơn XOR với bit row 0–2 không?                           | Thêm `bank_xor_row_shift`; trace tổng hợp, trace thật, gem5       |

## 2. Thay đổi trong DRAMsim3 (commit `2a219a2`)

- `row_idle_timeout = T` (chu kỳ, chỉ với `OPEN_PAGE`).
  Trong một chu kỳ không có lệnh nào khác, controller đóng row của một bank đã mở và không có ACT, READ, WRITE nào trong `T` chu kỳ, nếu hàng đợi lệnh không còn lệnh nào cho bank đó.
  Lần truy cập sau vào row khác của bank đó là row miss thay vì row conflict.
  Bộ đếm mới `num_timeout_pres` đếm các lệnh PRE này.
- `bank_xor_row_shift = s`: `bank_xor` XOR bank với bit row `[s, s + 3)` thay vì `[0, 3)`.
  Với RoBaCo, `s = 1` là bit địa chỉ 16–18.
- `[other] e2e_split_addr = A`: frontend tách latency E2E thành hai phân bố, cho request đọc dưới và từ `A` trở lên.
- Mặc định của cả ba là 0; khi đó mọi thống kê giống từng byte trước thay đổi (golden test).
  Ba regression test mới: `ctrl-row_idle_timeout`, `ctrl-bank_xor_row_shift`, `trace-e2e_split`; tổng 58 test đều đạt.
- Kiểm tra lại: lượt REF của M12 (commit `2a219a2`) cho đúng từng chỉ số của M6 (commit `066bcef`) trên cùng trace.

## 3. Cách chạy

- DRAMsim3: `configs/matrices/make_m12.py` → `m12.json`, 102 case, 228 lượt chạy, simulator commit `2a219a2`.
  Workload: trace AI và CPU tổng hợp của M6 (5 seed, cùng seed với M6), năm trace CPU thật của M8 (một lượt), decode đầy đủ của Qwen2.5-0.5B (seed 1 và 2).
  Mọi case nằm trong cùng milestone, nên cùng seed là cùng trace: mọi so sánh là so sánh theo cặp.
- Trace trộn của E4: `workloads/gen_mix_ai_cpu.py`.
  Phần AI là trace decode của M6, phát với tốc độ cố định 25, 50 hoặc 75 % peak (một request 64 B mỗi 8 / r chu kỳ).
  Phần CPU là trace CPU tổng hợp ở 20 % peak, dời lên vùng 768 MiB–1 GiB.
  Hai phần được cắt ở 20 triệu chu kỳ (18,75 ms) và trộn theo thời gian; `e2e_split_addr` = 768 MiB tách latency của AI và CPU.
- gem5: `configs/matrices/make_m12_gem5.py` → `m12_gem5.json`, 70 case, cùng hệ thống và workload với M10.
  `gem5/system_riscv.py` có thêm `--cpu-type o3` (RiscvO3CPU, kích thước mặc định của gem5) và `--prefetcher stride` (StridePrefetcher, degree 4, trên L2).
  Thư viện DRAMsim3 trong gem5 được build lại từ commit `2a219a2` (`DRAMSIM3_REF=2a219a2 gem5/setup.sh dramsim3`); gem5 không cần build lại, vì API của DRAMsim3 không đổi.
- Mọi lượt chạy trong giới hạn 8 core và 10 GB RAM của máy dùng chung (nice 10).
- Phân tích: `scripts/analyze_m12.py` (DRAMsim3) và `scripts/analyze_m12_gem5.py` (gem5) ghi `results/m12_more/tables.md`, `results/m12_gem5/tables.md` và các hình.

## 4. E1: cấu hình khuyến nghi, thêm từng thay đổi một

Các cấu hình, mỗi cấu hình thêm một thay đổi vào cấu hình trước:

| Tên   | Cấu hình                                                                      |
| ----- | ----------------------------------------------------------------------------- |
| REF   | Open-page, RoBaCo, FR-FCFS, refresh theo rank, hàng đợi lệnh 8 entry mỗi bank |
| XOR   | REF + RoBaCo-XOR                                                              |
| XRB   | XOR + refresh theo bank (REFpb)                                               |
| REC16 | XRB + hàng đợi lệnh 16 entry mỗi bank: cấu hình khuyến nghi của M11           |
| REC32 | XRB + hàng đợi lệnh 32 entry mỗi bank                                         |

Chỉ số: bandwidth cho AI; thời gian chạy hết trace cho `stream` và `gap_pr` (hai trace quá tải); latency đọc E2E p99 cho các trace CPU còn lại.
Với CPU, latency trong controller không dùng được ở đây, vì E1 đổi kích thước hàng đợi lệnh: hàng đợi dài hơn chỉ chuyển phần chờ từ trước controller vào trong controller (M9).
Ví dụ với CPU tổng hợp, từ XRB lên REC32 latency đọc p99 trong controller tăng từ 2 316 lên 2 468 ns, trong khi E2E p99 giảm từ 3 088 xuống 2 500 ns.

| Workload (chỉ số)          | REF     | XOR           | XRB     | REC16   | REC32   |
| -------------------------- | ------- | ------------- | ------- | ------- | ------- |
| AI (GB/s)                  | 7,998   | −0,1 %        | +5,7 %  | +6,1 %  | +6,2 %  |
| AI Qwen2.5-0.5B (GB/s)     | 7,980   | −0,1 %        | +5,9 %  | +6,1 %  | +6,2 %  |
| CPU tổng hợp (E2E p99, ns) | 3 569   | +1,7 % (n.s.) | −13,5 % | −24,0 % | −30,0 % |
| `stream` (thời gian, ms)   | 17,15   | −1,8 %        | −6,2 %  | −9,0 %  | −12,6 % |
| `gap_pr` (thời gian, ms)   | 22,54   | −1,1 %        | −5,2 %  | −6,3 %  | −8,2 %  |
| `gap_bfs` (E2E p99, ns)    | 653 548 | −57,8 %       | −68,1 % | −80,5 % | −90,3 % |
| `sort` (E2E p99, ns)       | 340     | −15,2 %       | −38,0 % | −38,0 % | −38,0 % |
| `xz` (E2E p99, ns)         | 378     | −7,7 %        | −33,5 % | −34,0 % | −34,0 % |

AI và CPU tổng hợp: trung bình 5 seed (Qwen2.5-0.5B: 2 seed), so sánh theo cặp; mọi khác biệt có ý nghĩa thống kê trừ ô ghi n.s.
Trace CPU thật: một lượt chạy.

- Các lợi ích cộng dồn, không thay đổi nào làm mất lợi ích của thay đổi khác.
  Cấu hình khuyến nghi (REC16) cho AI 8,483 GB/s (99,4 % peak) và Qwen2.5-0.5B 8,469 GB/s, giảm E2E p99 của CPU tổng hợp 24,0 %, và làm cả 5 trace CPU thật tốt hơn.
- Refresh theo bank là thay đổi có lợi nhất ở mọi workload: AI +5,7–5,9 %, và với `sort` và `xz` (tải thấp) gần như toàn bộ phần giảm p99 (−38 % và −34 %).
  Ở tải thấp, những lần đọc chậm nhất là những lần đọc rơi vào lúc cả rank đang refresh (tRFC = 192 chu kỳ); refresh theo bank chỉ dừng một bank.
- Hàng đợi lệnh 16 rồi 32 entry chỉ có tác dụng khi hàng đợi thật sự đầy: CPU tổng hợp, `stream`, `gap_pr`, `gap_bfs`; `sort` và `xz` không đổi.
- `gap_bfs` có E2E p99 rất lớn (654 µs) dù bộ nhớ phục vụ hết trace: trace này có những đợt tải vượt khả năng phục vụ, làm request phải chờ trước controller.
  Mỗi thay đổi tăng khả năng phục vụ nên rút ngắn các đợt chờ này; với REC32, E2E p99 còn 63 µs.

## 5. E2 trên trace: policy đóng row sau một khoảng rỗi

`row_idle_timeout = T`: row đang mở được đóng sau `T` chu kỳ không dùng, nếu không còn lệnh nào chờ bank đó; lệnh PRE này chỉ được gửi trong chu kỳ không có lệnh nào khác.
REF là open-page (không timeout), CLOSE là close-page; cả hai cùng RoBaCo, FR-FCFS.

| Workload (chỉ số)                   | CLOSE      | T50    | T100   | T200   | T400   | T800          |
| ----------------------------------- | ---------- | ------ | ------ | ------ | ------ | ------------- |
| AI (bandwidth)                      | −69,5 %    | +0,5 % | +0,5 % | +0,5 % | +0,4 % | +0,4 %        |
| CPU tổng hợp (p99 trong controller) | +55,8 %    | −2,0 % | −1,9 % | −1,7 % | −1,2 % | −0,4 % (n.s.) |
| `stream` (thời gian)                | +241,3 %   | −0,8 % | −0,1 % | −0,1 % | −0,1 % | −0,1 %        |
| `gap_pr` (thời gian)                | +29,9 %    | −0,4 % | −0,3 % | −0,2 % | −0,0 % | +0,0 %        |
| `gap_bfs` (p99 trong controller)    | +111,7 %   | −0,7 % | −0,8 % | −0,8 % | +0,1 % | −1,0 %        |
| `sort` (p99 trong controller)       | +1 875,7 % | −0,3 % | −0,3 % | −0,3 % | −0,3 % | −0,3 %        |
| `xz` (p99 trong controller)         | +31,5 %    | +0,3 % | +0,3 % | +0,0 % | −0,3 % | +0,0 %        |

- Trên trace (tải cao, open-loop), timeout giữ được gần như nguyên vẹn lợi ích của open-page: ở mọi `T`, mọi workload nằm trong khoảng ±1 % so với open-page, trừ CPU tổng hợp (tốt hơn 0,4–2,0 %).
  Close-page thì mất từ 29,9 % tới 19,8 lần.
- Với AI, timeout còn nhỉnh hơn open-page 0,4–0,5 %.
  Lệnh PRE do timeout được gửi trong chu kỳ rảnh, nên không nằm trên đường đi của request sau: với `T = 50`, số row conflict giảm gần một nửa (13 109 xuống 6 794 ở seed 1), đổi thành row miss.
- `T` nhỏ đóng nhiều row: với `gap_bfs`, row hit giảm từ 61,2 % (open-page) xuống 24,4 % (`T = 50`), nhưng latency gần như không đổi.
  Mỗi row bị đóng sớm biến lần truy cập sau thành row miss: chậm hơn row hit 20 chu kỳ nếu cùng row, nhanh hơn row conflict 20 chu kỳ nếu khác row; hai phần này gần như bù nhau.
- Phép thử quan trọng của policy này là ở tải thấp và vòng kín, nơi close-page thắng (M10, `ptrchase`): xem phần gem5 (mục 8).

## 6. E4: AI và CPU dùng chung một MC

Mỗi trace trộn gồm phần CPU ở 20 % peak (1,19 GB/s đọc, 1,70 GB/s cả đọc và ghi) và phần AI ở 0, 25, 50 hoặc 75 % peak, 3 seed mỗi điểm.
Latency E2E được tách theo nguồn bằng địa chỉ: AI ở dưới 768 MiB, CPU từ 768 MiB trở lên.
Chỉ số là E2E p99 của CPU, vì AI cần bandwidth còn CPU cần latency.

| Tải AI | Tổng tải (DRAM, REF) | CPU E2E p99: REF | REC16    | REC16 với FCFS |
| ------ | -------------------- | ---------------- | -------- | -------------- |
| 0      | 1,70 GB/s            | 1 748 ns         | 1 466 ns | 1 819 ns       |
| 25 %   | 3,83 GB/s            | 2 524 ns         | 2 060 ns | 2 836 ns       |
| 50 %   | 5,96 GB/s            | 5 024 ns         | 3 892 ns | 5 269 ns       |
| 75 %   | 7,16 GB/s, quá tải   | 2,42 ms          | 1,20 ms  | 1,58 ms        |

![CPU E2E p99 theo tải AI](figures/mix_cpu_p99.png)

- Luồng AI làm latency của CPU tăng nhanh theo tải AI: với REF, E2E p99 của CPU tăng 44 % khi AI dùng 25 % peak và 2,9 lần khi AI dùng 50 % peak.
- Ở AI 75 %, tổng tải đưa vào (khoảng 8,1 GB/s) vượt khả năng phục vụ (REF phục vụ 7,16 GB/s, AI chỉ nhận 5,66 trong 6,40 GB/s yêu cầu), hàng đợi dài dần suốt trace và CPU chờ tới hàng ms.
  REC16 phục vụ được 7,60 GB/s nhờ refresh theo bank nên giảm một nửa p99 của CPU, nhưng vẫn quá tải.
  Một MC dùng chung vì vậy phải giữ tổng tải dưới khả năng phục vụ (7,16 GB/s với REF, 7,60 GB/s với REC16; đây là thông lượng ở điểm overload, không phải mức an toàn: ở 5,96 GB/s, E2E p99 của CPU đã gấp 2,7–2,9 lần lúc không có AI); trên mức đó, cần ưu tiên CPU hoặc giới hạn bandwidth của AI, những cơ chế mà DRAMsim3 chưa có.
- Cấu hình khuyến nghi (REC16) giảm E2E p99 của CPU 16,2 %, 18,4 % và 22,5 % ở tải AI 0, 25 và 50 %: lợi ích tăng theo tải AI.
- FR-FCFS vẫn cần cho MC dùng chung: với REC16, FCFS làm E2E p99 của CPU tăng 24–38 % ở mọi tải AI.
  Riêng AI không cần FR-FCFS (M6), nhưng khi chung MC với CPU, chọn FCFS làm CPU chịu thiệt.

## 7. E5: XOR với bit địa chỉ 16–18

XOR của M4 đổi bank theo bit row 0–2, tức bit địa chỉ 15–17.
Với L2 1 MiB, 16 way, dòng 64 B, chỉ số set là bit 6–15, nên một dòng bẩn bị đẩy ra và dòng mới đọc vào cùng set luôn có bit 15 giống nhau: khoảng 1/4 số cặp này vẫn rơi vào cùng bank, khác row (M8).
XOR1 (`bank_xor_row_shift = 1`) dùng bit row 1–3, tức bit địa chỉ 16–18, đều nằm trên chỉ số set.

| Trace     | Cặp cùng bank, khác row: XOR | XOR1   | Chỉ số: XOR so với REF | XOR1 so với REF |
| --------- | ---------------------------- | ------ | ---------------------- | --------------- |
| `stream`  | 25,6 %                       | 12,4 % | −1,8 %                 | −2,6 %          |
| `gap_pr`  | 24,4 %                       | 12,6 % | −1,1 %                 | −1,0 %          |
| `gap_bfs` | 25,8 %                       | 12,6 % | −38,9 %                | −43,2 %         |
| `sort`    | 25,9 %                       | 12,8 % | −15,2 %                | −19,6 %         |
| `xz`      | 25,0 %                       | 12,5 % | −3,6 %                 | −4,7 %          |

Chỉ số như M8: thời gian cho `stream` và `gap_pr`, latency đọc p99 trong controller cho ba trace còn lại (E5 không đổi kích thước hàng đợi).

- XOR1 giảm một nửa số cặp ghi–đọc trùng bank (12,4–12,8 %, đúng mức 1/8 của hai bank ngẫu nhiên) và tốt hơn hoặc bằng XOR ở cả 5 trace; khác biệt rõ nhất ở `gap_bfs` (−43,2 % so với −38,9 %) và `sort` (−19,6 % so với −15,2 %, row hit 79,3 % so với 74,5 %).
  Mỗi trace chỉ chạy một lần, nhưng chiều khác biệt giống nhau ở 4 trong 5 trace.
- Với AI (−0,04 % so với −0,1 % của XOR) và CPU tổng hợp (khác biệt không có ý nghĩa thống kê), XOR1 bằng XOR.
- Chi phí phần cứng như XOR: 3 cổng XOR, chỉ khác bit được lấy.
  Quy tắc chung: lấy bit XOR ở trên chỉ số set của cache cuối cùng (last-level cache); với L2 lớn hơn, cần dời các bit này lên tương ứng.
- So với cấu hình tốt nhất trong 16 cấu hình của M8 cho từng trace, open-page, XOR1, FR-FCFS kém 7,5 % với `stream` (tốt nhất là RoCoBa), bằng cấu hình tốt nhất với `gap_pr`, `sort` và `xz`, và tốt hơn cả 16 cấu hình với `gap_bfs` (1 228 so với 1 249 ns của BaRoCo).
  Với XOR của M4, khoảng cách lớn nhất là 8,4 % (`stream`); XOR1 vì vậy là mapping chung tốt nhất cho CPU trong các mapping đã thử.

## 8. gem5: bốn loại nhân, cấu hình khuyến nghi, timeout và XOR1

70 lượt gem5 (`results/m12_gem5/`), cùng hệ thống và workload với M10.
Kiểm tra trước: các lượt in-order REF và CLOSE với thư viện DRAMsim3 của commit `2a219a2` cho số liệu giống hệt M10 tới từng chu kỳ của từng nhân (`results/m12_gem5/tables.md`, mục Check).
Hai lượt XOR với nhân out-of-order có prefetcher trùng với cấu hình `OPEN_RoBaCo-XOR_FRFCFS` của 16 cấu hình, nên không chạy lại; phân tích dùng chung kết quả.
Mỗi cấu hình một lượt (gem5 tất định); khác biệt dưới khoảng 1 % không dùng để kết luận (M10).

### 8.1 Load theo loại nhân (REF)

Bandwidth và số lệnh trung bình trong command queue đo trong các epoch 1 ms trước khi chương trình đầu tiên kết thúc, tức lúc cả 4 chương trình còn chạy.

| Workload | Loại nhân               | Makespan (ms) | Bandwidth (GB/s) | Command queue | Row hit |
| -------- | ----------------------- | ------------- | ---------------- | ------------- | ------- |
| AI-gemv  | in-order                | 110,5         | 1,85             | 1,6           | 34,6 %  |
| AI-gemv  | in-order + prefetch     | 110,4         | 1,85             | 1,6           | 34,2 %  |
| AI-gemv  | out-of-order            | 52,2          | 3,93             | 7,1           | 79,9 %  |
| AI-gemv  | out-of-order + prefetch | 52,1          | 3,92             | 7,1           | 79,9 %  |
| CPU-mix  | in-order                | 535,7         | 2,58             | 2,9           | 14,9 %  |
| CPU-mix  | in-order + prefetch     | 523,5         | 4,03             | 10,1          | 33,5 %  |
| CPU-mix  | out-of-order            | 516,7         | 4,21             | 10,9          | 32,9 %  |
| CPU-mix  | out-of-order + prefetch | 521,9         | 5,20             | 19,4          | 39,1 %  |

Makespan của CPU-mix là thời gian của `ptrchase` (chuỗi đọc phụ thuộc), gần như không đổi theo loại nhân; ba chương trình còn lại nhanh hơn 1,6–3,6 lần với out-of-order + prefetch (`hashtable` 301,8 → 192,5 ms, `qsort` 157,3 → 86,6 ms, `stream` 364,0 → 100,3 ms).

### 8.2 E3: close-page và FCFS theo loại nhân

Close-page so với open-page (RoBaCo, FR-FCFS), thay đổi thời gian chạy:

| Chương trình       | in-order | in-order + prefetch | out-of-order | out-of-order + prefetch |
| ------------------ | -------- | ------------------- | ------------ | ----------------------- |
| AI-gemv (makespan) | +4,8 %   | +4,9 %              | +39,0 %      | +37,6 %                 |
| `ptrchase`         | −10,9 %  | +1,4 %              | −0,6 %       | +4,4 %                  |
| `hashtable`        | −1,1 %   | +26,6 %             | +33,9 %      | +46,8 %                 |
| `qsort`            | −0,8 %   | +8,2 %              | +10,8 %      | +18,7 %                 |
| `stream`           | −1,0 %   | +41,4 %             | +44,8 %      | +89,8 %                 |

Hình: `results/m12_gem5/figures/close_vs_open_by_cpu.png`.

- Lợi ích của close-page với `ptrchase` chỉ có ở nhân in-order không prefetcher; thêm prefetcher hoặc dùng out-of-order là mất.
- Với out-of-order + prefetch, FCFS (RoBaCo) làm `ptrchase`, `hashtable`, `qsort`, `stream` chậm hơn 3,4 %, 9,6 %, 7,4 %, 19,9 %; với XOR, FCFS làm `hashtable` chậm hơn 53 %. AI-gemv: FCFS +0,1 % (RoBaCo).
- Mapping với out-of-order + prefetch: XOR làm `hashtable` nhanh hơn 34,8 %, `stream` chậm hơn 6,4 %, AI-gemv chậm hơn 1,9 %; RoCoBa làm AI-gemv chậm hơn 7,4 % (ngược với in-order, −7,6 %); BaRoCo +125 % (AI-gemv) và +55 % (CPU-mix), vẫn do bank 0.

Thứ hạng 16 cấu hình (out-of-order + prefetch, theo makespan) so với M6, hệ số Spearman (số trong ngoặc là nhân in-order của M10):

| Workload | Chỉ số M6      | 16 cấu hình | Chỉ open-page | Chỉ close-page |
| -------- | -------------- | ----------- | ------------- | -------------- |
| AI-gemv  | bandwidth      | 0,85 (0,57) | 0,90 (0,40)   | 1,00 (1,00)    |
| CPU-mix  | read p99       | 0,12 (0,18) | 0,69 (0,81)   | −0,35 (0,08)   |
| CPU-mix  | E2E trung bình | 0,52 (0,49) | 0,86 (0,93)   | 0,32 (0,66)    |

Với AI-gemv, open-page đứng trước close-page như trên trace; khác biệt còn lại là BaRoCo (trace: open-page kém khoảng 3 %; gem5: chậm nhất).
Với CPU-mix, makespan do `ptrchase` quyết định, nên close-page, RoCoBa đứng đầu trong gem5 (`ptrchase` −9,1 %) dù ở hạng 15–16 theo read p99 trên trace.
Bảng đầy đủ: `results/m12_gem5/tables.md`.

### 8.3 E1, E2, E5 trong gem5

- REC16, in-order: AI-gemv −3,5 %, CPU-mix −3,4 % (`hashtable` −8,4 %, `stream` −7,0 %); REC32 như REC16 (makespan chênh dưới 0,1 %; command queue trung bình 1,5 lệnh).
- REC16, out-of-order + prefetch: AI-gemv −2,3 %; CPU-mix `ptrchase` −4,5 %, `hashtable` −9,2 %, `qsort` −6,1 %, `stream` −15,3 %.
- Timeout, in-order (makespan so với open-page): AI-gemv +1,8 % (T50), +1,4 % (T100), +2,8 % (T200), −0,6 % (T400), 0,0 % (T800); CPU-mix −10,4 %, −8,9 %, −6,5 %, −4,3 %, −2,0 %; close-page +4,8 % và −10,9 %.
  Hình: `results/m12_gem5/figures/timeout_minor.png`.
- Timeout, out-of-order + prefetch: T100 làm AI-gemv chậm hơn 7,7 %, nhưng `ptrchase` −10,6 %, `hashtable` −5,5 %, `qsort` +1,0 %, `stream` +1,9 %; T400: AI-gemv 0,0 %, `ptrchase` −5,9 %, `hashtable` −1,2 %, `qsort` +1,4 %, `stream` +0,7 %.
- XOR1, in-order: AI-gemv +0,6 % (XOR +0,9 %); CPU-mix `hashtable` −6,6 % (XOR −5,4 %), `stream` −5,8 % (XOR −4,5 %), `ptrchase` −1,4 % (XOR −1,2 %).
- XOR1, out-of-order + prefetch: AI-gemv +1,4 % (XOR +1,9 %); CPU-mix `ptrchase` −1,8 % (XOR −0,3 %), `hashtable` −6,3 % (XOR −34,8 %), `qsort` −4,0 % (XOR −1,4 %), `stream` −13,8 % (XOR +6,4 %): trái chiều, nguyên nhân chưa tách riêng.

## 9. Kết luận của M12

- E1: các thành phần của cấu hình khuyến nghi cộng dồn, không thành phần nào làm mất lợi ích của thành phần khác; REC16 cho AI 8,483 GB/s, E2E p99 của CPU tổng hợp −24,0 %, và mọi chương trình trong gem5 nhanh hơn REF 2–15 %.
- E2: policy timeout giữ lợi ích của open-page trên trace (trong ±1 %) và lấy lại phần lớn lợi ích của close-page trong gem5; T tốt nhất phụ thuộc workload: T = 400 an toàn cho MC dùng chung (không workload nào chậm hơn open-page quá 1,4 %, `ptrchase` −4,3 tới −5,9 %), T = 50–100 cho MC chỉ phục vụ CPU.
- E3: kết luận của trace đúng trong closed-loop khi nhân tạo đủ load: với out-of-order hoặc prefetcher, open-page và FR-FCFS lấy lại ưu thế; ngoại lệ close-page của M10 chỉ có với nhân in-order không prefetcher. Thứ hạng của trace khớp tốt với gem5 out-of-order + prefetch cho AI-gemv (Spearman 0,85, so với 0,57 với nhân in-order) và khớp khá cho CPU-mix trong cùng open-page (0,69–0,86); thứ hạng chung của CPU-mix vẫn yếu (0,12–0,52) vì makespan do `ptrchase` quyết định.
- E4: khi AI và CPU chung MC, load AI làm E2E p99 của CPU tăng 44 % (AI 25 % peak) và 2,9 lần (50 %); REC16 giảm 16–23 %, FCFS làm xấu thêm 24–38 %; tổng load phải dưới khả năng phục vụ (7,16 GB/s với REF, 7,60 GB/s với REC16).
- E5: XOR1 giảm một nửa số cặp ghi–đọc trùng bank và tốt hơn hoặc bằng XOR trên mọi trace và với nhân in-order; với nhân out-of-order + prefetch, XOR1 tốt hơn ở ba trong bốn chương trình của CPU-mix nhưng kém xa XOR với `hashtable` (−6,3 % so với −34,8 %). Cả hai đều tốt hơn RoBaCo; nên đo cả hai với workload đích.

## 10. Bổ sung sau review: độ mịn xen kẽ DMA của AI

Trace AI xen kẽ hai DMA (weights, KV) theo khối 2 KiB, mỗi khối nằm trong một row, nên kết luận "FCFS bằng FR-FCFS với AI" có thể chỉ là hệ quả của độ lớn khối.
`configs/matrices/m12_dma.json` chạy lại trace AI của M6 (open-page, RoBaCo, 3 seed) với `--dma-burst` từ 2 048 xuống 64 B; kết quả ở `results/m12_dma/` (30 lượt, simulator `2a219a2`), bảng do `scripts/analyze_m12_dma.py` sinh ra:

| Khối xen kẽ | FR-FCFS (GB/s) | FCFS (GB/s) | FCFS so với FR-FCFS | ACT, FR-FCFS / FCFS |
| ----------- | -------------- | ----------- | ------------------- | ------------------- |
| 2 048 B     | 7,998          | 7,998       | 0,0 %               | 42 788 / 42 788     |
| 512 B       | 7,909          | 7,909       | 0,0 %               | 57 189 / 57 189     |
| 256 B       | 7,806          | 7,806       | 0,0 %               | 73 689 / 73 680     |
| 128 B       | 7,804          | 7,498       | −3,9 %              | 76 102 / 106 598    |
| 64 B        | 7,758          | 6,593       | −15,0 %             | 85 310 / 172 584    |

FCFS chỉ bằng FR-FCFS khi mỗi luồng được đọc theo khối liên tục từ 256 B (bằng giới hạn 4 row hit liên tiếp của FR-FCFS); khuyến nghi scheduler cho MC chỉ phục vụ AI đổi thành FR-FCFS.
