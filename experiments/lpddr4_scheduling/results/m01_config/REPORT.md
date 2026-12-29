# M1. Config LPDDR4-2133 x32

## 1. Mục tiêu

Tạo config DRAMsim3 cho cấu hình mục tiêu của đề tài:
LPDDR4-2133, bus 32 bit, một channel.
Mọi thông số phải có nguồn trong JESD209-4.
Milestone này ứng với tuần 1–3 của kế hoạch: kiểm tra tCK, timing, `bus_width`/`device_width`, burst length, dung lượng, số rank và số bank.

Điều kiện xong: config chạy được; mỗi thông số có nguồn; regression test đạt.

## 2. Việc đã làm

- Viết config mục tiêu `configs/LPDDR4_2133_x32.ini` và bảng nguồn `configs/timing_sources.md`.
- Kiểm tra config mẫu `configs/LPDDR4_8Gb_x16_2400.ini` của repo; thấy sai so với JESD209-4 và sửa lại.
- Tìm và sửa một lỗi mô hình timing của DRAMsim3 (READ có auto-precharge tới ACTIVATE).
- Thêm unit test `tests/test_timing.cc` kiểm tra các khoảng cách lệnh với công thức JEDEC.
- Tạo lại hai golden test của config 2400 bằng DRAMsim3 gốc.

## 3. Cách làm

### 3.1 Tổ chức bộ nhớ

LPDDR4 có kênh rộng 16 bit.
"Bus 32 bit, một channel" được hiểu là hai kênh x16 chạy đồng bộ (lockstep), nhận cùng một lệnh;
đây cũng là cách tài liệu giới thiệu đề tài gọi là "một logical channel trong DRAMsim3".

| Thông số                     | Giá trị                   | Lý do                         |
| ---------------------------- | ------------------------- | ----------------------------- |
| `bus_width` / `device_width` | 32 / 16                   | 2 thiết bị x16 mỗi rank       |
| Bank                         | 8, không có bank group    | JESD209-4 mục 3.1             |
| Row × column mỗi thiết bị    | 32 768 × 1 024, page 2 KB | Chip 8 Gb, 4 Gb mỗi kênh      |
| Rank, dung lượng             | 1 rank, 1 GB              | `channel_size = 1024`         |
| BL, kích thước request       | 16, 64 byte               | 4 byte × 16                   |
| tCK                          | 0,9375 ns                 | 2133,33 MT/s, CK 1066,67 MHz  |
| Peak                         | 8,533 GB/s                | 64 B / (8 chu kỳ × 0,9375 ns) |

### 3.2 Timing

Mỗi giá trị lấy từ JESD209-4 và quy đổi ra chu kỳ theo quy tắc ghi trong `timing_sources.md`:
làm tròn lên với khoảng tối thiểu, làm tròn xuống với khoảng refresh.

Ba điểm cần lưu ý khi đưa công thức JEDEC vào DRAMsim3:

1. Bản JESD209-4 trong repo không có bảng RL/WL theo tần số.
   RL = 20, WL = 10 và nWR = 20 được suy từ mã mode register MR1/MR2 và 8 dải tần số của bảng 58.
2. DRAMsim3 không có số hạng "+ 1" trong các công thức WL + 1 + BL/2 + tWR và WL + 1 + BL/2 + tWTR của JEDEC,
   nên `tWR` và `tWTR` trong config bằng giá trị quy đổi cộng 1.
3. Khoảng READ→WRITE của JEDEC có thêm tDQSCK, preamble ghi và postamble đọc;
   DRAMsim3 chỉ cho chèn phần này qua `tRTRS`, nên `tRTRS = 7`.
   Với một rank, `tRTRS` không ảnh hưởng tới chỗ nào khác.

### 3.3 Kiểm tra

Unit test `tests/test_timing.cc` dựng đối tượng `Timing` của DRAMsim3 từ config,
rồi so 16 khoảng cách lệnh với giá trị tính tay từ bảng 17, 18 và 21 của JEDEC.
Ví dụ: ACT→READ = 20, READ→WRITE = 25, WRITE→READ = 30, WRITE→PRECHARGE = 39, READ w/AP→ACT = 28 chu kỳ.

## 4. Kết quả

### 4.1 Config mẫu 2400 của repo sai timing

| Thông số | Config cũ             | Quy ra ns | JESD209-4                  | Sau khi sửa |
| -------- | --------------------- | --------- | -------------------------- | ----------- |
| tRCD     | 15 chu kỳ             | 12,5 ns   | ≥ 18 ns                    | 22          |
| tRP      | 15                    | 12,5 ns   | ≥ 18 ns                    | 22          |
| tRAS     | 32                    | 26,6 ns   | ≥ 42 ns                    | 51          |
| tREFI    | 8660                  | 7,2 µs    | ≤ 3,904 µs                 | 4684        |
| RL / WL  | 17 / 14               |           | 24 / 12                    | 24 / 12     |
| tCCD     | 4 / 6 (có bank group) |           | 8 tCK, không có bank group | 8           |

Config cũ cho DRAM nhanh hơn chuẩn cho phép.
Với cùng bản DRAMsim3 gốc, sửa config làm bandwidth của generator random giảm từ 17,9 xuống 12,7 GB/s (−29 %)
và latency đọc trung bình tăng từ 1006 lên 1279 chu kỳ.
Đúng như cảnh báo trong tài liệu giới thiệu đề tài: không được dùng thẳng config mẫu.

### 4.2 Lỗi mô hình timing của DRAMsim3

DRAMsim3 tính khoảng READ có auto-precharge → ACTIVATE cùng bank là `AL + burst + tRTP + tRP`.
Chuẩn JEDEC (DDR3, DDR4 và LPDDR4) là AL + tRTP + tRP; với LPDDR4 là nRTP + tRPpb.
DRAMsim3 thừa một burst, tức 8 chu kỳ (7,5 ns) cho mỗi lần đọc ở close-page.
Ngay trong bảng của DRAMsim3, READ có auto-precharge → REFRESH dùng đúng `AL + tRTP + tRP`, nên đây là lỗi chứ không phải chủ ý.

Lỗi đã được sửa trong `src/timing.cc`.
Lỗi chỉ ảnh hưởng tới `row_buf_policy = CLOSE_PAGE`.
Mọi config trong `configs/` đều dùng OPEN_PAGE, nên các golden test và phép so sánh với bản gốc không đổi.
Tác động thực tế được đo ở M4 bằng cách chạy cùng thí nghiệm với simulator trước và sau khi sửa.
Tác động nhỏ: không đổi với tải chỉ đọc, và close-page tăng 1,7 % bandwidth với luồng tuần tự có 30 % ghi.
Lý do: ở LPDDR4-2133, khoảng ACTIVATE→ACTIVATE cùng bank là tRC = 65 chu kỳ, thường lớn hơn đường qua auto-precharge kể cả khi bị thừa 8 chu kỳ (20 + 8 + 20 + 8 = 56).
Khoảng thừa chỉ có tác dụng khi READ đến muộn ít nhất 29 chu kỳ sau ACTIVATE của nó.

### 4.3 Config mục tiêu chạy được

Chạy thử 200 000 chu kỳ với generator random:

| Mục               | Giá trị                                                                  |
| ----------------- | ------------------------------------------------------------------------ |
| DRAMsim3 đọc được | 1 channel × 1 rank, 8 bank, tCK 0,9375 ns, request 64 B, peak 8,533 GB/s |
| Bandwidth         | 4,61 GB/s (54,0 % peak)                                                  |
| Row buffer        | hit 0 %, miss 2,2 %, conflict 97,8 %                                     |

Con số hợp lý với tải ngẫu nhiên trên 1 GB:
gần như mọi truy cập là row conflict, và tRRD = 11 chu kỳ giới hạn tối đa một ACTIVATE mỗi 11 chu kỳ (khoảng 6,2 GB/s);
refresh và đổi chiều bus làm giảm tiếp.
Việc đo bandwidth chính xác với tải phù hợp thuộc M2.

### 4.4 Test

| Bộ test                          | Kết quả                                                                      |
| -------------------------------- | ---------------------------------------------------------------------------- |
| Catch (`make dramsim3test`)      | 54 assertion trong 5 test case đạt, gồm 2 test case mới về timing            |
| Regression (`run_regression.py`) | 46/46 đạt, gồm golden mới của config 2400                                    |
| Tạo golden                       | Bản gốc trên config cũ cho ra đúng từng byte golden cũ, nên cách tạo là đúng |

## 5. Đánh giá

Điều kiện xong được đáp ứng:
config chạy được, mỗi thông số có nguồn (`timing_sources.md`), regression và unit test đạt.

## 6. Vấn đề và giới hạn

- Giá trị tRFCab = 280 ns của chip 16 Gb (chỉ dùng cho config 2400) không có trong bản JESD209-4 của repo;
  lấy theo JESD209-4B và đối chiếu với datasheet Micron.
  Config mục tiêu 2133 không phụ thuộc vào giá trị này.
- DRAMsim3 coi mỗi lệnh chiếm một chu kỳ bus lệnh, trong khi lệnh LPDDR4 chiếm 2–4 chu kỳ.
  Với luồng nhiều row miss, kết quả có thể hơi lạc quan.
- Hai kênh x16 được mô phỏng chạy đồng bộ như một kênh 32 bit.
- Mục `[power]` chưa được kiểm chứng với datasheet; energy chỉ dùng để so sánh tương đối.

## 7. Đầu vào cho milestone sau

- M2 dùng `configs/LPDDR4_2133_x32.ini` để đo bandwidth gần peak và chuẩn hóa cách đo.
- M3 và M4 thêm `scheduler` và `bank_xor` vào cùng config này.
