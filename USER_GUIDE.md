# Hướng dẫn sử dụng DRAMsim3

Tài liệu này dành cho người lần đầu làm việc với repo.
Đọc lần lượt từ mục 1 đến mục 4 là đủ để build và chạy mô phỏng đầu tiên; các mục sau dùng để tra cứu khi cần.
Mọi lệnh trong tài liệu được chạy từ thư mục gốc của repo, trừ khi ghi rõ khác.

Tài liệu tham khảo khác trong repo:

- [README.md](README.md): tài liệu gốc bằng tiếng Anh, mô tả đầy đủ tùy chọn và thống kê.
- [CHANGELOG.md](CHANGELOG.md): danh sách thay đổi so với DRAMsim3 gốc.
- [Docs/report/BAO_CAO_THAY_DOI_DRAMSIM3/](Docs/report/BAO_CAO_THAY_DOI_DRAMSIM3/): báo cáo chi tiết từng thay đổi (vấn đề, lý do, cách sửa, kết quả đo).

## 1. DRAMsim3 là gì

DRAMsim3 là bộ mô phỏng bộ nhớ DRAM chính xác theo từng chu kỳ clock (cycle-accurate): ở mỗi chu kỳ, nó cập nhật trạng thái của bộ nhớ, nên biết chính xác mỗi lệnh được gửi xuống DRAM vào chu kỳ nào.
DRAMsim3 không lưu giá trị dữ liệu; nó chỉ mô phỏng thời gian và trạng thái.
Bạn đưa vào một file cấu hình mô tả chip DRAM và controller (mục 1.1), cùng một workload, tức danh sách các request đọc và ghi mà bộ nhớ phải phục vụ.
Workload là một file trace (mục 5) hoặc một generator có sẵn trong chương trình, tự sinh request liên tục (mục 6).
DRAMsim3 mô phỏng từng chu kỳ và cho ra thống kê: băng thông, độ trễ, số lệnh DRAM, năng lượng.

```text
file cấu hình (.ini) ──┐
                       ├──> dramsim3main ──> thống kê (.json, .txt), báo cáo tóm tắt
workload: trace hoặc   │
generator có sẵn ──────┘
```

### 1.1 DRAM và controller hoạt động thế nào

Mỗi chip DRAM chia thành nhiều bank; mỗi bank là một mảng ô nhớ xếp theo hàng (row) và cột (column).
Bộ điều khiển bộ nhớ (memory controller, gọi tắt là controller) nằm giữa CPU và DRAM: nó nhận các request đọc, ghi và đổi mỗi request thành các lệnh gửi xuống chip.
Muốn đọc hoặc ghi, controller phải mở row cần dùng bằng lệnh ACTIVATE (ACT), rồi mới gửi lệnh READ (RD) hoặc WRITE (WR).
Row đang mở nằm trong row buffer của bank, nên các truy cập tiếp theo vào cùng row rất nhanh.
Muốn dùng row khác trong cùng bank, controller phải đóng row đang mở bằng lệnh PRECHARGE (PRE).
Ô nhớ DRAM mất dần điện tích nên phải được nạp lại định kỳ bằng lệnh REFRESH (REF); trong lúc refresh, bank không đọc ghi được.
Một nhóm chip cùng làm việc song song gọi là một rank.
Các rank nối với controller qua một bus dữ liệu gọi là kênh (channel); mỗi kênh có controller riêng.

### 1.2 Các khái niệm dùng trong tài liệu

| Khái niệm                 | Ý nghĩa                                                                                                                                                                                         |
| ------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Chu kỳ (cycle)            | Một nhịp clock của DRAM; độ dài một chu kỳ là `tCK` (ns) trong file cấu hình                                                                                                                    |
| Request                   | Một yêu cầu đọc hoặc ghi một khối dữ liệu tại một địa chỉ, gửi tới controller; kích thước khối cố định theo cấu hình (kích thước request, mục 5.2)                                              |
| Lệnh DRAM (command)       | Thao tác controller gửi xuống chip: ACT, RD, WR, PRE, REF. Mỗi request cần đúng một RD hoặc WR, có thể thêm ACT và PRE                                                                          |
| Trace                     | File văn bản liệt kê các request, mỗi dòng một request kèm chu kỳ gửi (mục 5)                                                                                                                   |
| Frontend                  | Phía gửi request tới DRAMsim3: phần đọc trace hoặc generator của `dramsim3main`, hoặc một bộ mô phỏng CPU dùng DRAMsim3 làm thư viện (mục 10)                                                   |
| Read buffer, write buffer | Hai hàng đợi trong controller giữ các request đọc và ghi đã nhận, chưa đổi thành lệnh DRAM. Buffer đầy thì controller từ chối (reject) request mới, frontend phải gửi lại sau                   |
| Command queue             | Hàng đợi giữ các lệnh DRAM đã tạo, chờ tới chu kỳ được phép gửi theo các ràng buộc timing của chuẩn DRAM                                                                                        |
| Posted write              | Request ghi được báo hoàn tất cho frontend ngay khi vào write buffer; controller ghi xuống DRAM sau                                                                                             |
| Bus turnaround            | Bus dữ liệu dùng chung cho đọc và ghi; mỗi lần đổi chiều (đọc sang ghi hoặc ngược lại) bus phải nghỉ vài chu kỳ                                                                                 |
| Write drain               | Để giảm bus turnaround, controller ưu tiên đọc, gom các request ghi trong write buffer rồi gửi liền một đợt; mỗi đợt là một write drain (mục 7.3)                                               |
| Forwarding                | Request đọc tới địa chỉ đang có request ghi chờ trong write buffer được trả dữ liệu ngay từ write buffer, không truy cập DRAM                                                                   |
| Write merge               | Hai request ghi cùng địa chỉ cùng nằm trong write buffer được gộp lại; DRAM chỉ nhận một lệnh WR                                                                                                |
| Row hit, miss, conflict   | Row cần dùng đang mở (chỉ cần RD hoặc WR); bank chưa mở row nào (cần ACT trước); bank đang mở row khác (cần PRE rồi ACT)                                                                        |
| Băng thông (bandwidth)    | Lượng dữ liệu truyền qua bus DRAM mỗi giây (GB/s). Băng thông đỉnh (peak) là mức tối đa lý thuyết của bus                                                                                       |
| Độ trễ (latency)          | Số chu kỳ từ lúc controller nhận request tới lúc request xong: với đọc là lúc dữ liệu về; với ghi là lúc dữ liệu của lệnh WR truyền xong trên bus, không phải lúc báo hoàn tất của posted write |
| p50, p95, p99             | Percentile của độ trễ: p99 là giá trị mà 99 % request không vượt quá; p50 là trung vị                                                                                                           |
| Stall                     | Chuỗi chu kỳ liên tiếp controller không gửi được lệnh RD hay WR nào trong khi vẫn còn request chờ                                                                                               |
| Watchdog                  | Bộ đếm stall trong mỗi controller; khi stall dài tới `watchdog_cycles` chu kỳ (mặc định 10 000), mô phỏng dừng với lỗi thay vì chạy tiếp và cho thống kê sai                                    |
| Exit code                 | Số nguyên chương trình trả cho shell khi kết thúc, xem bằng `echo $?`: 0 OK, 1 lỗi, 2 có cảnh báo (mục 8.4)                                                                                     |

## 2. Cấu trúc thư mục

| Thư mục, file         | Nội dung                                                                                                                                       |
| --------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `configs/`            | 86 file cấu hình cho DDR3, DDR4, LPDDR, LPDDR3, LPDDR4, GDDR5, GDDR5X, GDDR6, HBM, HBM2, HMC và STT-MRAM, một loại bộ nhớ từ tính (`ST-*.ini`) |
| `src/`                | Mã nguồn C++ của bộ mô phỏng                                                                                                                   |
| `ext/`                | Thư viện ngoài đi kèm (đọc file ini, JSON, định dạng chuỗi, tham số dòng lệnh, unit test Catch)                                                |
| `scripts/`            | Script Python: chạy hàng loạt, sinh trace, vẽ biểu đồ, tạo testbench Verilog                                                                   |
| `tests/example.trace` | Trace mẫu gồm 38 374 request, dùng cho lần chạy đầu tiên                                                                                       |
| `tests/regression/`   | Regression test của `dramsim3main` (mục 11.1)                                                                                                  |
| `tests/test_*.cc`     | Unit test C++ (mục 11.2)                                                                                                                       |
| `Docs/`               | Tài liệu dự án: đề tài, kế hoạch, tài liệu tham khảo, báo cáo tuần, báo cáo thay đổi, báo cáo đánh giá                                         |
| `CMakeLists.txt`      | Build bằng CMake (khuyến nghi)                                                                                                                 |
| `Makefile`            | Build bằng make khi không có CMake                                                                                                             |

Khi làm theo tài liệu, bạn sẽ tạo thêm các thư mục `build/`, `out/`, `traces/`, `sweep/`, `my_configs/` và `batch_*/` ở thư mục gốc.
Các thư mục này nằm trong `.gitignore`, nên không hiện trong `git status`.

## 3. Cài đặt

### 3.1 Phần mềm cần có

| Phần mềm                 | Dùng để                                                             | Cài trên Ubuntu                                     |
| ------------------------ | ------------------------------------------------------------------- | --------------------------------------------------- |
| g++ hỗ trợ C++11, `make` | Build bộ mô phỏng                                                   | `sudo apt install build-essential`                  |
| CMake 3.5 trở lên        | Build bằng CMake (khuyến nghi; không có thì dùng Makefile, mục 3.3) | `sudo apt install cmake`                            |
| Python 3                 | Regression test và các script trong `scripts/`                      | `sudo apt install python3`                          |
| matplotlib, numpy        | Vẽ biểu đồ (không bắt buộc, mục 8.6)                                | `sudo apt install python3-matplotlib python3-numpy` |

Không có quyền `sudo` thì cài CMake, matplotlib và numpy vào một môi trường ảo Python (virtual environment: một thư mục riêng chứa Python và các thư viện của bạn).
Không dùng `pip install` hay `pip install --user` trực tiếp: từ Ubuntu 23.04, lệnh này bị chặn với lỗi `externally-managed-environment`.

```bash
python3 -m venv ~/venv-dramsim3
~/venv-dramsim3/bin/pip install cmake matplotlib numpy
export PATH=~/venv-dramsim3/bin:$PATH   # thêm dòng này vào ~/.bashrc để lần sau không phải gõ lại
```

Nếu lệnh đầu báo `ensurepip is not available`, máy thiếu gói `python3-venv`; hãy nhờ người quản trị máy cài gói này.

### 3.2 Build bằng CMake (khuyến nghi)

Chạy từ thư mục gốc của repo:

```bash
mkdir -p build
cd build
cmake ..
make -j4
cd ..
```

`make -j4` biên dịch bốn file cùng lúc; cả bước build mất khoảng 20 giây.
Trong lúc build, trình biên dịch in vài cảnh báo (`warning:`) từ các thư viện trong `ext/`, ví dụ `identifier 'char8_t' is a keyword in C++20`; các cảnh báo này vô hại.
Build thành công khi dòng cuối là `[100%] Built target dramsim3main`.

Kết quả:

- `build/dramsim3main`: chương trình mô phỏng chạy từ dòng lệnh.
- `libdramsim3.so` ở thư mục gốc: thư viện để gắn DRAMsim3 vào chương trình khác (mục 10).

CMake mặc định build kiểu Release, tức bật tối ưu `-O3` để chạy nhanh.
Sau khi kéo mã mới về (`git pull`), chỉ cần chạy lại `make -j4` trong `build/`.

Bản build có mô hình nhiệt (thermal model, `cmake .. -DTHERMAL=1`) cần thư viện SuperLU_MT trong thư mục `ext/SuperLU_MT_3.1`.
Thư mục này không có trong repo, nên bản build đó chưa dùng được.

### 3.3 Build bằng Makefile

```bash
make -j4
```

Kết quả là `dramsim3main.out` và `libdramsim3.so` ở thư mục gốc.
Makefile theo dõi cả các file header, nên sau `git pull` chỉ cần chạy lại `make -j4`.
Khi build bằng Makefile, thay mọi chỗ `./build/dramsim3main` hoặc `build/dramsim3main` trong tài liệu này bằng `./dramsim3main.out`, kể cả trong lệnh chạy regression test và `scripts/batch_run.py`.

### 3.4 Kiểm tra bản build

```bash
./build/dramsim3main -h
python3 tests/regression/run_regression.py --binary build/dramsim3main
```

Lệnh đầu in hướng dẫn dùng và các tùy chọn của chương trình (mục 6).
Lệnh thứ hai chạy regression test: bộ phép thử tự động, chạy lại sau mỗi lần sửa mã để chắc chắn các hành vi đã kiểm tra không bị hỏng (mục 11.1).
Mỗi phép thử in một dòng `PASS` hoặc `FAIL`.
Bộ test chạy trong khoảng 10 giây; mọi phép thử phải `PASS`, và dòng cuối có dạng `N passed, 0 failed`.
Bỏ `--binary` thì script tự tìm `build/dramsim3main`, rồi tới `dramsim3main.out`.

## 4. Chạy mô phỏng đầu tiên

```bash
mkdir -p out
./build/dramsim3main configs/DDR4_8Gb_x8_3200.ini -c 0 -t tests/example.trace -o out
```

Ý nghĩa từng phần:

| Phần                           | Ý nghĩa                                                                                                                     |
| ------------------------------ | --------------------------------------------------------------------------------------------------------------------------- |
| `configs/DDR4_8Gb_x8_3200.ini` | File cấu hình: DDR4, chip 8 Gb (gigabit), mỗi chip 8 bit dữ liệu (x8), tốc độ 3200 MT/s (triệu lần truyền dữ liệu mỗi giây) |
| `-c 0`                         | Chạy đến khi trace gửi hết và mọi request hoàn tất                                                                          |
| `-t tests/example.trace`       | File trace dùng làm workload                                                                                                |
| `-o out`                       | Thư mục ghi kết quả; phải tạo trước, nếu không kết quả bị ghi vào thư mục hiện tại                                          |

Lần chạy mất khoảng 5 đến 10 giây; trong lúc chạy, màn hình không in gì.
Cuối lần chạy, chương trình in báo cáo tóm tắt (run summary); phần đầu và phần cuối trông như sau:

```text
======================================================================
DRAMsim3 run summary
======================================================================
Config     configs/DDR4_8Gb_x8_3200.ini
           DDR4, 1 ch x 2 rank, tCK 0.630 ns, peak 25.40 GB/s
           read buffer 32, write buffer 32, command queue 8 (PER_BANK)
           write drain: threshold 8, when idle on
...
Run        14712495 cycles (9268.9 us), trace done and memory idle
...
Status     OK
======================================================================
```

Các con số trên máy bạn có thể lệch vài chu kỳ so với ví dụ.
Lần chạy đúng kết thúc bằng `Status OK`, và lệnh `echo $?` chạy ngay sau đó in `0` (exit code, mục 8.4).
`DRAM bandwidth` trong phần `Performance` chỉ khoảng 0.26 GB/s, tức khoảng 1 % băng thông đỉnh, vì `tests/example.trace` là workload rất nhẹ: 38 374 request trải trên khoảng 14,7 triệu chu kỳ.
Các file kết quả chi tiết nằm trong thư mục `out/` (mục 8.1).

Cách đọc báo cáo tóm tắt:

| Phần               | Xem gì                                                                                                                                                                                           |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `Config`           | Chuẩn DRAM, số kênh và rank, `tCK`, băng thông đỉnh, scheduler và bank XOR, kích thước read buffer, write buffer, command queue, và chính sách write drain (mục 7.3)                             |
| `Input`            | File trace, số dòng và số request, kết quả kiểm tra trace: số dòng có chu kỳ nhỏ hơn dòng trước (`cycle going backwards`) và số địa chỉ không căn chỉnh (`unaligned`, mục 5.2)                   |
| `Run`              | Số chu kỳ đã mô phỏng và lý do dừng: với `-c 0` là `trace done and memory idle` (trace đã gửi hết và bộ nhớ không còn việc), với `-c N` là `cycle limit reached`                                 |
| `Requests`         | Số request đã trả về, được forwarding từ write buffer, gửi tới DRAM, chưa hoàn tất khi dừng (`pending`), và số lần bị từ chối vì buffer đầy (`refused`)                                          |
| `DRAM commands`    | Số lệnh RD, WR, ACT, PRE, REF; tỉ lệ row hit, miss, conflict trên tổng số lần truy cập row (dòng `row buffer (of row accesses)`, cộng lại 100 %); số bus turnaround                              |
| `Performance`      | Băng thông DRAM và phần trăm so với đỉnh; độ trễ đọc chỉ tính request phục vụ từ DRAM (`DRAM only`) và tính cả forwarding (`incl. buffer`); độ trễ ghi; trung bình (`avg`), p50, p95, p99, `max` |
| `Queues`           | Số request trung bình và lớn nhất trong mỗi buffer và queue (occupancy), phần trăm thời gian ở write drain, số write drain theo nguyên nhân (`full`, `threshold`, `idle`, mục 7.3)               |
| `Energy and power` | Năng lượng tổng và theo thành phần (ACT, RD, WR, REF, và `background` là phần tiêu thụ nền ở mọi chu kỳ), công suất trung bình, năng lượng mỗi bit                                               |
| `Health`           | Watchdog có dừng lần chạy không, và stall dài nhất                                                                                                                                               |
| `Status`           | `OK`, `WARNING` hoặc `ERROR`, kèm lý do (mục 8.4)                                                                                                                                                |

## 5. Đầu vào: trace

### 5.1 Định dạng

Mỗi dòng là một request gồm ba trường cách nhau bởi khoảng trắng:

```text
<địa chỉ hệ 16> <READ hoặc WRITE> <chu kỳ hệ 10>
```

Ví dụ một trace viết tay:

```text
# dòng bắt đầu bằng # là chú thích, dòng trống được bỏ qua
0x00000000 READ  0
0x00000040 READ  4
0x00001000 WRITE 10
0x00001000 READ  20
```

Quy tắc:

- Địa chỉ viết ở hệ 16, có hoặc không có tiền tố `0x`, và phải nằm trong dung lượng của cấu hình (mục 5.2).
- Loại request là `READ` hoặc `WRITE`, không phân biệt chữ hoa chữ thường; mọi từ khác là lỗi.
- Chu kỳ là số nguyên không âm hệ 10, tính theo clock DRAM của cấu hình đang chạy (mỗi chu kỳ dài `tCK` ns).
  Request được gửi tại chu kỳ đó, hoặc muộn hơn nếu buffer đầy.
  Vì vậy, cùng một trace chạy trên hai cấu hình có `tCK` khác nhau sẽ gửi request với nhịp thời gian thực khác nhau.
- Các dòng nên xếp theo chu kỳ tăng dần.
  Dòng có chu kỳ nhỏ hơn dòng trước chỉ gây cảnh báo (exit code 2), và request của dòng đó được gửi ngay khi đọc tới.
- Dòng có thể kết thúc bằng `\n` hoặc `\r\n` (kiểu Windows); dòng cuối không cần ký tự xuống dòng.
- BOM (byte order mark: vài byte vô hình mà một số trình soạn thảo trên Windows thêm vào đầu file UTF-8) ở đầu file được chấp nhận.
- Trace không có request nào (file rỗng, hoặc chỉ có chú thích và dòng trống) cho cảnh báo `trace contains no requests` và exit code 2.

Để thử, tạo thư mục `traces/` bằng `mkdir -p traces`, lưu ví dụ trace viết tay ở trên vào file `traces/hand.trace` bằng trình soạn thảo, rồi chạy:

```bash
./build/dramsim3main configs/DDR4_8Gb_x8_3200.ini -c 0 -t traces/hand.trace -o out
```

Lần chạy kết thúc sau khoảng 60 chu kỳ với `Status OK`.
Trong phần `Requests`, dòng `served by the write buffer` có 1 request đọc: request READ ở chu kỳ 20 đọc đúng địa chỉ vừa được ghi ở chu kỳ 10, nên được trả dữ liệu ngay từ write buffer (forwarding).
Với `LPDDR4_8Gb_x16_2400`, kích thước request là 128 byte, nên địa chỉ `0x40` bị cảnh báo không căn chỉnh và exit code là 2 (mục 5.2).

Trước chu kỳ đầu tiên, `dramsim3main` đọc qua toàn bộ trace một lần để kiểm tra, nên một dòng sai ở cuối một trace dài được báo ngay thay vì sau nhiều giờ mô phỏng.
Dòng sai đầu tiên dừng chương trình với exit code 1, kèm thông báo chỉ rõ file, số dòng và lý do:

```text
trace.txt:2: error: unknown operation 'RD' (expected READ or WRITE): "0x2000 RD 20"
```

Với trace rất lớn đã được kiểm tra từ trước, tùy chọn `--skip-trace-check` bỏ bước kiểm tra này để tiết kiệm thời gian; khi đó dòng sai chỉ được báo lúc mô phỏng đọc tới dòng đó.

Trace cũng có thể được đọc qua pipe, ví dụ đọc thẳng một trace nén bằng gzip mà không cần giải nén ra đĩa (thay `traces/big.trace.gz` bằng file của bạn):

```bash
./build/dramsim3main configs/DDR4_8Gb_x8_3200.ini -c 0 -t <(zcat traces/big.trace.gz) -o out
```

Cú pháp `<(lệnh)` của bash đưa đầu ra của một lệnh vào chương trình dưới dạng một file chỉ đọc được một lần (pipe).
Vì pipe không đọc lại được, `dramsim3main` tự bỏ bước kiểm tra trước và in một dòng `NOTE: ... is not a regular file (pipe, FIFO or device), so it is read once and not checked before the run`.
Dòng sai trong trace dạng pipe chỉ được báo lúc mô phỏng đọc tới dòng đó.
Trong báo cáo tóm tắt, tên trace hiện dưới dạng `/dev/fd/63`, là tên mà bash đặt cho pipe.

### 5.2 Kích thước request và địa chỉ hợp lệ

Mỗi request đọc hoặc ghi trọn một khối dữ liệu.
Kích thước khối này, gọi là kích thước request, bằng `bus_width / 8 * BL` byte.
Trong đó `bus_width` là số bit của bus dữ liệu của một kênh (khóa trong mục `[system]` của file cấu hình), còn `BL` (burst length) là số lần truyền dữ liệu liên tiếp cho một lệnh RD hoặc WR (khóa trong mục `[dram_structure]`).
Ví dụ: 64 byte với `DDR4_8Gb_x8_3200` (64 / 8 × 8), 128 byte với `LPDDR4_8Gb_x16_2400` (64 / 8 × 16).
File `dramsim3_summary.json` ghi giá trị này ở khóa `memory.config.request_size_bytes` (mục 8.1).

Địa chỉ nên chia hết cho kích thước request (gọi là địa chỉ căn chỉnh, aligned).
Địa chỉ không chia hết chỉ gây cảnh báo (exit code 2), nhưng hai địa chỉ khác nhau trong cùng một khối bị coi là hai khối khác nhau: chúng không được write merge và không được forwarding.
Khi tự sinh trace, hãy làm tròn địa chỉ xuống bội số của kích thước request.

Địa chỉ phải nhỏ hơn dung lượng của cấu hình, bằng `channel_size` × `channels` trong mục `[system]`, với `channel_size` tính bằng MB.
Ví dụ `DDR4_8Gb_x8_3200`: 16384 MB × 1 kênh = 16 GB, nên địa chỉ phải nhỏ hơn `0x400000000`.
Địa chỉ vượt dung lượng là lỗi (exit code 1).

### 5.3 Sinh trace bằng script

Script có sẵn `scripts/trace_gen.py` sinh trace ngẫu nhiên hoặc tuần tự:

```bash
python3 scripts/trace_gen.py -s random -f dramsim3 -n 10000 -i 10 -o traces
```

File được ghi vào `traces/dramsim3_random_i10_n10000_rw2.trace`; tên file ghép từ kiểu địa chỉ và các giá trị `-i`, `-n`, `-r`.

| Tùy chọn | Ý nghĩa                                                                                    |
| -------- | ------------------------------------------------------------------------------------------ |
| `-s`     | Kiểu địa chỉ: `random` (ngẫu nhiên), `stream` (tuần tự) hoặc `mix` (trộn hai kiểu)         |
| `-f`     | Định dạng trace; dùng `dramsim3` (script còn sinh được định dạng cho các bộ mô phỏng khác) |
| `-n`     | Số request                                                                                 |
| `-i`     | Khoảng cách giữa hai request liên tiếp (chu kỳ)                                            |
| `-r`     | Tỉ lệ đọc trên ghi (mặc định 2, tức 2 đọc : 1 ghi)                                         |
| `-g`     | Dung lượng vùng địa chỉ, tính bằng GB (mặc định 4)                                         |
| `-o`     | Thư mục ghi file trace (tự tạo nếu chưa có)                                                |

Địa chỉ ngẫu nhiên của script này không căn chỉnh, nên lần chạy trên trace đó kết thúc với cảnh báo `unaligned` và exit code 2.

Đoạn Python sau sinh trace ngẫu nhiên đã căn chỉnh: 20 000 request, 30 % là ghi, hai request liên tiếp cách nhau 8 chu kỳ.

```python
import os
import random

LINE = 64        # kích thước request (mục 5.2): 64 với DDR4_8Gb_x8_3200, 128 với LPDDR4_8Gb_x16_2400
SPACE = 8 << 30  # vùng địa chỉ 8 GB; phải nhỏ hơn dung lượng của cấu hình (mục 5.2)
r = random.Random(1)  # seed (giá trị khởi tạo bộ sinh số ngẫu nhiên) cố định: chạy lại cho đúng cùng trace

os.makedirs("traces", exist_ok=True)
with open("traces/my.trace", "w") as f:
    for i in range(20000):
        addr = r.randrange(SPACE) // LINE * LINE  # làm tròn xuống bội số của LINE
        op = "WRITE" if r.random() < 0.3 else "READ"
        f.write(f"0x{addr:X} {op} {i * 8}\n")
```

Lưu đoạn trên vào file `traces/gen_trace.py` và chạy `python3 traces/gen_trace.py` từ thư mục gốc của repo; script tạo file `traces/my.trace`.
Trên `DDR4_8Gb_x8_3200`, trace này làm bus dữ liệu bận khoảng 50 % thời gian, nặng hơn nhiều so với `tests/example.trace`.
Với `LPDDR4_8Gb_x16_2400`, đặt `LINE = 128`, nếu không lần chạy sẽ báo địa chỉ không căn chỉnh.

## 6. Các chế độ chạy

Trong bảng dưới, `dramsim3main` là `./build/dramsim3main`, `CFG` là file cấu hình, `TRACE` là file trace và `DIR` là thư mục kết quả.

| Lệnh                                     | Khi nào dùng                                                                                                                                                                  |
| ---------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `dramsim3main CFG -c 0 -t TRACE -o DIR`  | Mặc định nên dùng: chạy đến khi trace xong. Nếu chạy cố định N chu kỳ dài hơn trace, các chu kỳ rảnh ở cuối làm băng thông trung bình giảm và năng lượng mỗi bit tăng         |
| `dramsim3main CFG -c N -t TRACE -o DIR`  | Chỉ mô phỏng N chu kỳ đầu của trace. Nếu trace chưa gửi hết, lần chạy kết thúc với cảnh báo `trace not fully read` và exit code 2                                             |
| `dramsim3main CFG -s random -c N -o DIR` | Generator ngẫu nhiên: mỗi chu kỳ gửi tối đa một request tới địa chỉ ngẫu nhiên, 1/3 là ghi, nhanh nhất mà controller nhận; cho biết băng thông tối đa khi truy cập ngẫu nhiên |
| `dramsim3main CFG -s stream -c N -o DIR` | Generator tuần tự: đọc hai mảng và ghi một mảng theo địa chỉ liên tiếp, nên có nhiều row hit                                                                                  |

Các tùy chọn dòng lệnh:

| Tùy chọn             | Ý nghĩa                                                                                                                                                                            |
| -------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `-c N`               | Số chu kỳ mô phỏng (mặc định 100 000); `-c 0` chạy đến khi trace xong. Giá trị phải là số nguyên không âm chỉ gồm chữ số; giá trị có dấu, có chữ hoặc quá lớn là lỗi (exit code 1) |
| `-t FILE`            | File trace (không được là thư mục); khi có `-t`, tùy chọn `-s` bị bỏ qua và chương trình in một dòng `NOTE` báo việc này                                                           |
| `-s random\|stream`  | Generator có sẵn (viết tắt `r`, `s`); giá trị khác là lỗi `unknown -s value` (exit code 1). Generator không bao giờ tự kết thúc nên cần `-c N` với N > 0                           |
| `-o DIR`             | Thư mục kết quả; nếu không có `-o` hoặc thư mục chưa tồn tại, kết quả được ghi vào thư mục hiện tại                                                                                |
| `--skip-trace-check` | Không kiểm tra trace trước khi chạy (mục 5.1); không có `-t` thì tùy chọn này bị bỏ qua, kèm một dòng `NOTE`                                                                       |
| `-h`                 | In hướng dẫn dùng và các tùy chọn                                                                                                                                                  |

Với generator, luôn còn request đang chờ khi dừng, nên dòng `pending at the end` trong báo cáo tóm tắt hiện `n/a` (không áp dụng).

## 7. File cấu hình

### 7.1 Chọn file cấu hình

Phần lớn tên file theo mẫu `<CHUẨN>_<dung lượng chip>_x<số bit dữ liệu của chip>_<tốc độ MT/s>.ini`.
Ví dụ `LPDDR4_8Gb_x16_2400.ini` là chip LPDDR4 8 Gb, mỗi chip 16 bit dữ liệu, tốc độ 2400 MT/s.
Một số file không theo mẫu này: GDDR và HBM không ghi tốc độ, HMC ghi dung lượng theo GB và số link, `ST-*.ini` là STT-MRAM, còn `ddr3_debug.ini` và `ddr4_debug.ini` dùng để gỡ lỗi.
Các ví dụ trong tài liệu dùng `DDR4_8Gb_x8_3200.ini` và `LPDDR4_8Gb_x16_2400.ini`.

### 7.2 Các mục trong file

| Mục                | Nội dung                                                                                                   |
| ------------------ | ---------------------------------------------------------------------------------------------------------- |
| `[dram_structure]` | Chuẩn (`protocol`), số bank group, bank, row, column, số bit dữ liệu của chip, burst length (`BL`)         |
| `[timing]`         | `tCK` và các ràng buộc timing, tính bằng số chu kỳ (`CL`, `tRCD`, `tRP`, `tRAS`, ...)                      |
| `[power]`          | Điện áp và dòng điện tiêu thụ (các thông số IDD lấy từ datasheet của chip), dùng để tính năng lượng        |
| `[system]`         | Dung lượng kênh, số kênh, độ rộng bus, ánh xạ địa chỉ, các hàng đợi và chính sách của controller (mục 7.3) |
| `[other]`          | `epoch_period`, `output_level`, `output_prefix` (giải thích dưới bảng)                                     |

Ràng buộc timing là khoảng cách tối thiểu, tính bằng chu kỳ, giữa hai lệnh DRAM; ví dụ `tRCD` là khoảng cách tối thiểu từ ACT tới RD hoặc WR trên cùng bank.
Ánh xạ địa chỉ (`address_mapping`) là cách tách một địa chỉ thành kênh, rank, bank, row và column.

Ba khóa của mục `[other]`:

- `epoch_period`: độ dài một epoch, tính bằng chu kỳ.
  Hết mỗi epoch, thống kê của epoch đó được ghi thêm vào `dramsim3epoch.json`; trong các file mẫu, một epoch dài khoảng 1 ms.
- `output_level`: 0 chỉ ghi `dramsim3.json`; 1 (mặc định) ghi thêm `dramsim3.txt` và `dramsim3epoch.json`; 2 in thêm thống kê của từng epoch ra màn hình.
- `output_prefix`: phần đầu tên các file kết quả, mặc định `dramsim3`.

### 7.3 Tham số của controller

Các khóa sau nằm trong mục `[system]`; khóa nào không ghi thì dùng giá trị mặc định.

| Khóa                    | Mặc định           | Ý nghĩa                                                                                                                                        |
| ----------------------- | ------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `queue_structure`       | theo file          | `PER_BANK`: mỗi bank có một command queue riêng; `PER_RANK`: các bank của một rank dùng chung một command queue                                |
| `cmd_queue_size`        | theo file          | Số lệnh tối đa của mỗi command queue                                                                                                           |
| `unified_queue`         | `false`            | `true`: dùng một hàng đợi chung (unified queue) cho cả request đọc và ghi, phục vụ theo thứ tự đến, thay cho read buffer và write buffer riêng |
| `trans_queue_size`      | 32                 | Kích thước unified queue khi `unified_queue = true`; đồng thời là giá trị mặc định của hai khóa dưới                                           |
| `read_buffer_size`      | `trans_queue_size` | Số request tối đa của read buffer, mỗi kênh                                                                                                    |
| `write_buffer_size`     | `trans_queue_size` | Số request tối đa của write buffer, mỗi kênh                                                                                                   |
| `write_drain_threshold` | 8                  | Bắt đầu write drain khi write buffer có nhiều hơn số request này và command queue trống                                                        |
| `write_drain_when_idle` | `true`             | Bắt đầu write drain khi không còn request đọc nào chờ và command queue trống; `false` để cho đúng kết quả của DRAMsim3 gốc (mục 9.3)           |
| `watchdog_cycles`       | 10000              | Watchdog dừng lần chạy với lỗi khi stall dài tới số chu kỳ này; 0 để tắt watchdog                                                              |
| `scheduler`             | `FRFCFS`           | Cách chọn lệnh trong mỗi command queue: `FRFCFS` gửi lệnh đầu tiên đã sẵn sàng, `FCFS` chỉ xét lệnh cũ nhất (giải thích dưới bảng)             |
| `bank_xor`              | `false`            | `true`: XOR chỉ số bank với các bit thấp của row (permutation-based bank interleaving), để các row liên tiếp của một bank rải ra nhiều bank    |

"Theo file" nghĩa là mỗi file mẫu trong `configs/` tự ghi giá trị của khóa đó.

Controller bắt đầu một write drain khi một trong ba điều kiện sau thỏa, xét theo thứ tự; điều kiện đầu tiên thỏa là nguyên nhân của write drain đó, được đếm riêng trong thống kê:

- `full`: write buffer đầy.
- `threshold`: write buffer có nhiều hơn `write_drain_threshold` request và command queue trống.
- `idle`: khóa `write_drain_when_idle` đang bật, read buffer không còn request đọc nào và command queue trống.

Mỗi write drain gửi số request ghi bằng số request có trong write buffer lúc bắt đầu, rồi controller quay lại phục vụ đọc.

Không đặt `watchdog_cycles` nhỏ hơn thời gian một lệnh REFRESH chặn bank (`tRFC` trong mục `[timing]`, ví dụ 392 chu kỳ với `LPDDR4_8Gb_x16_2400`), nếu không watchdog sẽ dừng nhầm một lần chạy bình thường.
Thống kê `max_stall_cycles` cho biết stall dài nhất của một lần chạy, giúp chọn ngưỡng.

Khóa cũ `write_buf_size` không còn tác dụng; file cấu hình còn dùng khóa này nhận một cảnh báo lúc chạy.

Khóa `scheduler` quyết định lệnh nào của một command queue được gửi trong mỗi chu kỳ; controller vẫn xét lần lượt các command queue (round-robin) với cả hai giá trị, nên các bank khác nhau vẫn làm việc song song:

- `FRFCFS` (mặc định, scheduler của DRAMsim3 gốc): gửi lệnh đầu tiên theo thứ tự trong queue đã sẵn sàng về timing, nên một row hit có thể vượt lệnh cũ hơn đang chờ precharge; lệnh PRECHARGE được giữ lại khi còn row hit của row đang mở trong queue, tối đa 4 row hit liên tiếp.
- `FCFS`: chỉ xét lệnh cũ nhất của queue; nếu lệnh đó chưa sẵn sàng thì queue đó không gửi gì trong chu kỳ này, và lệnh mới hơn không bao giờ vượt lên, kể cả row hit.
  Với `queue_structure = PER_RANK`, lệnh cũ nhất là lệnh cũ nhất của cả rank, nên các bank trong một rank được phục vụ đúng theo thứ tự đến.

Read buffer, write buffer và write drain hoạt động giống nhau với cả hai giá trị.
Giá trị phân biệt chữ hoa chữ thường; giá trị khác `FRFCFS` và `FCFS` là lỗi cấu hình (exit code 1).

Khóa `bank_xor = true` đổi chỉ số bank sau khi tách địa chỉ theo `address_mapping`: chỉ số bank trong rank (`bankgroup * banks_per_group + bank`) được XOR với các bit thấp của row rồi tách lại thành bank group và bank.
Row, column, rank và kênh không đổi, và mỗi địa chỉ vẫn ứng với đúng một vị trí riêng.
Nhờ vậy các request đi qua những row liên tiếp của cùng một bank được rải ra nhiều bank, nên ít row conflict hơn.
Khóa này cần số bank là lũy thừa của 2 và không dùng được với HMC.

### 7.4 Tạo cấu hình riêng

Không sửa trực tiếp các file trong `configs/`, vì regression test dùng chúng.
Sao chép ra thư mục `my_configs/` rồi sửa bản sao:

```bash
mkdir -p my_configs
cp configs/LPDDR4_8Gb_x16_2400.ini my_configs/LPDDR4_wb64.ini
```

Mở `my_configs/LPDDR4_wb64.ini` bằng trình soạn thảo và thêm hai dòng sau ngay dưới dòng `[system]`:

```ini
write_buffer_size = 64
write_drain_threshold = 16
```

Chạy thử với cấu hình mới:

```bash
./build/dramsim3main my_configs/LPDDR4_wb64.ini -s random -c 100000 -o out
```

Phần `Config` của báo cáo tóm tắt phải hiện `write buffer 64` và `threshold 16`.

## 8. Đọc kết quả

### 8.1 Các file đầu ra

| File                    | Nội dung                                                                       |
| ----------------------- | ------------------------------------------------------------------------------ |
| `dramsim3_summary.json` | Báo cáo tóm tắt dạng JSON, cộng gộp mọi kênh; nên dùng cho script              |
| `dramsim3.json`         | Toàn bộ thống kê, tách theo từng kênh (khóa `"0"`, `"1"`, ...)                 |
| `dramsim3.txt`          | Cùng thống kê dạng văn bản, kèm mô tả từng chỉ số                              |
| `dramsim3epoch.json`    | Thống kê theo từng epoch (mục 7.2); chỉ có khi lần chạy dài hơn `epoch_period` |

Phần đầu `dramsim3` của tên file đổi được bằng khóa `output_prefix` trong mục `[other]`.
Mỗi lần chạy ghi đè các file cùng tên trong thư mục `-o`, nhưng một lần chạy ngắn hơn `epoch_period` không tạo `dramsim3epoch.json`.
Vì vậy file epoch của một lần chạy dài trước đó có thể còn sót lại trong cùng thư mục; khi cần thống kê epoch, hãy dùng một thư mục `-o` riêng cho lần chạy đó.

### 8.2 Các chỉ số nên dùng

Tên trong bảng dưới là tên chỉ số trong `dramsim3.json` và `dramsim3.txt`, tính riêng cho từng kênh.
Trong `dramsim3_summary.json`, các số này đã cộng gộp mọi kênh và nằm dưới khóa khác; ví dụ `dram_average_bandwidth` là `memory.performance.dram_average_bandwidth_gbps`, `average_dram_read_latency` là `memory.latency_cycles.dram_read_latency.avg`, `num_write_rejects` là `memory.counters.num_write_rejects` (xem đoạn Python ở mục 8.5).

| Muốn biết                        | Chỉ số                                                                                               |
| -------------------------------- | ---------------------------------------------------------------------------------------------------- |
| Băng thông DRAM thực             | `dram_average_bandwidth` (GB/s), `bus_utilization` (% của băng thông đỉnh)                           |
| Độ trễ đọc từ DRAM               | `average_dram_read_latency`, `dram_read_latency_p99`                                                 |
| Độ trễ ghi                       | `average_write_latency`, `write_latency_p99`                                                         |
| Tỉ lệ truy cập trúng row đang mở | `num_read_row_hits`, `num_write_row_hits`, `num_row_misses`, `num_row_conflicts`                     |
| Chi phí bus turnaround           | `num_rd_to_wr_turnarounds`, `num_wr_to_rd_turnarounds`                                               |
| Buffer có quá nhỏ không          | `num_read_rejects`, `num_write_rejects`, `read_buffer_occupancy_max`, `write_buffer_occupancy_max`   |
| Hoạt động write drain            | `num_write_drains_full`, `num_write_drains_threshold`, `num_write_drains_idle`, `write_drain_cycles` |
| Forwarding và write merge        | `num_write_buf_hits`, `num_write_merges`                                                             |
| Năng lượng                       | `total_energy_pj`, `energy_per_bit`, `average_power` (mW)                                            |
| Lần chạy có bình thường không    | `pending_reads`, `pending_writes`, `max_stall_cycles`                                                |

`num_read_rejects` và `num_write_rejects` đếm số lần controller từ chối request vì buffer đầy.
`read_buffer_occupancy_max` và `write_buffer_occupancy_max` là số request lớn nhất từng có cùng lúc trong read buffer và write buffer.

### 8.3 Các chỉ số dễ hiểu nhầm

Ba chỉ số của DRAMsim3 gốc được giữ nguyên tên và cách tính để còn so sánh được với kết quả cũ, nhưng chúng đo khác với tên gọi:

- `average_bandwidth` tính cả các request được forwarding hoặc write merge, vốn không dùng bus DRAM, rồi chia cho toàn bộ thời gian chạy.
  Vì vậy nó có thể lớn hơn băng thông đỉnh; hãy dùng `dram_average_bandwidth`.
- `total_energy` có đơn vị mW × chu kỳ, không phải pJ; nhân với `tCK` (ns) sẽ ra pJ.
  Hãy dùng `total_energy_pj`.
- `average_read_latency` tính cả các request đọc được forwarding, chỉ mất khoảng 1 chu kỳ.
  Khi so sánh hai chính sách lập lịch (thứ tự controller chọn request để phục vụ) hoặc hai cách ánh xạ địa chỉ, hãy dùng `average_dram_read_latency`, vì tỉ lệ forwarding phụ thuộc vào thời gian request ghi nằm trong write buffer.

### 8.4 Exit code

Exit code là số nguyên `dramsim3main` trả cho shell khi kết thúc; script dùng số này để biết lần chạy thành công hay không mà không phải đọc log.

| Exit code | Trạng thái | Ý nghĩa                                                                                                                                                                                                                                                             |
| --------- | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 0         | `OK`       | Không có lỗi hay cảnh báo                                                                                                                                                                                                                                           |
| 1         | `ERROR`    | Trace hoặc cấu hình sai, thiếu file, tùy chọn dòng lệnh sai, watchdog dừng lần chạy, file trace bị thay đổi trong lúc chạy, hoặc (khi dùng thư viện, mục 10) gọi `AddTransaction()` lúc buffer đầy                                                                  |
| 2         | `WARNING`  | Trace chưa chạy hết, còn request chưa hoàn tất khi dừng (ví dụ request ghi đã báo hoàn tất nhưng chưa xuống DRAM), trace không có request nào, có dòng mang chu kỳ nhỏ hơn dòng trước, có địa chỉ không căn chỉnh, hoặc không ghi được file `dramsim3_summary.json` |

Lỗi phát hiện trước khi mô phỏng bắt đầu (file cấu hình, dòng sai trong trace, tùy chọn sai) dừng chương trình ngay: chỉ có thông báo lỗi và exit code 1, không có báo cáo tóm tắt.
Một số dòng `WARNING:` in ở đầu lần chạy, như thư mục `-o` chưa có hoặc khóa cũ `write_buf_size`, không đổi exit code; chỉ các cảnh báo liệt kê ở cuối báo cáo tóm tắt mới cho exit code 2.

Kiểm tra exit code trong script:

```bash
./build/dramsim3main configs/DDR4_8Gb_x8_3200.ini -c 0 -t traces/my.trace -o out
echo "exit code: $?"
```

`$?` là exit code của lệnh vừa chạy; với `traces/my.trace` của mục 5.3, lệnh trên in `exit code: 0`.

### 8.5 Đọc kết quả bằng Python

`dramsim3_summary.json` gồm trạng thái (`status`, cùng danh sách lý do `warnings` và `errors`), mô tả lần chạy (`run`, `input`) và các chỉ số (`memory`, chia thành `config`, `counters`, `performance`, `latency_cycles`, `queues`, `energy`, `health`).
Với trace, phần `input` còn có `accept_delay_cycles`, tức thời gian request phải chờ trước khi bộ nhớ nhận vì buffer đầy, và `e2e_read_latency_cycles`, tức latency đọc tính từ chu kỳ ghi trong trace tới lúc có dữ liệu; mỗi mục gồm số mẫu, trung bình, p50, p95, p99 và max.
Đoạn sau in các chỉ số chính:

```python
import json

with open("out/dramsim3_summary.json") as f:
    s = json.load(f)

m = s["memory"]
print("status       ", s["status"], s["warnings"], s["errors"])
print("cycles       ", s["run"]["cycles_simulated"])
print("bandwidth    ", m["performance"]["dram_average_bandwidth_gbps"], "GB/s")
print("bus util     ", m["performance"]["bus_utilization_pct"], "%")
print("read latency ", m["latency_cycles"]["dram_read_latency"]["avg"], "cycles")
print("write latency", m["latency_cycles"]["write_latency"]["avg"], "cycles")
print("energy       ", m["energy"]["total_pj"], "pJ")
```

Lưu đoạn trên vào file `out/read_summary.py` và chạy `python3 out/read_summary.py` từ thư mục gốc của repo.
Sau lần chạy `traces/my.trace` ở mục 8.4, script in `status OK [] []`, băng thông khoảng 12.7 GB/s và bus util khoảng 50 %.

### 8.6 Vẽ biểu đồ

`scripts/plot_stats.py` vẽ biểu đồ từ file thống kê; script cần matplotlib và numpy (mục 3.1).

```bash
mkdir -p out/plot
./build/dramsim3main configs/DDR4_8Gb_x8_3200.ini -c 0 -t tests/example.trace -o out/plot
python3 scripts/plot_stats.py out/plot/dramsim3.json -d out/plot        # histogram độ trễ
python3 scripts/plot_stats.py out/plot/dramsim3epoch.json -d out/plot   # các chỉ số theo thời gian
```

Histogram là biểu đồ cột cho biết bao nhiêu request có mỗi giá trị độ trễ.
Hai lệnh đầu chạy lại lần chạy của mục 4 vào một thư mục riêng, để file epoch chắc chắn thuộc về lần chạy này (mục 8.1).
Lệnh cuối vẽ băng thông, công suất và độ trễ đọc theo từng epoch, nên chỉ chạy được khi lần chạy dài hơn `epoch_period` và đã tạo `dramsim3epoch.json`.
Các file PDF tên `dramsim_histo_*.pdf` và `dramsim_epochs_*.pdf` được ghi vào thư mục của `-d`, ở đây là `out/plot/`.
Biểu đồ băng thông theo epoch dùng `average_bandwidth`, chỉ số có thể vượt băng thông đỉnh (mục 8.3).

## 9. Các quy trình thường dùng

### 9.1 Quét một tham số

Quét (sweep) một tham số là chạy cùng một workload nhiều lần, mỗi lần với một giá trị của tham số, rồi so sánh kết quả.
Ví dụ sau đo ảnh hưởng của kích thước write buffer, dùng `traces/my.trace` của mục 5.3:

```bash
mkdir -p sweep
for n in 8 16 32 64; do
  cfg=sweep/DDR4_wb$n.ini
  sed "s/^\[system\]/[system]\nwrite_buffer_size = $n/" configs/DDR4_8Gb_x8_3200.ini > $cfg
  mkdir -p sweep/wb$n
  ./build/dramsim3main $cfg -c 0 -t traces/my.trace -o sweep/wb$n > sweep/wb$n/log.txt
  echo "write_buffer_size = $n, exit code $?"
done
```

Lệnh `sed` chép file cấu hình mẫu và chèn dòng `write_buffer_size = $n` ngay dưới dòng `[system]`.
Báo cáo tóm tắt của mỗi lần chạy được lưu trong `sweep/wb<n>/log.txt`; mỗi lần chạy mất dưới 1 giây và phải in `exit code 0`.

Tổng hợp kết quả:

```python
import json

print("wb  bandwidth_GBps  write_lat_avg  write_rejects")
for n in (8, 16, 32, 64):
    m = json.load(open(f"sweep/wb{n}/dramsim3_summary.json"))["memory"]
    print(f'{n:3d} {m["performance"]["dram_average_bandwidth_gbps"]:14.2f} '
          f'{m["latency_cycles"]["write_latency"]["avg"]:14.1f} '
          f'{m["counters"]["num_write_rejects"]:14d}')
```

Lưu đoạn trên vào file `sweep/collect.py` và chạy `python3 sweep/collect.py`.
Băng thông gần như không đổi, khoảng 12.7 GB/s, còn độ trễ ghi trung bình tăng từ khoảng 240 lên khoảng 1100 chu kỳ khi write buffer lớn dần, vì buffer lớn giữ request ghi lâu hơn trước khi write drain.
Với `tests/example.trace`, workload rất nhẹ nên mọi kích thước cho kết quả gần như nhau.

### 9.2 Chạy hàng loạt bằng `batch_run.py`

`scripts/batch_run.py` làm gọn quy trình trên.
Script chạy song song nhiều cấu hình, mỗi lần chạy trong một thư mục riêng `<thư mục -o>/<tên file cấu hình>/`, lưu báo cáo tóm tắt in ra màn hình vào `log.txt` của thư mục đó.
Cuối cùng, script gom các chỉ số chính của mọi lần chạy vào file `summary.csv`, mỗi lần chạy một dòng.

```bash
# mọi cấu hình LPDDR với generator ngẫu nhiên
python3 scripts/batch_run.py build/dramsim3main -i configs/ -k LPDDR -s random -c 100000 -o batch_lpddr

# cùng một trace trên hai cấu hình, đặt write buffer 64 phần tử cho cả hai
python3 scripts/batch_run.py build/dramsim3main \
    -i configs/LPDDR4_8Gb_x16_2400.ini configs/DDR4_8Gb_x8_3200.ini \
    -t tests/example.trace -c 0 --set system.write_buffer_size=64 -o batch_wb64
```

| Tham số                  | Ý nghĩa                                                                                                           |
| ------------------------ | ----------------------------------------------------------------------------------------------------------------- |
| Tham số đầu tiên         | Đường dẫn tới `dramsim3main` (hoặc `dramsim3main.out` khi build bằng Makefile)                                    |
| `-i`                     | Các file cấu hình, hoặc thư mục chứa file `.ini`                                                                  |
| `-k`                     | Chỉ giữ cấu hình có tên file chứa chuỗi này, phân biệt chữ hoa chữ thường (`-k LPDDR` bỏ qua `lpddr_2Gb_x16.ini`) |
| `-s` hoặc `-t`           | Generator (`random`, `stream`) hoặc file trace                                                                    |
| `-c`                     | Số chu kỳ; `0` chạy trọn trace                                                                                    |
| `--set mục.khóa=giá_trị` | Đè một khóa cấu hình trong mọi lần chạy, không phân biệt chữ hoa chữ thường; dùng được nhiều lần                  |
| `-o`                     | Thư mục kết quả, chứa `summary.csv` (mặc định `batch_out`)                                                        |
| `-j`                     | Số lần chạy song song (mặc định bằng số CPU)                                                                      |

Vì mỗi lần chạy nằm trong thư mục mang tên file cấu hình, hai file cấu hình trùng tên (ở hai thư mục khác nhau) là lỗi.
`tests/example.trace` căn theo 64 byte, nên ở ví dụ thứ hai, lần chạy `LPDDR4_8Gb_x16_2400` (request 128 byte) kết thúc với `exit 2  WARNING`.
Đây là bình thường; cột `warnings_errors` của `summary.csv` ghi lý do `trace has unaligned addresses`.
Script trả exit code 0 khi mọi lần chạy có exit code 0 hoặc 2, và trả 1 khi có lần chạy lỗi (exit code 1) hoặc bị dừng bất thường.

### 9.3 Tái lập kết quả của DRAMsim3 gốc

Bản gốc là DRAMsim3 ở commit `884f203`, trước mọi thay đổi trong repo này.
Để bản hiện tại cho đúng kết quả của bản gốc, thêm vào mục `[system]` của cấu hình:

```ini
write_drain_when_idle = false
```

Với khóa này, mọi thống kê mà bản gốc cũng có đều trùng khớp với bản gốc; các thống kê mới (mục 8.2) không có trong bản gốc.
Ngoại lệ duy nhất là trace có xung đột WAR (write-after-read: một request ghi tới địa chỉ mà một request đọc cũ hơn vẫn đang chờ) đúng lúc write drain.
Khi đó bản hiện tại gửi ngay một request đọc để tránh deadlock, nên kết quả có thể lệch nhẹ so với bản gốc.
Generator `-s random` và `-s stream` không tạo ra xung đột này.
So sánh chỉ có nghĩa khi hai bản chạy cùng đầu vào và cùng `-c N`.
Bản gốc không có `-c 0`, và phần đọc trace của bản gốc có lỗi (ví dụ đọc thừa hoặc bỏ mất dòng cuối của trace), nên hãy so bằng generator `-s random` hoặc `-s stream`.

Để tự so sánh, build bản gốc trong một thư mục cạnh repo; CMake 4 không build được bản gốc, nên dùng `make`:

```bash
git worktree add ../dramsim3_orig 884f203
cd ../dramsim3_orig
make -j4
cd -
```

`git worktree` tạo một thư mục làm việc thứ hai của cùng repo, ở commit đã chọn; chương trình của bản gốc là `../dramsim3_orig/dramsim3main.out`.
Chạy hai bản trên cùng generator và cùng số chu kỳ:

```bash
mkdir -p my_configs out/new out/orig
sed "s/^\[system\]/[system]\nwrite_drain_when_idle = false/" configs/DDR4_8Gb_x8_3200.ini > my_configs/DDR4_orig_policy.ini
./build/dramsim3main my_configs/DDR4_orig_policy.ini -s random -c 100000 -o out/new
../dramsim3_orig/dramsim3main.out configs/DDR4_8Gb_x8_3200.ini -s random -c 100000 -o out/orig
```

So sánh các thống kê chung của hai bản:

```python
import json

old = json.load(open("out/orig/dramsim3.json"))["0"]
new = json.load(open("out/new/dramsim3.json"))["0"]
diff = [k for k in old if k in new and old[k] != new[k]]
print(len(diff), "thống kê khác nhau:", diff)
```

Lưu đoạn trên vào file `out/compare.py` và chạy `python3 out/compare.py`; kết quả đúng là `0 thống kê khác nhau: []`.
Khi không cần bản gốc nữa, xóa thư mục đó bằng `git worktree remove ../dramsim3_orig`.

### 9.4 Kiểm tra một trace lớn trước khi chạy dài

Chạy với số chu kỳ rất nhỏ: bước kiểm tra trước vẫn đọc toàn bộ file, nên dòng sai đầu tiên (nếu có) được báo ngay.

```bash
./build/dramsim3main configs/LPDDR4_8Gb_x16_2400.ini -c 1 -t traces/big.trace -o out
```

Thay `traces/big.trace` bằng trace của bạn.
Exit code 1 nghĩa là trace có dòng sai; thông báo chỉ ra dòng sai đầu tiên.
Exit code 2 là bình thường ở đây: lần chạy dừng sau 1 chu kỳ, nên báo cáo tóm tắt cảnh báo rằng trace chưa đọc hết (`trace not fully read`).
Nếu trace có request ghi ở đầu, báo cáo có thể thêm cảnh báo `... write(s) acknowledged, not yet written to DRAM when the run stopped`: các request ghi này đã được báo hoàn tất (posted write) nhưng chưa kịp xuống DRAM khi lần chạy bị cắt; đây cũng là bình thường.
Nếu phần `Input` còn báo dòng có chu kỳ nhỏ hơn dòng trước hoặc địa chỉ không căn chỉnh, đó là cảnh báo thật của trace (mục 5.1, 5.2).
Cách này không dùng được với trace đọc qua pipe (mục 5.1), vì khi đó bước kiểm tra trước bị bỏ.

## 10. Dùng DRAMsim3 như thư viện

Một bộ mô phỏng CPU (chương trình mô phỏng bộ xử lý như gem5, ZSim, hoặc chương trình của bạn) có thể dùng DRAMsim3 làm thư viện, qua các hàm khai báo trong `src/dramsim3.h`.
Chương trình gửi request như vậy là frontend (mục 1.2).
Khi một request xong, DRAMsim3 gọi lại một hàm mà frontend đăng ký từ trước, gọi là callback: một hàm cho request đọc, một hàm cho request ghi.
Ví dụ sau là một frontend gửi 1000 request:

```cpp
#include <cstdint>
#include <iostream>
#include "dramsim3.h"

int main() {
    uint64_t reads_done = 0, writes_done = 0;
    // tạo bộ nhớ từ file cấu hình; thống kê được ghi vào thư mục out/
    // hai tham số cuối là hai callback
    dramsim3::MemorySystem *mem = dramsim3::GetMemorySystem(
        "configs/LPDDR4_8Gb_x16_2400.ini", "out",
        [&](uint64_t addr) { reads_done++; },    // dữ liệu đọc đã về
        [&](uint64_t addr) { writes_done++; });  // request ghi đã vào write buffer (posted write)

    const uint64_t kRequests = 1000;
    const uint64_t kLine = mem->GetRequestSizeBytes();  // kích thước request (mục 5.2)
    uint64_t sent = 0, clk = 0;

    // gửi 1000 request: cứ 4 request có 1 request ghi
    while (reads_done + writes_done < kRequests) {
        if (sent < kRequests) {
            uint64_t addr = sent * kLine;
            bool is_write = (sent % 4 == 0);
            if (mem->WillAcceptTransaction(addr, is_write)) {  // buffer còn chỗ không?
                mem->AddTransaction(addr, is_write);
                sent++;
            }
        }
        mem->ClockTick();  // mô phỏng thêm một chu kỳ
        clk++;
        if (!mem->IsHealthy()) {
            std::cerr << "watchdog: the simulation is stuck" << std::endl;
            return 1;
        }
    }
    // chờ các request ghi còn trong write buffer được ghi xuống DRAM
    while (!mem->IsIdle()) {
        mem->ClockTick();
        clk++;
    }

    mem->PrintStats();  // ghi out/dramsim3.json và out/dramsim3.txt
    std::cout << "done after " << clk << " cycles" << std::endl;
    std::cout << mem->GetRunSummary() << std::endl;
    delete mem;
    return 0;
}
```

Lưu đoạn mã trên vào file `my_frontend.cc` ở thư mục gốc của repo.
Build và chạy từ thư mục gốc, sau khi đã có `libdramsim3.so` (mục 3):

```bash
mkdir -p out
g++ -std=c++11 -Isrc my_frontend.cc -L. -ldramsim3 -Wl,-rpath,"$PWD" -o my_frontend
./my_frontend
```

`-Isrc` cho trình biên dịch tìm `dramsim3.h` trong `src/`.
`-L. -ldramsim3` liên kết với `libdramsim3.so` ở thư mục hiện tại.
`-Wl,-rpath,"$PWD"` ghi đường dẫn thư mục hiện tại vào chương trình, để lúc chạy nó tìm được `libdramsim3.so`.

Chương trình in dòng `done after ... cycles` (khoảng 8 200 chu kỳ), rồi báo cáo tóm tắt dạng JSON trên một dòng.
Thư mục `out/` có `dramsim3.json` và `dramsim3.txt`; khi dùng thư viện, DRAMsim3 không ghi `dramsim3_summary.json`, muốn có thì tự ghi chuỗi của `GetRunSummary()` ra file.
Hai file `my_frontend.cc` và `my_frontend` không thuộc repo; đừng commit chúng.

Các quy tắc khi dùng thư viện:

- Luôn gọi `WillAcceptTransaction()` trước `AddTransaction()`.
  Gọi `AddTransaction()` khi buffer đầy sẽ dừng chương trình với lỗi.
- Request ghi được báo hoàn tất (write callback) ngay khi vào write buffer, nhưng còn nằm trong write buffer tới khi được write drain.
  `IsIdle()` trả `true` khi không còn request nào tự tiến lên được; với `write_drain_when_idle = true` (mặc định), lúc đó mọi request ghi đã xuống DRAM.
- `GetReadBufferSize()` và `GetWriteBufferSize()` trả sức chứa của read buffer và write buffer, mỗi kênh; với `unified_queue = true`, cả hai trả sức chứa của hàng đợi chung.
- `GetQueueSize()` chỉ cho biết sức chứa (giá trị nhỏ hơn trong hai buffer), không phải giới hạn an toàn cho số request đang chờ.
  Vì request ghi được báo hoàn tất trước khi rời write buffer, frontend đếm request đang chờ bằng callback sẽ đếm thiếu; hãy hỏi `WillAcceptTransaction()` trước mỗi lần gửi.
- `GetRequestSizeBytes()` trả kích thước request (mục 5.2).
- `IsHealthy()` trả `false` khi watchdog phát hiện stall quá dài (mục 7.3).
- `GetRunSummary()` trả báo cáo tóm tắt dạng chuỗi JSON; gọi hàm này sau `PrintStats()`.

## 11. Kiểm thử

### 11.1 Regression test

Regression test kiểm tra `dramsim3main` từ bên ngoài: mỗi phép thử chạy chương trình trên một cấu hình và một trace nhỏ, rồi so exit code, thông báo và thống kê với kết quả mong đợi.
Mỗi phép thử chạy trong một thư mục tạm, không ghi gì vào repo.

```bash
# toàn bộ phép thử
python3 tests/regression/run_regression.py --binary build/dramsim3main

# chỉ các phép thử có tên chứa "trace"
python3 tests/regression/run_regression.py --binary build/dramsim3main -k trace
```

| Nhóm      | Kiểm tra                                                                                                                                              |
| --------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| `trace-`  | Phần đọc trace: cuối file, chú thích, dòng sai, cảnh báo                                                                                              |
| `ctrl-`   | Controller: forwarding, write merge, write drain, deadlock, kích thước buffer                                                                         |
| `run-`    | Chế độ chạy, exit code, watchdog                                                                                                                      |
| `stats-`  | Tính nhất quán của thống kê và báo cáo tóm tắt                                                                                                        |
| `golden-` | Với `write_drain_when_idle = false`, thống kê phải trùng với kết quả tham chiếu (golden) do DRAMsim3 gốc tạo ra, lưu trong `tests/regression/golden/` |

Deadlock là tình trạng hai request chờ nhau mãi mãi nên mô phỏng không tiến lên được; bản gốc gặp lỗi này trong write drain.
Nếu `-k` không khớp phép thử nào, script báo lỗi và trả exit code 1.
Chạy lại toàn bộ regression test sau mỗi lần sửa mã nguồn; mọi phép thử phải `PASS`.
Một phép thử nhóm `golden-` hỏng nghĩa là thay đổi đã làm lệch kết quả so với bản gốc.

### 11.2 Unit test Catch

Unit test kiểm tra từng lớp C++ bên trong bộ mô phỏng, dùng thư viện unit test Catch đi kèm repo (`ext/headers/catch.hpp`); mã của chúng nằm trong `tests/test_*.cc`.
Unit test chỉ build được bằng CMake và không được build mặc định; build và chạy từ thư mục `build/`:

```bash
cd build
make dramsim3test
cd ..
```

Build xong, `make dramsim3test` tự chạy unit test; kết quả đúng có dòng `All tests passed`, sau khoảng 20 giây.

## 12. Xử lý sự cố

| Hiện tượng                                                           | Nguyên nhân                                                                                | Cách xử lý                                                                                                                                              |
| -------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `cmake: command not found`, hoặc CMake báo phiên bản quá cũ          | Chưa cài CMake 3.5 trở lên                                                                 | Cài CMake (mục 3.1), hoặc build bằng Makefile (mục 3.3)                                                                                                 |
| `error: externally-managed-environment` khi chạy `pip install`       | Ubuntu 23.04 trở lên chặn pip ngoài môi trường ảo                                          | Cài vào môi trường ảo (mục 3.1)                                                                                                                         |
| `Can't load config file - ...`, exit code 1                          | Sai đường dẫn file cấu hình                                                                | Kiểm tra đường dẫn, tính từ thư mục đang đứng                                                                                                           |
| `ERROR: cannot open trace file ...`                                  | Sai đường dẫn trace                                                                        | Kiểm tra đường dẫn, tính từ thư mục đang đứng                                                                                                           |
| `WARNING: Output directory ... not exists!`                          | Thư mục `-o` chưa tồn tại; kết quả bị ghi vào thư mục hiện tại                             | Tạo thư mục trước bằng `mkdir -p`                                                                                                                       |
| `file:dòng: error: ...`, exit code 1                                 | Trace có dòng sai                                                                          | Sửa dòng được chỉ ra (mục 5.1)                                                                                                                          |
| `error: address ... is outside the ... memory of this config`        | Địa chỉ vượt dung lượng của cấu hình                                                       | Giữ địa chỉ nhỏ hơn `channel_size` (MB) × `channels` (mục 5.2)                                                                                          |
| `warning: trace has unaligned addresses`, exit code 2                | Địa chỉ không chia hết cho kích thước request                                              | Làm tròn địa chỉ (mục 5.2), hoặc bỏ qua nếu chấp nhận được                                                                                              |
| `trace contains no requests`, exit code 2                            | File trace rỗng, hoặc chỉ có chú thích và dòng trống                                       | Kiểm tra lại file trace (mục 5.1)                                                                                                                       |
| `warning: trace not fully read`, exit code 2                         | `-c N` quá nhỏ, trace chưa gửi hết                                                         | Tăng `-c`, hoặc dùng `-c 0` (mục 6)                                                                                                                     |
| `-c 0 (run until done) needs a trace`                                | Dùng `-c 0` với generator `-s`                                                             | Dùng `-c N` với N > 0                                                                                                                                   |
| `ERROR: unknown -s value '...'`, exit code 1                         | `-s` khác `random`, `r`, `stream`, `s`                                                     | Sửa tùy chọn (mục 6)                                                                                                                                    |
| `ERROR: -c '...' takes digits only` hoặc `is too large`, exit code 1 | `-c` không phải số nguyên không âm, hoặc quá lớn                                           | Sửa tùy chọn (mục 6)                                                                                                                                    |
| `ERROR: cannot open trace file ...: it is a directory`               | `-t` trỏ tới một thư mục                                                                   | Đưa đường dẫn tới file trace bên trong thư mục đó                                                                                                       |
| `WARNING: cannot write ..._summary.json`, exit code 2                | Không ghi được báo cáo tóm tắt vào thư mục kết quả (hết chỗ trống hoặc không có quyền ghi) | Kiểm tra thư mục `-o` còn chỗ trống và cho phép ghi                                                                                                     |
| `ERROR: watchdog: ...`, exit code 1                                  | Có stall dài tới `watchdog_cycles` chu kỳ                                                  | Nếu đã đặt `watchdog_cycles` nhỏ, tăng lên lớn hơn `tRFC` (mục 7.3); nếu không, gửi trạng thái buffer in ra, cấu hình và trace cho người phụ trách repo |
| Lần chạy `-c 0` không bao giờ dừng                                   | `watchdog_cycles = 0` và mô phỏng bị stall mãi                                             | Bật lại watchdog (mục 7.3)                                                                                                                              |
| `'write_buf_size' is no longer used`                                 | Cấu hình dùng khóa cũ                                                                      | Đổi sang `write_buffer_size` (mục 7.3)                                                                                                                  |
| Kết quả khác với DRAMsim3 gốc                                        | Điều kiện write drain khi rảnh (`write_drain_when_idle`) đang bật                          | Đặt `write_drain_when_idle = false` (mục 9.3)                                                                                                           |
| `error while loading shared libraries: libdramsim3.so`               | Chương trình dùng thư viện không tìm thấy `libdramsim3.so`                                 | Build thư viện (mục 3), rồi build lại chương trình với `-Wl,-rpath` như mục 10                                                                          |
