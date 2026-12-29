# M6. Chạy đủ các trường hợp chính

## 1. Mục tiêu

Chạy đủ tổ hợp của ba yếu tố chính trên hai workload, mỗi case lưu đủ thông tin để truy lại:
2 workload × 2 row policy × 4 mapping × 2 scheduler = 32 case.
Milestone này ứng với tuần 6–7 của kế hoạch.

Điều kiện xong: bảng đủ 32 case với tên case truy lại được file kết quả; đủ chỉ số cho AI và CPU; ghi rõ đơn vị; ghi tổng số lượt chạy.

## 2. Việc đã làm

- Ma trận `configs/matrices/m06.json`: 32 case × 5 seed = **160 lượt chạy**.
  Seed quyết định trace: AI là vị trí các block KV, CPU là toàn bộ chuỗi ngẫu nhiên.
  Với một seed, mọi cấu hình chạy **cùng một trace**.
- Chạy bằng `scripts/run_cases.py`, simulator commit `066bcef`, trong giới hạn tài nguyên của máy dùng chung (2 job song song, `nice 19`), khoảng 30 phút.
- Tổng hợp bằng `scripts/analyze_main.py`: `tables.md` (mọi bảng) và `figures/` (9 hình).

## 3. Cách làm

- Tên case: `<workload>__<row policy>__<mapping>__<scheduler>`; file truy vết của từng lượt chạy: `cases/<case>__s<seed>.json`.
  Mỗi file gồm commit của simulator, sha256 của binary, config và trace, lệnh chạy, toàn bộ báo cáo tóm tắt của DRAMsim3 và các chỉ số rút ra.
- `summary.csv`: một dòng mỗi lượt chạy. `aggregate.csv`: trung bình, độ lệch chuẩn và nửa khoảng tin cậy 95 % theo seed.
- Chỉ số và đơn vị theo quy ước M2: bandwidth GB/s; latency ns (tCK = 0,9375 ns); row hit %.
  Với CPU thêm hai chỉ số:
  - latency end-to-end (từ chu kỳ ghi trong trace tới lúc có dữ liệu);
  - tỉ lệ **served / offered** = chu kỳ cuối của trace / số chu kỳ để xong mọi request.
    Khoảng 100 % nghĩa là bộ nhớ theo kịp tải; thấp hơn nghĩa là cấu hình bị quá tải và hàng đợi tăng không giới hạn.
- So sánh hai cấu hình làm **theo cặp seed**: hiệu số tính trên cùng một trace rồi lấy khoảng tin cậy 95 % của hiệu số (phân phối Student, 4 bậc tự do).
  Hiệu số có khoảng tin cậy chứa 0 được đánh dấu "n.s." (không có ý nghĩa thống kê).

## 4. Kiểm tra dữ liệu

| Kiểm tra  | Kết quả                                                                                      |
| --------- | -------------------------------------------------------------------------------------------- |
| Lượt chạy | 160/160, trạng thái `OK`, exit code 0                                                        |
| Trace     | Mỗi cặp (workload, seed) có đúng một sha256 trên cả 16 cấu hình, nên so sánh theo cặp hợp lệ |
| Simulator | Một commit duy nhất (`066bcef`) cho cả 160 lượt chạy                                         |
| Request   | Mọi lượt chạy xử lý hết trace, không còn request chờ                                         |

## 5. Kết quả

Bảng đầy đủ (mọi chỉ số, mọi so sánh theo cặp): `tables.md`.
Các bảng dưới đây là trung bình của 5 seed; nửa khoảng tin cậy 95 % ghi trong `tables.md`.

### 5.1 AI (tải bão hòa): bandwidth (GB/s)

| Row policy | Mapping    | FR-FCFS   | FCFS      | Row hit |
| ---------- | ---------- | --------- | --------- | ------- |
| OPEN       | RoBaCo     | **7,998** | **7,998** | 97,7 %  |
| OPEN       | RoCoBa     | 7,987     | 7,988     | 84,0 %  |
| OPEN       | BaRoCo     | 7,776     | 7,776     | 98,1 %  |
| OPEN       | RoBaCo-XOR | 7,992     | 7,992     | 97,8 %  |
| CLOSE      | RoBaCo     | 2,441     | 2,441     | 0 %     |
| CLOSE      | RoCoBa     | 5,809     | 5,809     | 0 %     |
| CLOSE      | BaRoCo     | 1,371     | 1,371     | 0 %     |
| CLOSE      | RoBaCo-XOR | 2,380     | 2,380     | 0 %     |

Thời gian một bước decode (2 layer) với cấu hình tốt nhất: 15 210 µs; năng lượng 9,3 pJ/bit (open-page) so với 20,5–28,5 pJ/bit (close-page).

![AI bandwidth](figures/ai_bandwidth.png)

### 5.2 CPU (40 % tải, theo đợt): latency đọc p99 (ns) và tỉ lệ served / offered

| Row policy | Mapping    | FR-FCFS p99 | FCFS p99 | FR-FCFS E2E p99 | FCFS E2E p99 | Served / offered (FR-FCFS / FCFS) |
| ---------- | ---------- | ----------- | -------- | --------------- | ------------ | --------------------------------- |
| OPEN       | RoBaCo     | **2 622**   | 3 375    | **3 569**       | 4 882        | 100 % / 100 %                     |
| OPEN       | RoCoBa     | 4 205       | 5 140    | 10 066          | 313 329      | 100 % / 98,5 %                    |
| OPEN       | BaRoCo     | 4 555       | 4 782    | 1,9 · 10^7      | 2,2 · 10^7   | **49,9 % / 45,7 %**               |
| OPEN       | RoBaCo-XOR | **2 632**   | 3 403    | **3 632**       | 5 001        | 100 % / 100 %                     |
| CLOSE      | RoBaCo     | 4 086       | 4 118    | 7 157           | 7 252        | 100 % / 100 %                     |
| CLOSE      | RoCoBa     | 5 290       | 5 297    | 1,1 · 10^6      | 1,1 · 10^6   | **94,3 % / 94,2 %**               |
| CLOSE      | BaRoCo     | 4 873       | 4 874    | 2,3 · 10^7      | 2,3 · 10^7   | **44,3 % / 44,3 %**               |
| CLOSE      | RoBaCo-XOR | 4 109       | 4 161    | 7 258           | 7 391        | 100 % / 100 %                     |

(E2E: latency end-to-end, gồm thời gian chờ khi buffer đầy.
Ở các cấu hình quá tải (served / offered < 100 %), latency end-to-end chỉ cho biết hàng đợi đã dài đến đâu khi trace kết thúc.)

![CPU read latency p99](figures/cpu_read_p99.png)

### 5.3 So sánh theo cặp quan trọng

| So sánh                             | AI: bandwidth                     | CPU: latency đọc p99              |
| ----------------------------------- | --------------------------------- | --------------------------------- |
| FCFS − FR-FCFS (OPEN, RoBaCo)       | 0 (giống hệt)                     | **+753 ± 41 ns (+28,7 %)**        |
| CLOSE − OPEN (RoBaCo, FR-FCFS)      | **−5,557 ± 0,003 GB/s (−69,5 %)** | **+1 464 ± 58 ns (+55,8 %)**      |
| RoBaCo-XOR − RoBaCo (OPEN, FR-FCFS) | −0,007 GB/s (−0,09 %)             | +10 ± 44 ns n.s.                  |
| RoCoBa − RoBaCo (OPEN, FR-FCFS)     | −0,011 GB/s (−0,14 %)             | +1 583 ± 62 ns (+60,4 %)          |
| BaRoCo − RoBaCo (OPEN, FR-FCFS)     | −0,222 GB/s (−2,8 %)              | +1 933 ± 59 ns (+73,7 %), quá tải |

Các hình khác: `figures/ai_read_avg.png`, `ai_read_p99.png`, `ai_row_hit.png`, `cpu_bandwidth.png`, `cpu_read_avg.png`, `cpu_e2e_p99.png`, `cpu_row_hit.png`.

## 6. Đánh giá

Điều kiện xong được đáp ứng: đủ 32 case × 5 seed (160 lượt chạy), mỗi lượt có file truy vết; đủ chỉ số cho cả hai workload, có đơn vị; không có lượt chạy lỗi.
Không có case bất thường cần chạy lại.
Các cấu hình quá tải là kết quả thật của cấu hình đó (dồn tải vào ít bank), không phải lỗi chạy; chúng được đánh dấu bằng cột served / offered.

## 7. Vấn đề và giới hạn

- Độ dao động giữa các seed rất nhỏ so với khác biệt giữa các cấu hình (bandwidth AI ±0,003 GB/s, p99 CPU ±1–3 %), nên không cần thêm seed.
- Phân tích nguyên nhân và khuyến nghi nằm ở M7; đối chiếu với workload thật ở M8.
