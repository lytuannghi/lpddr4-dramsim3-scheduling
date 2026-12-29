# M7. Phân tích kết quả và khuyến nghi

## 1. Mục tiêu

Giải thích nguyên nhân của các khác biệt đo ở M6, không chỉ mô tả biểu đồ tăng hay giảm, và chọn cấu hình phù hợp cho từng workload, nêu rõ đánh đổi giữa bandwidth và latency.
Milestone này ứng với tuần 8 của kế hoạch.

Điều kiện xong: có biểu đồ và nhận xét cho cả ba yếu tố; có khuyến nghi riêng cho AI và CPU, kèm số liệu và lý do.

## 2. Việc đã làm

- Phân tích bảng và so sánh theo cặp của M6 (`../m06_main/tables.md`, `../m06_main/figures/`).
- Ví dụ lịch lệnh DRAM: build DRAMsim3 có `CMD_TRACE` từ cùng source và chạy lại một đoạn trace của M6 (`scripts/cmd_examples.py`, kết quả `cmd_examples.md`).
- Kiểm tra định luật Little giữa thông lượng, latency và độ chiếm dụng hàng đợi.

## 3. Ba cơ chế giải thích gần như mọi kết quả

1. **Row buffer.** Một row đã mở cho truy cập tiếp theo với giá RL + burst = 28 chu kỳ.
   Row đóng cần thêm ACTIVATE (tRCD = 20); row khác đang mở cần thêm PRECHARGE (tRP = 20).
   Hai ACTIVATE của cùng một bank cách nhau ít nhất tRC = 65 chu kỳ.
2. **Song song giữa các bank.** Hai ACTIVATE ở hai bank khác nhau chỉ cần cách nhau tRRD = 11 chu kỳ.
   Khi mỗi request cần một ACTIVATE, giới hạn là 5,8 GB/s nếu tải rải trên nhiều bank, và 1,0 GB/s nếu dồn vào một bank (M4).
3. **Hàng đợi.** Ở tải bão hòa, read buffer luôn đầy; theo định luật Little, latency = số request trong controller / thông lượng.
   Latency khi đó phản ánh kích thước hàng đợi, không phải tốc độ phục vụ.

## 4. Workload AI

### 4.1 Row policy: open-page vượt trội

| Mapping    | Open-page  | Close-page | Thay đổi |
| ---------- | ---------- | ---------- | -------- |
| RoBaCo     | 7,998 GB/s | 2,441 GB/s | −69,5 %  |
| RoCoBa     | 7,987      | 5,809      | −27,3 %  |
| BaRoCo     | 7,776      | 1,371      | −82,4 %  |
| RoBaCo-XOR | 7,992      | 2,380      | −70,2 %  |

Nguyên nhân (lịch lệnh, `cmd_examples.md` mục 2): weights và KV được đọc tuần tự, nên một row mở phục vụ trung bình **44,7 lần truy cập**.
Close-page bắt mỗi burst có một ACTIVATE riêng; trong cùng một bank các ACTIVATE cách nhau đúng tRC = 65 chu kỳ (24275, 24340, 24405…), trong khi một burst chỉ chiếm 8 chu kỳ bus.
Bus dữ liệu vì vậy chỉ bận 28,8 % so với 93,8 %.
RoCoBa đỡ thiệt hơn vì các request liên tiếp sang các bank khác nhau, nên giới hạn là tRRD (5,8 GB/s) thay vì tRC.
Năng lượng mỗi bit tăng từ 9,3 lên 20,5–28,5 pJ/bit (tương đối; mục `[power]` chưa kiểm chứng).

### 4.2 Mapping: RoBaCo và XOR tốt nhất, BaRoCo mất 2,8 %

Với open-page, RoBaCo đạt 7,998 GB/s, đúng mức trần do refresh đo ở M2 (8,00), nên không mapping nào có thể vượt.

- **BaRoCo (−2,8 %).** 72 % lưu lượng nằm ở bank 0 (cả 84 MiB weights nằm trong vùng 128 MB của bank 0).
  Mỗi lần luồng weights sang row mới, bank 0 phải PRECHARGE rồi ACTIVATE ngay trên đường dữ liệu:
  ở lịch lệnh, lần đọc cuối của row 25 ở chu kỳ 20232, lần đọc đầu của row 26 ở 20288, nghĩa là bank 0 mất 56 chu kỳ.
  Luồng KV ở các bank khác chỉ lấp được một phần, nên số chu kỳ bus rảnh tăng từ 31 974 lên 46 930 trên đoạn 60 000 request.
  Với RoBaCo, page 4 KB kế tiếp nằm ở bank khác, được ACTIVATE trong lúc bank hiện tại còn truyền dữ liệu.
- **RoCoBa (−0,14 %) và XOR (−0,09 %)**: gần như bằng RoBaCo.
  RoCoBa làm row locality giảm còn 84 % (hai luồng DMA đè lên row của nhau), nhưng các bank song song che được.

### 4.3 Scheduler: không có khác biệt

FR-FCFS và FCFS cho kết quả giống hệt nhau ở 7 trong 8 cặp (row policy, mapping); cặp còn lại (open-page, RoCoBa) chỉ lệch 0,4 % ở latency trung bình, bandwidth như nhau.
Nguyên nhân: request đến theo đúng thứ tự row.
Row locality theo thứ tự trace là 98,3 % (M5), còn row hit đạt được là 97,7 %, nên FR-FCFS không còn row hit nào để "tìm trước".
Với AI, một scheduler đơn giản (FCFS) là đủ.

### 4.4 Latency của AI là hệ quả của hàng đợi

| Mapping (open-page) | Bandwidth  | Latency đọc TB | Request trong controller (đo) | Thông lượng × latency |
| ------------------- | ---------- | -------------- | ----------------------------- | --------------------- |
| RoBaCo              | 7,998 GB/s | 436 ns         | 51,3                          | 54,5                  |
| RoCoBa              | 7,987      | 704            | 84,8                          | 87,9                  |
| BaRoCo              | 7,776      | 385            | 43,7                          | 46,7                  |

Định luật Little khớp; phần chênh khoảng 3 request là các request đang truyền dữ liệu.
RoCoBa rải lệnh trên cả 8 hàng đợi lệnh (trung bình 52,8 lệnh) nên latency cao.
BaRoCo dồn lệnh vào một hàng đợi (11,7 lệnh) nên latency thấp hơn, dù bandwidth thấp hơn.
Kết luận: với AI ở tải bão hòa, so latency giữa các cấu hình không có ý nghĩa; chỉ số đúng là bandwidth hoặc thời gian một bước decode.
Kích thước buffer quyết định latency mà không thêm bandwidth; M9 kiểm tra điều này.

## 5. Workload CPU

### 5.1 Scheduler: FR-FCFS giảm p99 khoảng 22 %

Với open-page và RoBaCo, FCFS làm latency đọc p99 tăng **+753 ± 41 ns (+28,7 %)** và latency end-to-end p99 tăng **+1 312 ± 218 ns (+36,8 %)**.

Nguyên nhân: CPU có row locality thấp theo thứ tự trace (8,6 %), nhưng trong hàng đợi thường có vài request cùng row (luồng tuần tự, vùng nóng).
FR-FCFS phục vụ chúng trước khi đóng row: row hit tăng từ 9,6 % lên 14,7 %.
Ví dụ ở lịch lệnh (`cmd_examples.md` mục 1, bank 5):

- FR-FCFS đọc column 4, 5, 6 của row 9226 rồi mới đóng row để sang row 13166.
- FCFS đọc column 4, 5, rồi theo đúng thứ tự đến phải đóng row 9226 cho request cũ hơn của row 13166 (PRECHARGE ở chu kỳ 101492).
  Sau đó FCFS phải mở lại row 9226 (ACTIVATE ở 101607) để đọc column 6 và 7.
  Mỗi lần như vậy tốn một cặp PRECHARGE và ACTIVATE thừa, khoảng 40 chu kỳ của bank đó.

Trên 20 000 request đầu, FCFS cần 18 169 ACTIVATE so với 17 171 (thêm 5,8 %).
Bandwidth trung bình không đổi (cả hai theo kịp 40 % tải), nhưng trong các đợt tải cao thì mỗi ACTIVATE thừa kéo dài hàng đợi, nên phần đuôi latency tăng.

### 5.2 Row policy: open-page tốt hơn, dù CPU có row locality thấp

Close-page làm p99 tăng **+1 464 ± 58 ns (+55,8 %)** (RoBaCo, FR-FCFS).
Close-page chỉ có lợi khi số row conflict lớn hơn số row hit (M4, mục 4.2): latency khi không có hàng đợi là 49 chu kỳ, so với 29 cho hit và 69 cho conflict.
CPU ở đây có 14,7 % row hit nhờ FR-FCFS, và trong các đợt tải cao (gấp đôi peak), close-page bắt mọi request phải ACTIVATE.
Thông lượng khi đó bị giới hạn bởi tRRD và tFAW (5,8 GB/s), thấp hơn tốc độ phục vụ của open-page khi có row hit.
Hàng đợi trong mỗi đợt dài hơn, nên latency đuôi tăng.

### 5.3 Mapping: RoBaCo và XOR như nhau; RoCoBa và BaRoCo làm hại

| Mapping (open-page, FR-FCFS) | p99              | Served / offered | Nguyên nhân                                                                                |
| ---------------------------- | ---------------- | ---------------- | ------------------------------------------------------------------------------------------ |
| RoBaCo                       | 2 622 ns         | 100 %            | Tải đều 8 bank (bank bận nhất 12,5 %)                                                      |
| RoBaCo-XOR                   | 2 632 ns (n.s.)  | 100 %            | Như RoBaCo; workload tổng hợp không có stride lũy thừa 2 trùng bank                        |
| RoCoBa                       | 4 205 ns (+60 %) | 100 %            | Luồng stride 4 KB dồn vào bank 0 (bank bận nhất 25 %); row hit giảm còn 10,5 %             |
| BaRoCo                       | 4 555 ns (+74 %) | **49,9 %**       | Vùng 256 MB của CPU chỉ phủ 2 bank: chỉ phục vụ được nửa tải, hàng đợi tăng không giới hạn |

## 6. Độ tin cậy

- Nửa khoảng tin cậy 95 % trên 5 seed: bandwidth AI ±0,003 GB/s; p99 CPU ±30–130 ns (1–4 %).
  Mọi kết luận ở trên dựa trên khác biệt lớn hơn nhiều lần khoảng tin cậy.
  Các khác biệt nhỏ hơn khoảng tin cậy được ghi "n.s." và không dùng để kết luận.
- Không có case bất thường; các cấu hình quá tải là hệ quả thật của việc dồn tải vào ít bank.

## 7. Khuyến nghi

| Workload                             | Cấu hình                                                            | Số liệu                                                        | Lý do                                                                                                        |
| ------------------------------------ | ------------------------------------------------------------------- | -------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| AI (LLM decode)                      | **Open-page, RoBaCo (hoặc XOR), scheduler nào cũng được (FCFS đủ)** | 7,998 GB/s, đúng mức trần do refresh                           | Truy cập tuần tự: row hit 97,7 %, bank kế tiếp được chuẩn bị trước; không có gì để đổi thứ tự                |
| CPU                                  | **Open-page, RoBaCo hoặc XOR, FR-FCFS**                             | p99 2 622 ns, E2E p99 3 569 ns                                 | FR-FCFS lấy thêm row hit (−22 % p99 so với FCFS); open-page tránh giới hạn tRRD trong các đợt tải cao        |
| Một controller dùng chung cho cả hai | **Open-page, RoBaCo-XOR, FR-FCFS**                                  | AI −0,09 % so với tốt nhất; CPU khác biệt n.s. so với tốt nhất | Gần tối ưu cho cả hai; XOR chống các stride lũy thừa 2 dồn vào một bank (M4: stride 32 KB nhanh gấp 5,8 lần) |

Đánh đổi giữa bandwidth và latency:

- Với AI, bandwidth đã chạm trần; tăng buffer chỉ làm tăng latency (định luật Little), không tăng bandwidth.
- Với CPU, latency đuôi là chỉ số cần tối ưu; mọi lựa chọn làm tăng số ACTIVATE (FCFS, close-page, mapping dồn bank) đều làm đuôi latency dài ra trong các đợt tải cao.
- Cấu hình nên tránh với cả hai workload: close-page và BaRoCo.

Các khuyến nghi này được kiểm tra lại với workload thật ở M8 và với mô phỏng vòng kín gem5 ở M10.

## 8. Giới hạn

- Trace tổng hợp: kết luận về CPU phụ thuộc vào tỉ lệ thành phần và độ dài đợt đã giả định (M5); M8 kiểm tra với chương trình thật.
- Trace mở: CPU không chậm lại khi bộ nhớ chậm, nên ở cấu hình quá tải hàng đợi tăng không giới hạn, điều không xảy ra với CPU thật.
- Năng lượng chỉ so sánh tương đối.
