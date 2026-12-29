# M3. Scheduler FCFS

## 1. Mục tiêu

Thêm scheduler FCFS vào DRAMsim3 để so sánh với FR-FCFS có sẵn, mà không làm đổi hành vi của FR-FCFS.
Milestone này ứng với tuần 3–6 của kế hoạch:
viết quy tắc FCFS, cài đặt bằng C++, kiểm tra các trường hợp request trước bị timing chặn, truy cập cùng bank và khác bank, đọc/ghi cùng địa chỉ, và vài request ghi ở cuối trace.

Điều kiện xong: một trace nhỏ cho thấy khác biệt đúng với định nghĩa; golden test vẫn đạt.

## 2. Quy tắc

DRAMsim3 có hai tầng chọn:

1. **Tầng request** (`Controller::ScheduleTransaction`): chuyển request từ read buffer và write buffer sang hàng đợi lệnh; ưu tiên đọc, gom ghi theo đợt (write drain).
   Tầng này **giống hệt nhau** cho cả hai scheduler.
2. **Tầng lệnh** (`CommandQueue::GetCommandToIssue`): mỗi bank có một hàng đợi lệnh (`queue_structure = PER_BANK`); mỗi chu kỳ, controller xét các hàng đợi theo vòng tròn và phát tối đa một lệnh.
   Scheduler chỉ khác nhau ở tầng này:

|                                                   | FR-FCFS (có sẵn)                                | FCFS (mới)                          |
| ------------------------------------------------- | ----------------------------------------------- | ----------------------------------- |
| Lệnh được xét trong một hàng đợi                  | Lệnh **đầu tiên đã sẵn sàng** theo thứ tự đến   | Chỉ **lệnh đầu hàng đợi** (cũ nhất) |
| Request trẻ hơn vượt request cũ đang chờ timing   | Được, nếu nó sẵn sàng trước (ví dụ một row hit) | Không bao giờ                       |
| PRECHARGE của request cũ khi còn row hit đang chờ | Hoãn lại, tối đa 4 row hit liên tiếp            | Phát ngay khi sẵn sàng              |
| Giữa các bank                                     | Vòng tròn: các bank chạy song song              | Như FR-FCFS                         |

Khóa cấu hình: `scheduler = FRFCFS | FCFS` trong `[system]`, mặc định `FRFCFS`.
Với `queue_structure = PER_RANK`, "đầu hàng đợi" là lệnh cũ nhất của cả rank, tức FCFS nghiêm ngặt trên mọi bank của rank đó.

## 3. Cách làm

- Cài đặt: commit `bfacc7e` (`src/command_queue.cc`: hàm `GetHeadIfReady`; `src/configuration.cc`: đọc khóa).
  Commit này cũng thêm mapping XOR (`bank_xor`), được trình bày ở M4.
  Scheduler được ghi vào phần `config` của báo cáo tóm tắt, nên mỗi kết quả tự ghi rõ nó dùng scheduler nào.
- Regression test mới:
  - `ctrl-fcfs_no_bypass`: FCFS phải có 0 row hit trên trace hai row xen kẽ, FR-FCFS phải có trên 25 %.
  - `ctrl-fcfs_completes`: trace ngẫu nhiên có xung đột đọc/ghi cùng địa chỉ chạy hết với cả PER_BANK và PER_RANK, watchdog không kích hoạt.
  - `run-bad_scheduler`: giá trị không hợp lệ bị từ chối với exit code 1.
- Kiểm tra FR-FCFS không đổi:
  - Sáu golden test đạt.
  - Ngoài ra đã so sánh từng byte `dramsim3.json` và `dramsim3epoch.json` giữa binary trước và sau thay đổi trên 8 loại DRAM (LPDDR4, DDR4, HBM2, GDDR6, DDR3, LPDDR3, ST-MRAM với PER_RANK, HMC), mỗi loại với generator random, stream và một trace: 46 lần so sánh, 0 khác biệt.
- Trình diễn trên config mục tiêu (`configs/matrices/m03.json`, simulator `bfacc7e`): 6 tình huống, mỗi tình huống chạy với cả hai scheduler; tình huống có thành phần ngẫu nhiên chạy 3 seed.

## 4. Kết quả

| Tình huống                                          | Scheduler | Bandwidth (GB/s) | Row hit | ACTIVATE | Read latency TB / p99 (ns) |
| --------------------------------------------------- | --------- | ---------------- | ------- | -------- | -------------------------- |
| `pp_1bank`: 4 096 lần đọc xen kẽ 2 row của 1 bank   | FR-FCFS   | 3,603            | 74,9 %  | 1 031    | 732 / 986                  |
|                                                     | FCFS      | 0,997            | 0,0 %   | 4 118    | 2 580 / 2 704              |
| `pp_8banks`: như trên, trên 8 bank                  | FR-FCFS   | 8,004            | 74,0 %  | 4 315    | 772 / 1 424                |
|                                                     | FCFS      | 5,808            | 0,0 %   | 16 468   | 1 018 / 1 700              |
| `seq_read`: 200 000 lần đọc tuần tự                 | FR-FCFS   | 8,001            | 98,0 %  | 4 096    | 425 / 899                  |
|                                                     | FCFS      | 8,001            | 98,0 %  | 4 096    | 425 / 899                  |
| `rand_read`: 200 000 lần đọc ngẫu nhiên             | FR-FCFS   | 5,781            | 0,02 %  | 200 988  | 899 / 2 870                |
|                                                     | FCFS      | 5,782            | 0,00 %  | 201 021  | 899 / 2 852                |
| `war_64k`: 20 000 lần đọc/ghi ngẫu nhiên trên 64 KB | FR-FCFS   | 7,553            | 81,4 %  | 3 450    | 1 034 / 2 727              |
|                                                     | FCFS      | 6,059            | 48,3 %  | 9 639    | 1 209 / 3 626              |
| `tail_writes`: 100 lần đọc, 5 lần ghi ở cuối        | FR-FCFS   | 6,54             | 95,2 %  | 5        | 31 / 46                    |
|                                                     | FCFS      | 6,54             | 95,2 %  | 5        | 31 / 46                    |

Tình huống `rand_read` và `war_64k` là trung bình của 3 seed (số ACTIVATE là trung bình nên có thể lẻ).

Nhận xét:

- **Đúng định nghĩa.** Với hai row xen kẽ trong một bank, FCFS không cho request nào vượt, nên mọi truy cập đều là row conflict (0 % hit, 4 118 ACTIVATE cho 4 096 request).
  FR-FCFS gom các row hit lại: tối đa 4 hit liên tiếp rồi mới đóng row, tức 1 miss + 3 hit mỗi nhóm, 75 %; đo được 74,9 %.
  Chênh lệch bandwidth là 3,6 lần.
- **Song song giữa các bank được giữ.** Trên 8 bank, FCFS vẫn đạt 5,81 GB/s (gấp 5,8 lần trường hợp 1 bank), vì khi một bank chờ tRP/tRCD thì bank khác truyền dữ liệu.
- **Khi không có gì để đổi thứ tự thì hai scheduler như nhau.** Với đọc tuần tự, request đã đến theo thứ tự row; với đọc ngẫu nhiên, gần như không có row hit nào để ưu tiên.
  Khác biệt giữa FR-FCFS và FCFS vì vậy phụ thuộc hoàn toàn vào workload, và là câu hỏi của M6–M7.
- **Đúng đắn.** Ở mọi tình huống, kể cả đọc/ghi cùng địa chỉ (`war_64k`, trung bình 475 và 498 lần đọc được phục vụ từ write buffer) và request ghi ở cuối trace, mọi request đều hoàn tất, không còn request chờ, trạng thái `OK`.

## 5. Đánh giá

Điều kiện xong được đáp ứng: trace nhỏ cho thấy FCFS không vượt (0 row hit) còn FR-FCFS vượt (74,9 %); golden test và so sánh từng byte xác nhận FR-FCFS không đổi; toàn bộ 52 regression test và 6 Catch test case đạt.

## 6. Vấn đề và giới hạn

- FCFS ở đây là FCFS **trong từng bank**; các bank vẫn được phục vụ xoay vòng.
  FCFS toàn kênh (một hàng đợi duy nhất cho mọi bank) tương ứng với `queue_structure = PER_RANK`, được thử ở M9.
- FR-FCFS của DRAMsim3 giới hạn 4 row hit liên tiếp trước khi cho request khác row precharge (chống bỏ đói).
  Ngưỡng này cố định trong code, không phải tham số cấu hình.
- Khi review, phát hiện hai lỗi có sẵn của DRAMsim3, không liên quan tới FCFS:
  - Cờ `rank_q_empty` không bao giờ được đặt lại, nên một rank không vào lại self-refresh sau lệnh đầu tiên.
    Cần sửa trước khảo sát self-refresh ở M9.
  - Với HBM, lệnh thứ hai trong cùng chu kỳ (`hbm_dual_cmd`) bị xóa khỏi hàng đợi trước khi kiểm tra có được phát hay không.
    Lỗi này không ảnh hưởng LPDDR4.

## 7. Đầu vào cho milestone sau

- M4 dùng cùng commit cho mapping XOR và row policy.
- M6 chạy mọi case chính với cả `scheduler = FRFCFS` và `FCFS`.
