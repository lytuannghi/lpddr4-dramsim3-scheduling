# M10. Mô phỏng vòng kín: gem5 RISC-V và DRAMsim3

## 1. Mục tiêu

Kiểm tra các kết luận rút ra từ trace (M6–M9) bằng một hệ thống chạy thật.
Với trace, request được phát theo thời điểm cố định, kể cả khi bộ nhớ chậm (trace mở, open-loop).
Với một CPU thật, lệnh phải chờ dữ liệu, nên bộ nhớ chậm làm chương trình chậm lại và tải giảm theo (vòng kín, closed-loop).
Câu hỏi: thứ tự của các cấu hình theo latency và bandwidth đo bằng trace có giữ nguyên khi chỉ số là thời gian chạy của chương trình không?

Milestone này không có trong kế hoạch 12 tuần; nó được thêm vào theo yêu cầu kết nối DRAMsim3 với một CPU RISC-V.

Điều kiện xong: hai workload chạy trên đủ 16 cấu hình; so sánh với kết luận từ trace, kèm số liệu.

## 2. Việc đã làm

- Hệ thống gem5 (`gem5/`, xem `gem5/README.md`): gem5 v26.0.0.0, chế độ SE (Syscall Emulation, chạy chương trình Linux mà không mô phỏng hệ điều hành).
  - 4 nhân RISC-V MinorCPU (in-order, RV64GC, gần với CVA6) ở 1 GHz, L1I và L1D 32 KiB riêng mỗi nhân.
  - L2 1 MiB 16 way dùng chung, dòng 64 B, không có prefetcher.
  - Bộ nhớ chính là DRAMsim3 của repo này (commit `d0a5a97`) với config `LPDDR4_2133_x32.ini`.
- Ba bản vá cho gem5 (`gem5/patches/`):
  - 0001: wrapper DRAMsim3 hỏi `WillAcceptTransaction()` trước mỗi request; không có bản vá, gem5 có thể đưa request ghi vào write buffer đã đầy.
  - 0002: thêm `#include <cstdint>` để biên dịch với GCC 13.
  - 0003 (tìm ở milestone này): auxv `AT_RANDOM` của RISC-V trỏ vào chuỗi argv, nên 16 byte argv bị ghi đè khi chương trình khởi động; benchmark nhận kích thước và seed qua tham số (AI-gemv truyền seed khác nhau cho mỗi nhân) nên sẽ chạy sai tham số.
- Ma trận `configs/matrices/m10.json` (sinh bằng `make_m10.py`): 2 workload × 16 cấu hình = **32 lượt chạy**; gem5 tất định nên mỗi cấu hình chạy một lần.
- Chạy bằng `scripts/run_gem5.py` (10 job song song, ngoài giờ), tổng hợp bằng `scripts/analyze_gem5.py`.

## 3. Workload

| Workload | Nhân 0                                                                                                            | Nhân 1                                                                           | Nhân 2                                                          | Nhân 3                                     |
| -------- | ----------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- | --------------------------------------------------------------- | ------------------------------------------ |
| CPU-mix  | `ptrchase`: duyệt danh sách liên kết ngẫu nhiên 16 MiB, 4 triệu bước; mỗi bước là một lần đọc phụ thuộc lần trước | `hashtable`: 1 triệu lần cập nhật ngẫu nhiên một bảng băm 32 MiB (đọc, sửa, ghi) | `qsort`: sắp xếp 512 K số 32 bit (2 MiB), chủ yếu duyệt tuần tự | `stream`: STREAM trên 3 mảng 8 MiB, 2 lượt |
| AI-gemv  | `gemv_int8`: nhân ma trận int8 4 096 × 4 096 (16 MiB) với vector, phép tính chính của pha decode LLM              | Như nhân 0, ma trận khác                                                         | Như nhân 0                                                      | Như nhân 0                                 |

Mỗi chương trình in một dòng kết quả kết thúc bằng `OK` khi tự kiểm tra đúng; một lượt chạy chỉ được tính khi cả 4 dòng là `OK`.

## 4. Chỉ số

- **Thời gian chạy của từng chương trình**: số chu kỳ của nhân chạy nó (`numCycles`, nhân dừng đếm khi chương trình kết thúc), ở 1 GHz.
- **Makespan**: thời gian mô phỏng tới khi chương trình cuối cùng kết thúc.
- Chỉ số DRAM của DRAMsim3 trong cùng lượt chạy: bandwidth trung bình, row hit, latency đọc.
- So sánh: mỗi phương án đổi một yếu tố so với tham chiếu open-page, RoBaCo, FR-FCFS (như M8); thứ tự 16 cấu hình theo makespan được so với thứ tự của M6 bằng hệ số tương quan hạng Spearman.

## 5. Kiểm tra dữ liệu

- 32/32 lượt chạy có exit code 0 và trạng thái `OK`; cả 128 dòng kết quả của các chương trình (4 dòng mỗi lượt) đều kết thúc bằng `OK`, tức chương trình tự kiểm tra kết quả tính toán là đúng.
- Cả 32 bản ghi cùng một binary gem5 (sha256 `fd1b95b1…`), cùng ba bản vá (sha256 ghi trong bản ghi), cùng thư viện DRAMsim3 (commit `d0a5a97`, sha256 `80eaabb9…`) và cùng binary benchmark của mỗi workload.
- Số lệnh mô phỏng (`simInsts`) giống hệt nhau trong 16 cấu hình của cùng workload: 345 061 588 lệnh (AI-gemv) và 234 201 862 lệnh (CPU-mix). Chương trình chạy đúng cùng một chuỗi lệnh; chỉ thời gian chờ bộ nhớ thay đổi theo cấu hình.
- Không có request nào bị DRAMsim3 từ chối (`read_rejects` = `write_rejects` = 0) trong mọi lượt chạy.
- Thời gian chạy trên máy host: 719–1 924 s mỗi lượt, tổng 44 655 s (12,4 giờ CPU), 10 job song song, từ 19:18 đến 20:40.
- Sau khi chạy, `run_gem5.py --reparse` được dùng để lấy thêm 5 chỉ số DRAMsim3 từ thư mục `runs/` (độ đầy command queue và số lần drain write buffer), không chạy lại gem5; các chỉ số cũ được so sánh và giữ nguyên.

Bảng đầy đủ: `tables.md`; số liệu từng lượt chạy: `summary.csv` và `cases/*.json`.

## 6. Kết quả

### 6.1 Trong vòng kín, tải bộ nhớ thấp

| Đại lượng                                  | AI-gemv | CPU-mix | M6, trace AI | M6, trace CPU |
| ------------------------------------------ | ------- | ------- | ------------ | ------------- |
| Bandwidth DRAM trung bình (GB/s)           | 1,83    | 1,71    | 8,00         | 3,40          |
| Phần trăm của peak 8,53 GB/s               | 21 %    | 20 %    | 94 %         | 40 %          |
| Latency đọc trung bình tại controller (ns) | 80      | 82      | 436          | 463           |
| Command queue trung bình, tất cả bank      | 1,56    | 1,55    | không đo     | không đo      |

Các số ở cấu hình tham chiếu (open-page, RoBaCo, FR-FCFS).

Latency đọc ở gem5 gần với latency của một request riêng lẻ: một row conflict cần tRP + tRCD + CL = 60 chu kỳ DRAM (56 ns) cộng thời gian truyền burst.
Theo định luật Little (số request đang chờ = tốc độ đến × thời gian chờ), ở CPU-mix có trung bình 19,9 triệu lần đọc/s × 82 ns ≈ 1,6 lần đọc đang được phục vụ trong controller.
Nghĩa là mỗi nhân chỉ có dưới một cache miss đang chờ: MinorCPU là nhân in-order, dừng ở lệnh đầu tiên dùng dữ liệu chưa về, và hệ thống không có prefetcher.
Trong trace của M6, request được phát theo thời điểm cố định bất kể bộ nhớ chậm, nên hàng đợi tích lũy và latency trung bình cao gấp 5–6 lần.

Dữ liệu của AI-gemv: DRAM đọc 2 107 490 dòng 64 B (128 MiB) và ghi 1 051 178 dòng (64 MiB).
Ma trận 4 × 16 MiB được đọc hai lần (lần đầu khi khởi tạo, do cache phải đọc dòng trước khi ghi, gọi là write-allocate; lần sau khi tính gemv) và ghi về DRAM một lần.
Vì vậy chỉ khoảng 1/3 lưu lượng DRAM của AI-gemv thuộc phép gemv; phần còn lại là pha khởi tạo ma trận.

### 6.2 Tác động của từng yếu tố

So với tham chiếu open-page, RoBaCo, FR-FCFS; số dương là chậm hơn.
Makespan là thời gian tới khi chương trình cuối cùng kết thúc.

| Thay đổi   | AI-gemv makespan | CPU-mix makespan | ptrchase | hashtable | qsort    | stream    |
| ---------- | ---------------- | ---------------- | -------- | --------- | -------- | --------- |
| FCFS       | −0,18 %          | +0,08 %          | +0,08 %  | +0,61 %   | +0,45 %  | +0,26 %   |
| Close-page | +4,76 %          | −10,95 %         | −10,95 % | −1,05 %   | −0,80 %  | −0,97 %   |
| RoBaCo-XOR | +0,93 %          | −1,19 %          | −1,19 %  | −5,40 %   | −2,07 %  | −4,52 %   |
| RoCoBa     | −7,61 %          | +0,80 %          | +0,80 %  | +2,86 %   | −1,02 %  | −0,55 %   |
| BaRoCo     | +58,27 %         | +82,13 %         | +82,13 % | +119,38 % | +58,15 % | +113,60 % |

![Thời gian chạy theo từng chương trình khi đổi một yếu tố, AI-gemv](figures/ai-gemv_effects.png)

![Thời gian chạy theo từng chương trình khi đổi một yếu tố, CPU-mix](figures/cpu-mix_effects.png)

gem5 tất định (cùng đầu vào cho cùng kết quả), nhưng một thay đổi nhỏ về timing làm đổi thứ tự xen kẽ request của 4 nhân.
Với AI-gemv, 4 nhân chạy cùng một chương trình, nên chênh lệch giữa các nhân trong cùng một thay đổi cho biết mức dao động do xen kẽ: ở FCFS, các nhân lệch nhau từ −0,76 % đến +0,61 %.
Vì vậy chênh lệch dưới khoảng 1 % được coi là không phân biệt được.

### 6.3 Scheduler: FCFS và FR-FCFS chỉ khác nhau khi hàng đợi đầy

| Mapping    | AI-gemv, open-page | CPU-mix, open-page | AI-gemv, close-page | CPU-mix, close-page |
| ---------- | ------------------ | ------------------ | ------------------- | ------------------- |
| RoBaCo     | −0,18 %            | +0,08 %            | 0,00 %              | +0,06 %             |
| RoCoBa     | −0,89 %            | +0,17 %            | 0,00 %              | −0,02 %             |
| BaRoCo     | +30,33 %           | +5,81 %            | 0,00 %              | 0,00 %              |
| RoBaCo-XOR | +0,45 %            | +0,08 %            | 0,00 %              | −0,01 %             |

Bảng trên là makespan của FCFS so với FR-FCFS ở cùng page policy và mapping.

FR-FCFS chỉ có lợi khi trong hàng đợi có nhiều request để chọn, trong đó có request trúng row đang mở.
Với trung bình 1,4–2,2 request trong toàn bộ command queue (mọi mapping trừ BaRoCo), hai scheduler gần như luôn chọn cùng một request.
Ngoại lệ là BaRoCo ở open-page: mọi request vào cùng một bank (mục 6.5), hàng đợi của bank đó đầy (tối đa 8, bằng `cmd_queue_size`), và FR-FCFS chọn được request trúng row; row hit của AI-gemv là 23,8 % với FR-FCFS và 0,0 % với FCFS, nên FCFS chậm hơn 30 %.
Ở close-page, row luôn được đóng sau mỗi lần truy cập nên không có row hit để FR-FCFS ưu tiên; hai scheduler cho kết quả giống hệt nhau với AI-gemv và lệch dưới 0,1 % với CPU-mix.
Kết quả này phù hợp với M9 (B1): lợi ích của FR-FCFS tăng theo tải; ở tải thấp hai scheduler gần như bằng nhau.

### 6.4 Page policy: close-page nhanh hơn với chương trình bị giới hạn bởi latency

Với CPU-mix, close-page làm makespan giảm 10,95 %, gần như toàn bộ do `ptrchase`: mỗi bước duyệt danh sách mất 127,7 ns với open-page và 113,7 ns với close-page (−14,0 ns).
`ptrchase` đọc ngẫu nhiên trong 16 MiB, nên gần như mọi lần đọc rơi vào một row khác row đang mở của bank.
Với open-page, DRAMsim3 giữ row mở cho tới khi có request tới row khác, nên lần đọc đó phải precharge rồi mới activate (tRP + tRCD + CL).
Với close-page, row đã được đóng ngay sau lần truy cập trước, nên lần đọc chỉ cần activate (tRCD + CL); khoản tiết kiệm là tRP = 20 chu kỳ = 18,75 ns, gần với 14,0 ns đo được.
Ở tham chiếu open-page, chỉ 14,9 % truy cập của CPU-mix trúng row, còn 78,1 % là row conflict, nên giữ row mở có hại nhiều hơn có lợi.
Ba chương trình còn lại chỉ nhanh hơn khoảng 1 %.

Với AI-gemv, open-page vẫn tốt hơn (close-page chậm hơn 4,76 %), vì các luồng đọc tuần tự có 34,6 % truy cập trúng row; mức chênh nhỏ hơn nhiều so với trace (M6: close-page giảm bandwidth AI từ 8,00 xuống 2,44 GB/s, −69 %).
Khác biệt về chiều tác động so với trace chỉ xảy ra ở CPU-mix: M8 cho close-page chậm hơn 30–1 876 % với trace CPU thật.
Trace phát request liên tục ở tải cao, nên row hit giữ được nhiều hơn và thời gian chờ trong hàng đợi khuếch đại chênh lệch thời gian phục vụ; trong vòng kín với nhân in-order, mỗi request gần như được phục vụ riêng lẻ và chỉ còn lại chênh lệch tRP.

### 6.5 Address mapping

- **BaRoCo chậm nhất** (+58 % AI-gemv, +82 % CPU-mix). Ở chế độ SE, gem5 cấp trang vật lý 4 KiB khi chương trình chạm tới trang lần đầu, theo thứ tự tăng dần từ địa chỉ 0 (`MemState::fixupFault` và `MemPool`). Dữ liệu của mỗi workload (64–74 MiB) nằm trọn trong 128 MiB đầu tiên, mà với BaRoCo, bit bank là bit cao nhất của địa chỉ, nên 128 MiB đầu tiên chính là bank 0. Số liệu xác nhận: command queue đạt tối đa 8 (một bank) thay vì 15–37 ở các mapping khác, và write buffer đầy 32 315 lần (AI-gemv) và 93 358–93 538 lần (CPU-mix) thay vì 0–413 lần ở các mapping khác. Kết quả này thuộc về cách cấp phát trang của SE: với một hệ điều hành cấp trang rải rác trên toàn bộ bộ nhớ, như trong trace thật của M8, BaRoCo lại có thể tốt.
- **RoCoBa tốt nhất cho AI-gemv** (−7,61 %); row hit tăng từ 34,6 % lên 49,0 % và latency đọc trung bình giảm 17 %. Với CPU-mix, RoCoBa chậm hơn 0,8 % (hashtable +2,9 %). Trong trace M6, RoCoBa và RoBaCo cho cùng bandwidth AI (7,99 và 8,00 GB/s). Nguyên nhân row hit cao hơn trong vòng kín chưa được tách riêng; có thể do cách 4 luồng xen kẽ và cách trang vật lý được cấp, khác với trace.
- **RoBaCo-XOR giúp CPU-mix một ít** (−1,19 % makespan; hashtable −5,4 %, stream −4,5 %; row hit +5,5 điểm phần trăm), cùng chiều với M8 (−1,1 % đến −38,9 %), và làm AI-gemv chậm hơn 0,93 %, trong mức dao động 1 %.

### 6.6 Cấu hình tốt nhất

| Workload | Tốt nhất                                                     | Tham chiếu open, RoBaCo, FR-FCFS | Open, RoBaCo-XOR, FR-FCFS |
| -------- | ------------------------------------------------------------ | -------------------------------- | ------------------------- |
| AI-gemv  | open-page, RoCoBa (FCFS hoặc FR-FCFS, cách nhau 0,9 %)       | +9,2 %                           | +10,2 %                   |
| CPU-mix  | close-page, RoBaCo-XOR (FCFS hoặc FR-FCFS, cách nhau 0,01 %) | +14,0 %                          | +12,7 %                   |

Không có cấu hình nào tốt nhất cho cả hai workload.
Cấu hình có mức chậm nhất so với tốt nhất nhỏ nhất trên cả hai là close-page, RoCoBa: +6,8 % với AI-gemv, +1,1 % với CPU-mix.
Cấu hình open-page, RoBaCo-XOR, FR-FCFS (rút ra từ M6–M9) chậm hơn tốt nhất 10,2 % (AI-gemv) và 12,7 % (CPU-mix) trong hệ này.

### 6.7 Mức thống nhất với thứ hạng của M6

Hệ số tương quan hạng Spearman đo mức giống nhau của hai thứ hạng: 1 là cùng thứ tự, 0 là không liên quan, −1 là ngược thứ tự.
Thứ hạng gem5 theo makespan được so với thứ hạng M6 theo chỉ số chính của workload (bandwidth AI, read p99 CPU) và theo latency end-to-end trung bình (E2E, thời gian từ lúc request có trong trace tới lúc có dữ liệu, gần nhất với thời gian nhân phải chờ). Cột E2E được thêm sau khi xem kết quả, nên chỉ có tính tham khảo.

| Workload | Chỉ số M6      | 16 cấu hình | Chỉ open-page | Chỉ close-page |
| -------- | -------------- | ----------- | ------------- | -------------- |
| AI-gemv  | bandwidth      | 0,57        | 0,40          | 1,00           |
| AI-gemv  | E2E trung bình | 0,57        | 0,40          | 1,00           |
| CPU-mix  | read p99       | 0,18        | 0,81          | 0,08           |
| CPU-mix  | E2E trung bình | 0,49        | 0,93          | 0,66           |

Trong cùng page policy, thứ hạng của trace dự đoán tốt thứ hạng trong vòng kín cho CPU-mix ở open-page (0,81–0,93) và AI-gemv ở close-page (1,00).
Thứ hạng chung của 16 cấu hình thống nhất yếu (0,18–0,57) vì hai khác biệt đã nêu: close-page tốt hơn cho CPU-mix trong vòng kín (mục 6.4), và RoCoBa tốt hơn cho AI-gemv (mục 6.5).

## 7. Đánh giá

M10 xác nhận các kết luận sau của M6–M9:

- BaRoCo rất xấu khi dữ liệu nằm liên tục trong bộ nhớ vật lý.
- FR-FCFS chỉ có lợi khi hàng đợi có nhiều request; ở tải thấp, FCFS bằng FR-FCFS.
- RoBaCo-XOR có lợi nhỏ cho CPU và gần như không ảnh hưởng tới AI.
- Open-page tốt hơn close-page cho luồng đọc tuần tự (AI).

M10 bổ sung một giới hạn cho kết luận về page policy: khi tải thấp và chương trình bị giới hạn bởi latency (nhân in-order, đọc phụ thuộc như `ptrchase`), close-page nhanh hơn open-page khoảng 11 % vì tránh được tRP trên mỗi row conflict.
Như vậy, open-page là lựa chọn đúng khi bộ nhớ chịu tải cao hoặc có luồng tuần tự (accelerator AI, DMA, nhiều nhân out-of-order); với một hệ chỉ có vài nhân in-order chạy chương trình truy cập ngẫu nhiên, close-page, hoặc một policy đóng row sau một khoảng thời gian rỗi (DRAMsim3 chưa mô hình hóa), sẽ tốt hơn.

Điều kiện xong của milestone đã đạt: hai workload chạy đủ 16 cấu hình, so sánh với trace có số liệu.

## 8. Giới hạn

- **Nhân in-order, không prefetcher**: mỗi nhân có dưới một miss đang chờ, nên tải chỉ khoảng 20 % peak. Một nhân out-of-order, một prefetcher, hoặc một accelerator AI có DMA sẽ đưa nhiều request đồng thời hơn, tức gần với điều kiện của trace hơn.
- **Chế độ SE**: trang vật lý được cấp liên tục từ địa chỉ 0, khác với Linux trên phần cứng thật; điều này quyết định kết quả của BaRoCo và ảnh hưởng tới row hit của mọi mapping.
- **AI-gemv có pha khởi tạo**: khoảng 2/3 lưu lượng DRAM là khởi tạo ma trận (write-allocate và ghi về), không phải gemv; chưa đo riêng vùng gemv.
- **Một lượt mỗi cấu hình**: chênh lệch dưới khoảng 1 % không phân biệt được với dao động do thay đổi thứ tự xen kẽ.
- **Phạm vi**: 2 workload, 4 nhân 1 GHz, L2 1 MiB, một config LPDDR4-2133 x32; không có refresh theo bank, không có self-refresh (giữ như M6).

## 9. Đầu vào cho M11

- Báo cáo tổng thêm một chương về vòng kín: các bảng ở mục 6.2, 6.3 và 6.7, hai hình `figures/*_effects.png`.
- Khuyến nghi về page policy cần ghi rõ điều kiện: open-page cho tải cao và luồng tuần tự; close-page hoặc policy đóng row theo thời gian rỗi cho hệ ít nhân in-order, tải thấp, truy cập ngẫu nhiên.
- Khuyến nghi tránh BaRoCo được củng cố thêm bằng số liệu vòng kín.
