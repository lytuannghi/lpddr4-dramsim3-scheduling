# Đánh giá chính sách scheduling của MC LPDDR4 bằng DRAMsim3

Thư mục này chứa toàn bộ thí nghiệm của đề tài:
config, generator workload, script chạy và phân tích, báo cáo của 11 milestone.
Thiết kế và các quyết định của đề tài nằm ở `DESIGN.md`; báo cáo tổng ở `Docs/report/BAO_CAO_DANH_GIA_SCHEDULING_LPDDR4/`.

## Cấu trúc

| Đường dẫn        | Nội dung                                                                                                                                                 |
| ---------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `DESIGN.md`      | Mục tiêu, phạm vi, quyết định thiết kế, định nghĩa chỉ số, danh sách milestone                                                                           |
| `configs/`       | `LPDDR4_2133_x32.ini` (config mục tiêu), `timing_sources.md` (nguồn từng thông số), `matrices/` (ma trận case của từng milestone và script sinh ma trận) |
| `workloads/`     | Generator có seed (`gen_micro.py`, `gen_mapped.py`, `gen_ai_decode.py`, `gen_cpu_mix.py`), `characterize.py`, `real/` (trace CPU thật, DynamoRIO)        |
| `scripts/`       | `resources.py` (giới hạn tài nguyên), `run_cases.py` (chạy ma trận), `run_gem5.py`, các script phân tích và vẽ hình                                      |
| `gem5/`          | Hệ thống gem5 RISC-V + DRAMsim3 của M10: setup, build, config, bản vá, benchmark                                                                         |
| `results/mXX_*/` | `REPORT.md` của milestone, `cases/*.json` (một file truy vết mỗi lượt chạy), `summary.csv`, bảng và hình (được commit)                                   |
| `runs/`          | Dữ liệu thô: trace, output của DRAMsim3 và gem5 (không commit, tạo lại được)                                                                             |
| `third_party/`   | Binary DRAMsim3 theo commit, gem5, toolchain RISC-V, DynamoRIO, venv vẽ hình (không commit)                                                              |

## Milestone

| #   | Nội dung                                                                                                                                      | Báo cáo                                           |
| --- | --------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------- |
| M1  | Config LPDDR4-2133 x32, sửa config 2400 và lỗi timing                                                                                         | `results/m01_config/REPORT.md`                    |
| M2  | Kiểm tra cách đo: bandwidth gần peak, latency end-to-end                                                                                      | `results/m02_bandwidth/REPORT.md`                 |
| M3  | Scheduler FCFS                                                                                                                                | `results/m03_fcfs/REPORT.md`                      |
| M4  | Address mapping (4 phương án, có XOR) và row policy                                                                                           | `results/m04_mapping/REPORT.md`                   |
| M5  | Workload AI (LLM decode) và CPU                                                                                                               | `results/m05_workloads/REPORT.md`                 |
| M6  | 32 case chính × 5 seed                                                                                                                        | `results/m06_main/REPORT.md`                      |
| M7  | Phân tích và khuyến nghi                                                                                                                      | `results/m07_analysis/REPORT.md`                  |
| M8  | Đối chiếu với workload thật                                                                                                                   | `results/m08_real/REPORT.md`                      |
| M9  | Khảo sát mở rộng (tham số controller, đặc tính workload)                                                                                      | `results/m09_ext/REPORT.md`                       |
| M10 | gem5 RISC-V + DRAMsim3, mô phỏng vòng kín                                                                                                     | `results/m10_gem5/REPORT.md`                      |
| M11 | Báo cáo tổng                                                                                                                                  | `Docs/report/BAO_CAO_DANH_GIA_SCHEDULING_LPDDR4/` |
| M12 | Mở rộng làm thêm: cấu hình khuyến nghi đầy đủ, policy đóng row sau khoảng rỗi, gem5 out-of-order và prefetcher, AI và CPU trộn, XOR bit 16–18 | `results/m12_more/REPORT.md`                      |

## Yêu cầu

- Linux, Python 3.8 trở lên, CMake và trình biên dịch C++ (để build DRAMsim3); `uvx` được dùng thay CMake khi máy không có CMake.
- Vẽ hình: một venv có matplotlib 3.9.2 và numpy 2.1.3:

  ```bash
  python3 -m venv third_party/venv-plot
  third_party/venv-plot/bin/pip install matplotlib==3.9.2 numpy==2.1.3
  ```

- M8 và M10 cần thêm phần mềm, được tải và kiểm tra checksum bằng script riêng: `workloads/real/setup.sh` (DynamoRIO) và `gem5/setup.sh` (gem5, toolchain RISC-V).

Mọi lệnh dưới đây chạy từ thư mục này.

## Giới hạn tài nguyên

Máy dùng chung, nên mọi tác vụ nặng chạy trong một cgroup có giới hạn RAM, CPU và độ ưu tiên thấp (`scripts/resources.py`).
`run_cases.py`, `run_gem5.py`, `gem5/build.sh` và các script của `workloads/real/` tự áp giới hạn này.
Với lệnh chạy tay:

```bash
eval "$(python3 scripts/resources.py --task dramsim3 --shell)"
$LIMIT_PREFIX <lệnh>
python3 scripts/resources.py --task gem5run --json    # xem giới hạn hiện tại
```

Từ 18:00 tới 07:00 giới hạn được nới rộng; `--wait-offhours` chờ tới khung giờ đó.

## Chạy một ma trận case

```bash
python3 scripts/run_cases.py configs/matrices/m06.json            # simulator = HEAD
python3 scripts/run_cases.py configs/matrices/m04_prefix.json --commit 5cd0e04
python3 scripts/run_cases.py configs/matrices/m08.json --mem-gb 3  # trace lớn
```

`run_cases.py` build `dramsim3main` từ đúng commit được chọn (bằng `git archive`, vào `third_party/dramsim3/<commit>/`), từ chối chạy khi `src/` có thay đổi chưa commit, sinh trace qua generator (lưu tạm trong `runs/traces/` theo sha256 của generator, tham số và seed), chạy mọi case và seed, rồi ghi:

- `results/<milestone>/cases/<case>__s<seed>.json`: commit của simulator, sha256 của binary, config và trace, lệnh chạy, toàn bộ thống kê và các chỉ số;
- `results/<milestone>/summary.csv` (một dòng mỗi lượt chạy) và `aggregate.csv` (trung bình, độ lệch chuẩn, nửa khoảng tin cậy 95 % theo seed).

Lượt chạy đã có kết quả `OK` được bỏ qua; lượt có trạng thái `FAILED` được chạy lại; `--force` chạy lại tất cả, `--only <chuỗi>` chỉ chạy các case có chuỗi đó trong tên.

## Tái tạo từng milestone

| Milestone | Lệnh                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| M1        | Ở thư mục gốc repo: build `dramsim3test` và chạy `tests/regression/run_regression.py` (xem `README.md` của repo)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| M2        | `python3 scripts/run_cases.py configs/matrices/m02.json --commit 4082edb`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| M3        | `python3 scripts/run_cases.py configs/matrices/m03.json --commit bfacc7e`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| M4        | `python3 scripts/run_cases.py configs/matrices/m04.json --commit abe920e`, rồi `m04_prefix.json --commit 5cd0e04`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| M5        | `python3 scripts/characterize_cases.py configs/matrices/m06.json results/m05_workloads/characterization.csv`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| M6        | `python3 scripts/run_cases.py configs/matrices/m06.json --commit 066bcef`, rồi `third_party/venv-plot/bin/python scripts/analyze_main.py m06_main`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| M7        | Build `dramsim3main` có `-DCMD_TRACE=1` từ commit `4007e70` (xem dưới), rồi `python3 scripts/cmd_examples.py <binary> results/m07_analysis/cmd_examples.md`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| M8        | `workloads/real/setup.sh` và `workloads/real/capture.sh all`, rồi `python3 configs/matrices/make_m08.py`, `python3 scripts/run_cases.py configs/matrices/m08.json --commit 4007e70 --mem-gb 3`, `python3 scripts/characterize_cases.py configs/matrices/m08.json results/m08_real/characterization.csv`, `python3 scripts/writeback_pairs.py results/m08_real/writeback_pairs.md runs/m08_real/traces/{stream,gap_bfs,gap_pr,xz,sort}.trace`, `third_party/venv-plot/bin/python scripts/analyze_main.py m08_real` và `scripts/analyze_m08.py`                                                                                                                             |
| M9        | `python3 configs/matrices/make_m09.py`, `python3 scripts/run_cases.py configs/matrices/m09.json --commit 48f5dab`, rồi `third_party/venv-plot/bin/python scripts/analyze_ext.py`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| M10       | `DRAMSIM3_REF=d0a5a97 gem5/setup.sh`, `gem5/build.sh`, `python3 configs/matrices/make_m10.py`, `python3 scripts/run_gem5.py configs/matrices/m10.json`, rồi `third_party/venv-plot/bin/python scripts/analyze_gem5.py`                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| M12       | `python3 configs/matrices/make_m12.py`, `python3 scripts/run_cases.py configs/matrices/m12.json --commit 2a219a2 --mem-gb 2.5`, `python3 scripts/writeback_pairs.py results/m12_more/writeback_pairs.md runs/m08_real/traces/{stream,gap_pr,gap_bfs,sort,xz}.trace`, `DRAMSIM3_REF=2a219a2 gem5/setup.sh dramsim3`, `python3 configs/matrices/make_m12_gem5.py`, `python3 scripts/run_gem5.py configs/matrices/m12_gem5.json`, rồi `third_party/venv-plot/bin/python scripts/analyze_m12.py` và `scripts/analyze_m12_gem5.py`; độ mịn xen kẽ DMA: `python3 scripts/run_cases.py configs/matrices/m12_dma.json --commit 2a219a2`, rồi `python3 scripts/analyze_m12_dma.py` |

Build có `CMD_TRACE` cho M7:

```bash
D=third_party/dramsim3/4007e700b5e5-cmdtrace
mkdir -p $D && git -C ../.. archive 4007e70 | tar -x -C $D
mkdir -p $D/build && cd $D/build && cmake -DCMD_TRACE=1 .. && make -j4 dramsim3main
```

## Báo cáo tổng

```bash
cd ../../Docs/report/BAO_CAO_DANH_GIA_SCHEDULING_LPDDR4
../../../experiments/lpddr4_scheduling/third_party/venv-plot/bin/python fig/figs_report.py
```

`figs_report.py` vẽ các hình riêng của báo cáo và chép các hình của milestone vào `fig/out/`.
Hai hình kiến trúc và luồng đọc, ghi của DRAMsim3 được vẽ bằng `fig/figs_dramsim3_arch.py` (file draw.io trong `fig/src/`), dùng thư viện hình `vlsit_fig_lib.py` của skill viết tài liệu.
File `.docx` được build từ `content.md` bằng script `vlsit_doc_build.py` của skill viết tài liệu, rồi căn lề hai bên bằng `Docs/tools/justify_docx.py`.
