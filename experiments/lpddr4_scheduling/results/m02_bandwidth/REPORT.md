# M2. Kiểm tra cách đo

## 1. Mục tiêu

Trước khi chạy bất kỳ phép quét nào, xác nhận rằng config M1 và cách đo cho số liệu đúng:

- Bandwidth đo được gần peak lý thuyết 8,533 GB/s với tải đọc tuần tự đủ lớn; giải thích phần chênh lệch bằng số.
- Mọi request trong trace được xử lý hết, kể cả request ghi cuối trace.
- Thống nhất định nghĩa và điểm bắt đầu, kết thúc của từng chỉ số; xác định có cần bỏ giai đoạn khởi động hay không.

Milestone này ứng với tuần 4 của kế hoạch.
Điều kiện xong: bandwidth đọc tuần tự gần 8,53 GB/s, chênh lệch được giải thích bằng số; có latency end-to-end.

## 2. Việc đã làm

- Thêm phép đo vào trace frontend (commit `4082edb`):
  thời gian một request chờ trước khi bộ nhớ nhận nó (`accept_delay`),
  và latency đọc end-to-end từ chu kỳ ghi trong trace tới lúc có dữ liệu (`e2e_read_latency`).
  Test `stats-e2e_latency` kiểm tra hai phép đo này.
- Viết `workloads/gen_micro.py` (trace có seed) và `scripts/run_cases.py`.
  Mỗi lần chạy, `run_cases.py` lưu một file truy vết gồm commit của simulator, sha256 của binary, config và trace, cùng lệnh chạy;
  rồi tổng hợp `summary.csv` (mỗi lần chạy một dòng) và `aggregate.csv` (trung bình, độ lệch chuẩn, nửa khoảng tin cậy 95 % theo seed).
- Chạy 8 thí nghiệm (`configs/matrices/m02.json`), mỗi thí nghiệm tách riêng một nguyên nhân gây chênh lệch so với peak.

## 3. Cách làm

### 3.1 Định nghĩa chỉ số

| Chỉ số              | Định nghĩa                                                                                                                                     | Nguồn trong output                        |
| ------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------- |
| Bandwidth           | (số lệnh READ + WRITE) × 64 B / cửa sổ hoạt động. Cửa sổ tính từ request đầu tiên được nhận tới khi lần truyền dữ liệu cuối kết thúc           | `performance.dram_average_bandwidth_gbps` |
| Utilization         | Bandwidth / 8,533 GB/s                                                                                                                         | `performance.bus_utilization_pct`         |
| Row-buffer hit rate | hit / (hit + miss + conflict). Hit: READ/WRITE vào row đang mở; miss: ACTIVATE vào bank đóng; conflict: ACTIVATE sau PRECHARGE do cần row khác | `counters`                                |
| Read latency        | Từ lúc controller nhận request tới lúc trả dữ liệu, chỉ request đọc phục vụ từ DRAM                                                            | `latency_cycles.dram_read_latency`        |
| Accept delay        | Chu kỳ bộ nhớ nhận request − chu kỳ ghi trong trace                                                                                            | `input.accept_delay_cycles`               |
| E2E read latency    | Chu kỳ có dữ liệu − chu kỳ ghi trong trace                                                                                                     | `input.e2e_read_latency_cycles`           |

Mọi latency tính bằng chu kỳ DRAM rồi nhân với tCK = 0,9375 ns.
p50, p95, p99 là phân vị nearest-rank tính trên toàn bộ mẫu, không phải trên histogram gom nhóm.
Bandwidth đếm byte theo số lệnh DRAM, không theo số callback, vì request ghi được báo hoàn tất trước khi xuống DRAM.

### 3.2 Thí nghiệm

| Case                  | Trace                                                                      | Mục đích                      |
| --------------------- | -------------------------------------------------------------------------- | ----------------------------- |
| `seq_read`            | 1 000 000 lần đọc tuần tự (64 MB), mọi request ở chu kỳ 0, tức tải bão hòa | Bandwidth cao nhất đạt được   |
| `seq_read_norefresh`  | Như trên, tREFI = 10^9                                                     | Tách phần mất do refresh      |
| `seq_write`           | 1 000 000 lần ghi tuần tự                                                  | So với đọc                    |
| `seq_mixed30`         | Tuần tự, 30 % ghi, 3 seed                                                  | Chi phí đổi chiều bus         |
| `rand_read`           | 1 000 000 lần đọc ngẫu nhiên trên 1 GB, 3 seed                             | Trường hợp xấu cho row buffer |
| `rand_read_norefresh` | Như trên, tREFI = 10^9                                                     | Tách refresh                  |
| `seq_read_light`      | 50 000 lần đọc tuần tự, mỗi 100 chu kỳ một request                         | Latency khi không có hàng đợi |
| `rand_read_light`     | 50 000 lần đọc ngẫu nhiên, mỗi 100 chu kỳ một request                      | Như trên, với row conflict    |

Mọi lần chạy dùng `-c 0` (chạy tới khi trace xong và bộ nhớ rảnh), simulator commit `4082edb`.

## 4. Kết quả

### 4.1 Bandwidth

| Case                  | Bandwidth (GB/s) | Utilization | Row hit | Ghi chú                   |
| --------------------- | ---------------- | ----------- | ------- | ------------------------- |
| `seq_read`            | 8,001            | 93,8 %      | 97,9 %  | Đạt mốc "gần 8,53 GB/s"   |
| `seq_read_norefresh`  | 8,533            | 100,0 %     | 98,4 %  | Không còn chênh lệch nào  |
| `seq_write`           | 7,994            | 93,7 %      | 98,0 %  | Như đọc                   |
| `seq_mixed30`         | 7,658 ± 0,001    | 89,7 %      | 97,8 %  | 18 776 lần đổi chiều bus  |
| `rand_read`           | 5,783 ± 0,005    | 67,8 %      | 0,02 %  | Gần như toàn row conflict |
| `rand_read_norefresh` | 6,177 ± 0,005    | 72,4 %      | 0,02 %  |                           |

(± là nửa khoảng tin cậy 95 % trên 3 seed.)

### 4.2 Giải thích chênh lệch

**Đọc tuần tự: toàn bộ 6,2 % chênh lệch là do refresh.**
Khi tắt refresh, bandwidth đạt đúng 8,533 GB/s:
mapping RoBaCo đặt các row liên tiếp ở các bank khác nhau, nên PRECHARGE và ACTIVATE của bank kế tiếp được làm song song với dữ liệu của bank hiện tại.
Khi bật refresh, 2 049 lệnh REFRESH × tRFC 192 chu kỳ = 393 408 chu kỳ, tức 4,61 % cửa sổ đo, đúng bằng tRFC/tREFI = 192/4164.
1,6 % còn lại (khoảng 68 chu kỳ mỗi lần refresh) là thời gian precharge mọi bank trước REFRESH và mở lại row sau đó.

**Đọc ngẫu nhiên: bị giới hạn bởi tRRD.**
Mỗi request cần một ACTIVATE, và hai ACTIVATE phải cách nhau tRRD = 11 chu kỳ,
nên bandwidth tối đa là 64 B / (11 × 0,9375 ns) = 6,206 GB/s.
Khi tắt refresh đo được 6,177 GB/s, tức 99,5 % giới hạn này.
tFAW (4 ACTIVATE trong 43 chu kỳ, tức 6,35 GB/s) lỏng hơn tRRD nên không phải giới hạn chính.

**Đọc/ghi lẫn: đổi chiều bus.**
Cửa sổ đo có 8 914 834 chu kỳ, trong đó dữ liệu chiếm 8 000 000 chu kỳ, thất thoát 914 834 chu kỳ:

- 9 388 lần đổi READ→WRITE, mỗi lần mất 25 − 8 = 17 chu kỳ so với hai burst liền nhau, và 9 388 lần WRITE→READ, mỗi lần mất 30 − 8 = 22 chu kỳ: tổng 366 132 chu kỳ.
- Refresh: 2 140 × 192 = 410 880 chu kỳ.
- Phần còn lại, 137 822 chu kỳ, là precharge và mở lại row quanh refresh, như ở đọc tuần tự.

### 4.3 Latency khi không có hàng đợi

| Case                             | p50                 | Tính tay                                | Trung bình            | p99                 |
| -------------------------------- | ------------------- | --------------------------------------- | --------------------- | ------------------- |
| `seq_read_light` (row hit)       | 29 chu kỳ (27,2 ns) | RL 20 + burst 8 = 28                    | 36,3 chu kỳ (34,0 ns) | 223 chu kỳ (209 ns) |
| `rand_read_light` (row conflict) | 69 chu kỳ (64,7 ns) | tRP 20 + tRCD 20 + RL 20 + burst 8 = 68 | 75,7 chu kỳ (71,0 ns) | 301 chu kỳ (282 ns) |

p50 chỉ hơn tính tay đúng 1 chu kỳ: chu kỳ controller nhận request vào hàng đợi lệnh.
p99 tăng lên khoảng 200–300 chu kỳ vì một số request rơi vào lúc refresh: tRFC = 192 chu kỳ.

### 4.4 Request được xử lý hết

Ở mọi case, số request đọc hoàn tất bằng số dòng READ của trace, và số lệnh WRITE xuống DRAM bằng số dòng WRITE.
Lúc kết thúc không còn request đọc hay ghi nào đang chờ (`pending_reads = pending_writes = 0`), và trạng thái đều là `OK`.
Request ghi cuối trace được ghi xuống DRAM nhờ điều kiện write drain khi rảnh (`write_drain_when_idle`, mặc định bật).

### 4.5 Giai đoạn khởi động

Bandwidth theo từng epoch 100 000 chu kỳ:

| Case          | Epoch đầu | Trung bình các epoch sau | Hệ số biến thiên | Chênh lệch epoch đầu |
| ------------- | --------- | ------------------------ | ---------------- | -------------------- |
| `seq_read`    | 8,016     | 8,000                    | 0,02 %           | +0,19 %              |
| `rand_read`   | 5,810     | 5,785                    | 0,27 %           | +0,43 %              |
| `seq_mixed30` | 7,664     | 7,657                    | 0,07 %           | +0,09 %              |

Giai đoạn khởi động làm lệch kết quả dưới 0,5 % ở epoch đầu, và trung bình cả lần chạy trùng với trung bình ổn định tới chữ số thập phân thứ ba.
Với trace từ khoảng 10^5 request trở lên, không cần bỏ giai đoạn khởi động.

### 4.6 Latency end-to-end với tải bão hòa

Ở các case bão hòa, mọi request ghi chu kỳ 0, nên latency end-to-end trung bình lên tới khoảng 4 ms:
nó chủ yếu là thời gian chờ trong frontend, khoảng nửa thời gian chạy.
Vì vậy:

- Với tải bão hòa (workload AI ở M5), chỉ số chính là bandwidth, và latency được báo theo định nghĩa của controller.
- Latency end-to-end chỉ dùng cho workload có tốc độ phát xác định (workload CPU), nơi nó cho biết cả thời gian chờ vì buffer đầy.

## 5. Đánh giá

Điều kiện xong được đáp ứng:

- Bandwidth đọc tuần tự 8,001 GB/s (93,8 % peak); 100 % phần chênh lệch được giải thích bằng refresh, có số liệu.
- Bandwidth đọc ngẫu nhiên khớp giới hạn tRRD tới 0,5 %.
- Latency khi tải nhẹ khớp tính tay tới 1 chu kỳ.
- Có latency end-to-end và cách dùng nó đã được thống nhất.

## 6. Vấn đề và giới hạn

- Bandwidth 100 % khi tắt refresh một phần nhờ DRAMsim3 coi mỗi lệnh chiếm một chu kỳ bus lệnh (M1, mục 6).
  Trên LPDDR4 thật, ACTIVATE và READ mỗi lệnh chiếm 4 chu kỳ; với 64 burst mỗi row thì bus lệnh vẫn đủ chỗ, nên ảnh hưởng ở đây rất nhỏ.
- Trace mở (open-loop) không phản ứng với latency của bộ nhớ.
  Phần vòng kín được kiểm tra ở M10 (gem5).

## 7. Đầu vào cho milestone sau

- `run_cases.py` và quy ước chỉ số trên được dùng cho mọi milestone sau.
- Quy tắc báo cáo: tải bão hòa báo bandwidth và latency của controller; tải có tốc độ phát báo thêm latency end-to-end.
- Giới hạn tham chiếu khi phân tích: 8,00 GB/s (tuần tự, có refresh) và 5,78 GB/s (ngẫu nhiên).
