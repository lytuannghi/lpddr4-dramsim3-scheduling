# Nguồn của các thông số LPDDR4

Bảng này cho biết mỗi thông số trong hai config LPDDR4 lấy từ đâu và được quy đổi ra chu kỳ thế nào:

- `experiments/lpddr4_scheduling/configs/LPDDR4_2133_x32.ini`: config mục tiêu của đề tài, tCK = 0,9375 ns.
- `configs/LPDDR4_8Gb_x16_2400.ini`: config mẫu của DRAMsim3, được sửa lại theo chuẩn, tCK = 0,8333 ns.

Tài liệu gốc là JESD209-4 (bản trong `Docs/references/JESD209-4.pdf`).
Trang ghi theo số trang in của JEDEC (số trang của file PDF = số trang in + 4).

## Quy tắc quy đổi

- Khoảng thời gian tối thiểu: số chu kỳ = làm tròn lên của (giá trị ns / tCK).
  Phép chia dùng tCK chính xác (1 / tần số clock), không dùng tCK đã làm tròn.
  Ví dụ ở LPDDR4-2400, tRRD = 10 ns × 1,2 GHz = 12, lấy 12; chia cho 0,8333 ns sẽ ra 12,0005 và làm tròn sai thành 13.
- Khoảng giữa hai lần refresh (tREFI, tREFIpb) là giá trị tối đa trung bình, nên làm tròn xuống.
- Dạng max(x ns, n nCK) lấy giá trị lớn hơn sau khi quy đổi.

## Tổ chức bộ nhớ

| Thông số          | 2133 x32                          | 2400 x64                           | Nguồn                                                     |
| ----------------- | --------------------------------- | ---------------------------------- | --------------------------------------------------------- |
| Số bank mỗi kênh  | 8                                 | 8                                  | Mục 3.1, bảng 2 "LPDDR4 SDRAM Addressing", trang 8        |
| Bank group        | không có (1 nhóm)                 | không có (1 nhóm)                  | LPDDR4 không có bank group; config cũ đặt sai 2 × 4       |
| Row mỗi kênh x16  | 32 768 (chip 8 Gb, 4 Gb mỗi kênh) | 65 536 (chip 16 Gb, 8 Gb mỗi kênh) | Mục 3.1, bảng 2, trang 8                                  |
| Column            | 1 024, page 2 KB                  | 1 024, page 2 KB                   | Mục 3.1, bảng 2, trang 8                                  |
| Burst length      | 16                                | 16                                 | Đặt BL16; tCCD = 8 tCK (bảng 89)                          |
| Thiết bị mỗi rank | 2 × x16 (bus 32 bit)              | 4 × x16 (bus 64 bit)               | Lựa chọn của config: các kênh x16 chạy đồng bộ (lockstep) |
| Rank, dung lượng  | 1 rank, 1 GB                      | 2 rank, 8 GB                       | Tính từ `channel_size`                                    |

## Latency theo tần số

Bản JESD209-4 trong repo ghi bảng RL/WL/nWR theo tần số là "available in next revision" (trang 18 và 20).
Giá trị dưới đây suy từ hai nguồn có trong bản này:

- Mã mode register: MR1 (mục 3.4.2) cho nWR, trang 18; MR2 (mục 3.4.3) cho RL, nRTP và WL, trang 20.
  Mỗi trường có 8 mã; tài liệu này giả định mã thứ k ứng với dải tần số thứ k của bảng 58, vì chuẩn không nêu trực tiếp ánh xạ này.
  WL dùng set A (MR2 OP[6] = 0).
- 8 dải tần số của bảng 58 "ODTLon and ODTLoff Latency Values", trang 139: ≤ 266, ≤ 533, ≤ 800, ≤ 1066, ≤ 1333, ≤ 1600, ≤ 1866, ≤ 2133 MHz.

Bản JESD209-4B có bảng RL/WL/nWR theo tần số; tài liệu này chưa đối chiếu với bản đó.

| Thông số     | 2133 (800 < f ≤ 1066 MHz, mã 011B) | 2400 (1066 < f ≤ 1333 MHz, mã 100B) | Khóa DRAMsim3       |
| ------------ | ---------------------------------- | ----------------------------------- | ------------------- |
| RL (DBI tắt) | 20                                 | 24                                  | `CL` (với `AL = 0`) |
| WL (set A)   | 10                                 | 12                                  | `CWL`               |
| nWR          | 20                                 | 24                                  | dùng để chọn `tWR`  |
| nRTP         | 8                                  | 10                                  | dùng để chọn `tRTP` |

## Timing

Các giá trị ns lấy từ bảng 89 "Core AC Timing" (trang 178) nếu không ghi khác.

| Thông số JEDEC | Giá trị JEDEC                                         | Khóa DRAMsim3      | 2133   | 2400   | Ghi chú                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| -------------- | ----------------------------------------------------- | ------------------ | ------ | ------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| tCK(avg)       | 0,9375 ns (2133,33 MT/s); 0,833 ns (2400)             | `tCK`              | 0,9375 | 0,8333 | Bảng 88, trang 177 có bin 2400; bin 2133 lấy chính xác 1 / 1066,67 MHz                                                                                                                                                                                                                                                                                                                                                                            |
| tRCD           | max(18 ns, 4 nCK)                                     | `tRCD`             | 20     | 22     |                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| tRPpb          | max(18 ns, 3 nCK)                                     | `tRP`              | 20     | 22     | tRPab = 21 ns (23 và 26 chu kỳ) không phải tham số riêng trong DRAMsim3: trước REFRESH, DRAMsim3 precharge từng bank                                                                                                                                                                                                                                                                                                                              |
| tRAS           | max(42 ns, 3 nCK)                                     | `tRAS`             | 45     | 51     | tRC = tRAS + tRPpb do DRAMsim3 tự tính                                                                                                                                                                                                                                                                                                                                                                                                            |
| tRRD           | max(10 ns, 4 nCK)                                     | `tRRD_S`, `tRRD_L` | 11     | 12     |                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| tFAW           | 40 ns                                                 | `tFAW`             | 43     | 48     |                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| tCCD           | 8 tCK (BL16)                                          | `tCCD_S`, `tCCD_L` | 8      | 8      | Ghi chú 1 của bảng 17                                                                                                                                                                                                                                                                                                                                                                                                                             |
| tPPD           | 4 tCK                                                 | `tPPD`             | 4      | 4      |                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| tRTP           | max(7,5 ns, 8 nCK)                                    | `tRTP`             | 8      | 10     | 2400: READ→PRECHARGE cần 9, READ w/AP→ACTIVATE cần nRTP = 10; DRAMsim3 chỉ có một tham số nên lấy 10 để không vi phạm cái nào                                                                                                                                                                                                                                                                                                                     |
| tWR            | max(18 ns, 4 nCK)                                     | `tWR`              | 21     | 25     | Bảng 17: WRITE→PRECHARGE = WL + 1 + BL/2 + RU(tWR/tCK). DRAMsim3 tính WL + BL/2 + `tWR`, nên `tWR` = RU(tWR/tCK) + 1. Ở 2400, auto-precharge dùng nWR = 24 > 22, nên lấy nWR + 1 = 25                                                                                                                                                                                                                                                             |
| tWTR           | max(10 ns, 8 nCK)                                     | `tWTR_S`, `tWTR_L` | 12     | 13     | Bảng 17 và 18: WRITE→READ = WL + 1 + BL/2 + RU(tWTR/tCK); `tWTR` = RU(tWTR/tCK) + 1                                                                                                                                                                                                                                                                                                                                                               |
| READ→WRITE     | RL + RU(tDQSCK max / tCK) + BL/2 − WL + tWPRE + tRPST | `tRTRS`            | 7      | 8      | Công thức của bảng 17 và 18 (trang 56–57). tDQSCK max = 3,5 ns (bảng 16, trang 48), tWPRE = 2 tCK (mục 4.7, trang 49), tRPST = 0,5 tCK (mục 4.4, trang 43): 24,5 → 25 (2133) và 27,5 → 28 (2400). Mục 4.5 (trang 46) và bảng 21 dùng RD(tRPST), cho 24 và 27: giá trị dùng ở đây dư 1 chu kỳ, vẫn an toàn. Mọi công thức này giả định DQ ODT tắt. DRAMsim3 tính RL + BL/2 − WL + `tRTRS`. Với nhiều rank, DRAMsim3 cũng dùng `tRTRS` khi đổi rank |
| tRFCab         | 180 ns (chip 8 Gb), 280 ns (chip 16 Gb)               | `tRFC`             | 192    | 336    | Bảng 26, trang 75. Bản trong repo ghi TBD cho chip 16 Gb; 280 ns lấy theo JESD209-4B, cũng là giá trị của datasheet Micron cho chip 16 Gb                                                                                                                                                                                                                                                                                                         |
| tRFCpb         | 90 ns (8 Gb), 140 ns (16 Gb)                          | `tRFCb`            | 96     | 168    | Như trên                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| tREFI          | 3,904 µs (≤ 85 °C)                                    | `tREFI`            | 4164   | 4684   | Bảng 26; làm tròn xuống                                                                                                                                                                                                                                                                                                                                                                                                                           |
| tREFIpb        | 488 ns                                                | `tREFIb`           | 520    | 585    | Bảng 26; làm tròn xuống                                                                                                                                                                                                                                                                                                                                                                                                                           |
| tRPRE, tWPRE   | 2 tCK                                                 | `tRPRE`, `tWPRE`   | 2      | 2      | Mục 4.4, trang 43 (tRPRE); mục 4.7, trang 49 (tWPRE)                                                                                                                                                                                                                                                                                                                                                                                              |
| tCKE           | max(7,5 ns, 4 nCK)                                    | `tCKE`             | 8      | 9      | Bảng 62 "Power-Down AC Timing", trang 149                                                                                                                                                                                                                                                                                                                                                                                                         |
| tXP            | max(7,5 ns, 3 nCK)                                    | `tXP`              | 8      | 9      | Bảng 89; bảng 62 ghi max(7,5 ns, 5 nCK), cho cùng kết quả                                                                                                                                                                                                                                                                                                                                                                                         |
| tSR            | max(15 ns, 3 nCK)                                     | `tCKESR`           | 16     | 18     | Thời gian tối thiểu ở self-refresh                                                                                                                                                                                                                                                                                                                                                                                                                |
| tXSR           | max(tRFCab + 7,5 ns, 2 nCK)                           | `tXS`              | 200    | 345    |                                                                                                                                                                                                                                                                                                                                                                                                                                                   |

Các khoảng cách lệnh mà DRAMsim3 suy ra từ những giá trị trên được kiểm tra bằng unit test `tests/test_timing.cc`, đối chiếu với công thức của bảng 17, 18 và 21.

## Sai lệch của mô hình DRAMsim3 cần biết

- Mỗi lệnh chiếm một chu kỳ trên bus lệnh.
  Ở LPDDR4, ACTIVATE và READ/WRITE chiếm 4 chu kỳ (hai lệnh con, mỗi lệnh 2 chu kỳ), PRECHARGE và REFRESH chiếm 2 chu kỳ.
  Với BL16 một burst chiếm 8 chu kỳ bus dữ liệu, nên bus lệnh đủ cho luồng row hit;
  với luồng nhiều row miss (ACTIVATE + READ + PRECHARGE = 10 chu kỳ lệnh cho 8 chu kỳ dữ liệu) mô hình có thể hơi lạc quan.
- Kênh 32 bit được mô phỏng như một kênh duy nhất (hai kênh x16 nhận cùng lệnh).
  Controller thật của LPDDR4 thường điều khiển hai kênh x16 độc lập.
- Mục `[power]` chưa được đối chiếu với datasheet; chỉ dùng để so sánh tương đối giữa các cấu hình.
- Lỗi đã sửa trong `src/timing.cc`: READ có auto-precharge tới ACTIVATE cùng bank trước đây là `AL + burst + tRTP + tRP`, thừa một burst (8 chu kỳ ở LPDDR4) so với JEDEC (AL + tRTP + tRP; LPDDR4: nRTP + tRPpb).
  Khoảng này chỉ là giới hạn thực sự khi READ đến muộn sau ACTIVATE của nó, vì tRC = tRAS + tRPpb = 65 chu kỳ thường lớn hơn.
  Đo ở M4: không đổi với tải chỉ đọc, bandwidth close-page tăng 1,7 % với luồng tuần tự có 30 % ghi.

## Ảnh hưởng của việc sửa config 2400

Bản gốc DRAMsim3, 30 000 chu kỳ, `write_drain_when_idle = false`:

| Generator | `average_bandwidth` trước | sau         | `average_read_latency` trước | sau           |
| --------- | ------------------------- | ----------- | ---------------------------- | ------------- |
| random    | 17,894 GB/s               | 12,729 GB/s | 1006,0 chu kỳ                | 1279,2 chu kỳ |
| stream    | 18,084 GB/s               | 16,861 GB/s | 583,0 chu kỳ                 | 623,5 chu kỳ  |

Hai file `tests/regression/golden/LPDDR4_8Gb_x16_2400_*.json` được tạo lại bằng bản gốc (`884f203`) trên config đã sửa.
Cách tạo được kiểm tra trước: chạy bản gốc trên config cũ cho ra đúng từng byte file golden cũ.
