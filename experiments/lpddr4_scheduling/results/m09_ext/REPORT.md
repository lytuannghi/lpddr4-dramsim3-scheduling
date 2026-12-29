# M9. Khảo sát mở rộng

## 1. Mục tiêu

Ngoài ba yếu tố chính (scheduler, row policy, address mapping), khảo sát xem các tham số khác của controller (phần A) và đặc tính của workload (phần B) thay đổi kết quả ra sao.
Milestone này ứng với tuần 9–10 của kế hoạch: thử dung lượng queue (tuần 9), rồi chọn thêm khảo sát về mức tải, tỉ lệ đọc/ghi và kiểu truy cập (tuần 10).

Điều kiện xong: mỗi khảo sát có biểu đồ hoặc bảng và nhận xét, kèm nguyên nhân.

## 2. Việc đã làm

- Ma trận `configs/matrices/m09.json`, sinh bằng `make_m09.py`: 12 khảo sát, 97 case × 3 seed = **291 lượt chạy**.
- Mỗi khảo sát đổi đúng một thứ so với cấu hình gốc, giữ nguyên mọi thứ khác.
  Cấu hình gốc là khuyến nghi của M7: open-page, RoBaCo, FR-FCFS; read buffer và write buffer 32 entry mỗi loại, hàng đợi lệnh 8 entry mỗi bank, write drain khi write buffer có 8 request hoặc khi controller rảnh, refresh theo rank, không self-refresh.
- Chạy bằng `scripts/run_cases.py` (simulator commit `48f5dab`), tổng hợp bằng `scripts/analyze_ext.py` (`tables.md`, `figures/`).

## 3. Các khảo sát

| Khảo sát | Thay đổi                                                                                             | Workload | Câu hỏi                                                               |
| -------- | ---------------------------------------------------------------------------------------------------- | -------- | --------------------------------------------------------------------- |
| A1       | Read và write buffer: 8, 16, 32, 64 entry mỗi loại                                                   | AI, CPU  | Buffer sâu hơn có thêm bandwidth hay chỉ thêm latency?                |
| A2       | Hàng đợi lệnh mỗi bank: 4, 8, 16, 32 entry                                                           | AI, CPU  | Như A1, ở tầng lệnh                                                   |
| A3       | Cấu trúc hàng đợi: theo bank (8 × 8) hoặc theo rank (1 × 8, 1 × 64); với FR-FCFS và FCFS             | AI, CPU  | FCFS toàn kênh (một hàng đợi cho cả rank) khác FCFS theo bank ra sao? |
| A4       | Ngưỡng write drain 4, 8, 16, 24; drain khi rảnh bật hoặc tắt                                         | CPU      | Chính sách gom ghi ảnh hưởng latency đọc thế nào?                     |
| A5       | Refresh theo rank hoặc theo bank; nhiệt độ thường hoặc trên 85 °C (tREFI giảm một nửa)               | AI, CPU  | Refresh tốn bao nhiêu, và refresh theo bank có bù được không?         |
| A6       | Self-refresh tắt, hoặc bật với ngưỡng rảnh 200, 1 000, 5 000 chu kỳ; tải 40 % và 10 %                | CPU      | Self-refresh tiết kiệm bao nhiêu năng lượng và làm chậm bao nhiêu?    |
| B1       | Tải CPU 10 % tới 120 % peak; FR-FCFS và FCFS                                                         | CPU      | Khi nào bộ nhớ bão hòa, và scheduler quan trọng ở mức tải nào?        |
| B2       | Tỉ lệ ghi 0, 10, 30, 50 %                                                                            | CPU      | Chi phí của ghi                                                       |
| B3       | Thành phần truy cập: mặc định, chủ yếu ngẫu nhiên, chủ yếu luồng, chủ yếu vùng nóng; FR-FCFS và FCFS | CPU      | Lợi ích của FR-FCFS phụ thuộc kiểu truy cập ra sao?                   |
| B4       | Batch 1, 4, 8, 16                                                                                    | AI       | Tỉ lệ KV trong lưu lượng thay đổi kết quả ra sao?                     |
| B5       | Context 512, 2 048, 8 192 token                                                                      | AI       | Như B4                                                                |
| B6       | KV cache theo block rải rác (paged) hoặc liên tục; FR-FCFS và FCFS                                   | AI       | Cách xếp KV có làm scheduler quan trọng trở lại không?                |

Mỗi điểm là trung bình 3 seed; so sánh với điểm gốc làm theo cặp seed (cùng trace), kèm nửa khoảng tin cậy 95 %, như ở M6.
Bảng đầy đủ (mọi chỉ số, mọi so sánh theo cặp) ở `tables.md`.

## 4. Kiểm tra dữ liệu

| Kiểm tra  | Kết quả                                                                                                                                                                                                             |
| --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Lượt chạy | 291/291 hoàn tất: 283 `OK`, 8 `WARNING`                                                                                                                                                                             |
| `WARNING` | Đúng 8 lượt của A4 có `write_drain_when_idle = false`: 1–13 request ghi cuối trace được báo hoàn tất nhưng không được ghi xuống DRAM, đúng như cảnh báo của chính DRAMsim3 cho cấu hình này; các chỉ số khác hợp lệ |
| Simulator | Một commit (`48f5dab`) cho cả 291 lượt                                                                                                                                                                              |
| Trace     | Mỗi (generator, tham số, seed) có đúng một sha256                                                                                                                                                                   |

Lần chạy đầu (commit `d1b6130`) làm lộ hai lỗi có sẵn của DRAMsim3, đã được sửa trước khi chạy lại toàn bộ M9 (mục 6).

## 5. Kết quả

### 5.1 A1, A2: kích thước buffer và hàng đợi lệnh

| Thay đổi so với gốc           | AI: bandwidth | AI: latency đọc TB | CPU: latency đọc p99 trong controller | CPU: latency E2E p99 |
| ----------------------------- | ------------- | ------------------ | ------------------------------------- | -------------------- |
| Buffer 8 entry (gốc 32)       | −0,9 %        | −57,9 %            | −42,3 %                               | **−6,3 %**           |
| Buffer 16 entry               | −0,9 %        | −37,3 %            | −26,1 %                               | −6,4 %               |
| Buffer 64 entry               | +0,0 %        | +74,1 %            | +16,0 %                               | −6,0 %, n.s.         |
| Hàng đợi lệnh 4 entry (gốc 8) | −0,2 %        | −18,6 %            | −5,9 %                                | n.s.                 |
| Hàng đợi lệnh 16 entry        | 0,0 %         | +46,7 %            | n.s.                                  | **−11,2 %**          |
| Hàng đợi lệnh 32 entry        | −0,1 %        | +180,3 %           | +6,9 %                                | **−19,7 %**          |

![A1: CPU read latency vs buffer entries](figures/a1_buffers_cpu.png)

- **Với AI, buffer chỉ cần đủ để chạm trần.**
  Với 8 hoặc 16 entry, bandwidth thiếu 0,9 %: controller thấy ít request hơn, nên chuẩn bị bank kế tiếp không kịp.
  Từ 32 entry trở lên, bandwidth đã ở mức trần do refresh (8,0 GB/s); tăng nữa chỉ làm latency tăng gần tỉ lệ với số entry (436 lên 759 ns khi buffer từ 32 lên 64), đúng định luật Little.
- **Với CPU, latency trong controller gây hiểu lầm khi kích thước hàng đợi thay đổi.**
  Buffer nhỏ làm p99 trong controller giảm 42 %, nhưng phần chờ chỉ dời ra trước controller: latency E2E p99 chỉ giảm 6,3 %.
  Latency E2E mới là thời gian CPU thật sự chờ, nên là chỉ số đúng để so sánh các kích thước hàng đợi.
- **Hàng đợi lệnh sâu hơn giúp CPU**: với 32 entry mỗi bank, E2E p99 giảm 19,7 %.
  FR-FCFS thấy nhiều request hơn trong mỗi bank, nên tìm được nhiều row hit hơn (row hit 15,2 % so với 14,7 %), và các đợt tải được xả nhanh hơn.

### 5.2 A3: cấu trúc hàng đợi

| Cấu trúc (so với 8 hàng đợi theo bank, 8 entry, FR-FCFS) | AI: bandwidth | CPU: E2E p99 | CPU: served / offered |
| -------------------------------------------------------- | ------------- | ------------ | --------------------- |
| Một hàng đợi theo rank, 8 entry, FR-FCFS                 | −0,9 %        | +14,9 %      | 100 %                 |
| Một hàng đợi theo rank, 64 entry, FR-FCFS                | −0,4 %        | **−18,6 %**  | 100 %                 |
| Theo bank, FCFS (như M6)                                 | 0,0 %         | +34,3 %      | 100 %                 |
| Một hàng đợi theo rank, FCFS (8 hoặc 64 entry)           | **−4,2 %**    | quá tải      | **47,3 %**            |

- **FCFS trên toàn rank làm mất song song giữa các bank.**
  Chỉ lệnh cũ nhất của cả rank được xét, nên khi nó chờ timing (ví dụ chờ tRCD sau ACT), mọi bank khác phải chờ theo.
  CPU chỉ được phục vụ 1,614 GB/s, tức 47,3 % tải, và hàng đợi tăng không giới hạn; AI mất 4,2 %.
  FCFS theo bank, dạng dùng ở M6, giữ được song song giữa các bank nên là đối chứng công bằng hơn cho FR-FCFS.
- **Với FR-FCFS, một hàng đợi chung 64 entry tốt hơn 8 hàng đợi 8 entry cho CPU** (E2E p99 −18,6 %): cùng số entry, nhưng mỗi bank không bị giới hạn ở 8 lệnh khi tải dồn vào ít bank.

### 5.3 A4: chính sách write drain (CPU)

- Khi bật drain lúc controller rảnh (mặc định), ngưỡng drain không có tác dụng: số lần drain (khoảng 19 800) và mọi chỉ số giống nhau ở ngưỡng 4, 8, 16, 24.
  Hầu hết request ghi được xả trong các khoảng rảnh giữa các đợt tải.
- Khi tắt drain lúc rảnh, ngưỡng có tác dụng: số lần drain giảm từ 14 745 (ngưỡng 4) xuống 9 757 (ngưỡng 24), số lần đổi chiều bus giảm tới 5,7 %, nhưng latency đọc trung bình tăng tới 16,2 % và p99 tăng 3,7 % ở ngưỡng 24, vì mỗi đợt drain dài hơn chặn các lần đọc.
- Tắt drain lúc rảnh còn để lại 1–13 request ghi trong buffer khi trace kết thúc.
  Kết luận: giữ drain lúc rảnh; ngưỡng drain không phải tham số đáng chỉnh với workload này.

![A4: read latency p99 vs write drain threshold](figures/a4_drain.png)

### 5.4 A5: refresh theo rank hay theo bank, nhiệt độ thường hay cao

![A5: refresh policy and temperature](figures/a5_refresh.png)

| Refresh (so với REFab, nhiệt độ thường)            | AI: bandwidth           | CPU: E2E p99 |
| -------------------------------------------------- | ----------------------- | ------------ |
| Theo bank (REFpb), nhiệt độ thường                 | **8,488 GB/s (+6,1 %)** | **−15,4 %**  |
| Theo rank (REFab), trên 85 °C (tREFI giảm một nửa) | 7,517 GB/s (−6,0 %)     | +25,5 %      |
| Theo bank (REFpb), trên 85 °C                      | 8,460 GB/s (+5,8 %)     | −9,5 %       |

- **Refresh theo bank gần như xóa chi phí refresh.**
  Với REFab, cả rank dừng 192 chu kỳ mỗi 4 164 chu kỳ; bandwidth AI dừng ở 8,0 GB/s (M2).
  Với REFpb, mỗi lần chỉ một bank dừng 96 chu kỳ, các bank khác vẫn phục vụ; AI đạt **8,488 GB/s, tức 99,5 % peak**.
  Số lệnh REFpb đúng bằng số chu kỳ / tREFIpb (29 400 lệnh trong 15 288 466 chu kỳ), nên refresh không bị bỏ bớt.
- **Ở nhiệt độ cao, REFab mất gấp đôi** (−6,0 % bandwidth AI, E2E p99 CPU +25,5 %), còn REFpb chỉ mất thêm 0,3 %.
- Kết quả này chỉ có sau khi sửa mô hình timing của REFpb trong DRAMsim3 (mục 6).

### 5.5 A6: self-refresh (CPU)

| Self-refresh, ngưỡng rảnh | Tải  | Thời gian trong self-refresh | Công suất TB | Latency đọc TB | E2E p99 |
| ------------------------- | ---- | ---------------------------- | ------------ | -------------- | ------- |
| Bật, 200 chu kỳ           | 40 % | 1,8 %                        | −0,1 %       | +1,8 %         | n.s.    |
| Bật, 200 chu kỳ           | 10 % | 33,7 %                       | **−3,3 %**   | **+33,0 %**    | +7,9 %  |
| Bật, 1 000 chu kỳ         | 10 % | 24,3 %                       | −2,8 %       | +23,8 %        | +6,4 %  |
| Bật, 5 000 chu kỳ         | 10 % | 4,8 %                        | −0,5 %       | +4,5 %         | +1,1 %  |

- Ở tải 40 %, rank hầu như không rảnh đủ lâu để vào self-refresh.
- Ở tải 10 %, rank nằm trong self-refresh tới một phần ba thời gian, nhưng công suất chỉ giảm 3,3 %, còn latency đọc trung bình tăng 33 %: mỗi lần thức dậy tốn tXS = 200 chu kỳ trước lệnh đầu tiên.
- Với open-page, rank chỉ "rảnh" (mọi bank đóng) sau khi một REFRESH đóng các row đang mở, nên self-refresh hiếm khi được dùng nếu không có close-page hoặc cơ chế đóng row khi rảnh.
- Mục `[power]` của config chưa được kiểm chứng với datasheet (M1), nên mức tiết kiệm chỉ là tương đối.
  Kết luận: self-refresh với ngưỡng ngắn đổi một phần latency lấy một phần nhỏ công suất; nó chỉ đáng dùng cho các khoảng nghỉ dài, không phải giữa các đợt tải của CPU.

### 5.6 B1: mức tải của CPU

![B1: CPU end-to-end read p99 vs offered load](figures/b1_load_p99.png)

| Tải đưa vào    | Bandwidth FR-FCFS  | Bandwidth FCFS     | E2E p99: FCFS − FR-FCFS   |
| -------------- | ------------------ | ------------------ | ------------------------- |
| 10 %           | 0,848 GB/s         | 0,848              | +16,2 %                   |
| 30 %           | 2,555              | 2,555              | +28,8 %                   |
| 40 % (gốc)     | 3,414              | 3,414              | +34,3 %                   |
| 50 %           | 4,275              | 4,275              | **+101 %**                |
| 60 %           | 5,111 (99,4 % tải) | 4,774 (**92,9 %**) | FCFS quá tải              |
| 70 % tới 120 % | 5,13 (bão hòa)     | 4,78 (bão hòa)     | −6,9 % bandwidth với FCFS |

- **Bộ nhớ bão hòa ở khoảng 60 % peak** với workload CPU này: FR-FCFS phục vụ tối đa 5,13 GB/s, FCFS 4,78 GB/s (−6,9 %).
  40 % request là ngẫu nhiên, cần một ACT mỗi request, nên giới hạn gần mức tRRD (5,8 GB/s, M4), trừ thêm chi phí đổi chiều bus của 30 % ghi.
- **Lợi ích của FR-FCFS tăng theo tải**: E2E p99 của FCFS cao hơn 16 % ở tải 10 %, 34 % ở 40 %, và gấp đôi ở 50 %, ngay trước điểm bão hòa.
  Từ 60 %, FCFS quá tải trước FR-FCFS.
- Gần điểm bão hòa (60 %), độ lệch giữa các seed rất lớn (E2E p99 FR-FCFS 83 852 ± 107 191 ns): latency đuôi phụ thuộc vào việc trace có đợt tải nào vượt khả năng phục vụ hay không.

### 5.7 B2, B3: tỉ lệ ghi và kiểu truy cập (CPU)

| Tỉ lệ ghi  | Row hit | Đổi chiều bus | Latency đọc p99 | E2E p99  |
| ---------- | ------- | ------------- | --------------- | -------- |
| 0 %        | 20,2 %  | 0             | 1 302 ns        | 1 579 ns |
| 10 %       | 18,0 %  | 38 757        | 1 658 ns        | 2 049 ns |
| 30 % (gốc) | 14,7 %  | 99 111        | 2 645 ns        | 3 595 ns |
| 50 %       | 13,0 %  | 135 662       | 3 145 ns        | 4 098 ns |

Ghi làm latency đọc p99 tăng gấp đôi khi tỉ lệ ghi từ 0 lên 30 %: mỗi lần đổi chiều bus mất 17–22 chu kỳ (M2), và các đợt drain chặn các lần đọc.

| Kiểu truy cập                                          | Row hit FR-FCFS / FCFS | E2E p99: FCFS − FR-FCFS |
| ------------------------------------------------------ | ---------------------- | ----------------------- |
| Mặc định (40 % ngẫu nhiên, 40 % luồng, 20 % vùng nóng) | 14,7 / 9,6 %           | +34,3 %                 |
| Chủ yếu ngẫu nhiên (80 %)                              | 2,4 / 0,9 %            | +8,6 %                  |
| Chủ yếu luồng (80 %)                                   | 33,3 / 27,9 %          | **+72,5 %**             |
| Chủ yếu vùng nóng (80 %)                               | 4,2 / 1,4 %            | +14,9 %                 |

Lợi ích của FR-FCFS tỉ lệ với số row hit có thể gom trong hàng đợi: lớn nhất với các luồng tuần tự đan xen, nhỏ nhất với truy cập ngẫu nhiên.

### 5.8 B4, B5, B6: kịch bản AI

| Thay đổi                           | Bandwidth                          | Thời gian một bước decode (2 layer) |
| ---------------------------------- | ---------------------------------- | ----------------------------------- |
| Batch 1 / 4 / 8 / 16               | 8,000 / 7,997 / 7,998 / 7,973 GB/s | 11,5 / 13,1 / 15,2 / 19,5 ms        |
| Context 512 / 2 048 / 8 192 token  | 7,999 / 7,998 / 7,981 GB/s         | 12,1 / 15,2 / 27,9 ms               |
| KV theo block rải rác / liên tục   | 7,998 / 8,000 GB/s                 | 15,21 / 15,21 ms                    |
| FCFS − FR-FCFS, cả hai cách xếp KV | 0 (giống hệt)                      | 0                                   |

- Bandwidth giữ ở mức trần với mọi batch, context và cách xếp KV; chỉ batch 16 và context 8 192 mất 0,2–0,3 %, khi phần KV (đặt rải rác theo block) chiếm phần lớn hơn của lưu lượng: 43 % với batch 16 và 60 % với context 8 192, so với 28 % ở cấu hình gốc.
- Thời gian một bước tăng tuyến tính với lượng KV: decode bị giới hạn bởi bandwidth, nên mọi byte KV thêm vào đều tính vào thời gian.
- **FCFS vẫn bằng FR-FCFS ở cả hai cách xếp KV**, kể cả khi KV đặt rải rác theo block: mỗi block 16 token là một vùng liên tục vài KB, nên luồng KV vẫn tuần tự trong từng row.
  Kết luận "scheduler không quan trọng với AI" của M7 không phụ thuộc vào cách xếp KV.
  Các kịch bản batch và context chỉ chạy với FR-FCFS, nên chưa kiểm tra trực tiếp scheduler ở đó.

## 6. Hai lỗi của DRAMsim3 tìm được nhờ M9

| Lỗi                                                                                                                                                                                                                                                                     | Phát hiện                                                                                                       | Sửa                                                                                                                                              |
| ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| Self-refresh: request đến ngay sau khi rank vào self-refresh làm run dừng với "Unknown type!" (exit 1). Controller tự gửi SREF_EXIT, nhưng bank đang self-refresh không chấp nhận lệnh này. Lỗi có từ bản gốc, chỉ lộ ra khi rank vào self-refresh nhiều lần (sửa ở M3) | 15 lượt A6 có self-refresh bật bị lỗi ở lần chạy đầu                                                            | Commit `7aabcdb`: bank ở self-refresh chấp nhận SREF_EXIT; rank không vào self-refresh khi còn refresh đang chờ. Test `ctrl-self_refresh_wakeup` |
| Refresh theo bank (REFpb): ràng buộc sau REFRESH_BANK khai báo ở bảng theo rank, không được áp dụng, nên bank vừa refresh có thể ACT ngay; REFpb kế tiếp phải chờ tREFI thay vì tRFCpb; ACT ở bank khác chờ tRFC thay vì tRRD                                           | Lần chạy đầu: AI chỉ đạt 1,449 GB/s với REFpb, và tăng gấp đôi (2,898) khi refresh dày gấp đôi, trái với vật lý | Commit `48f5dab`: bảng timing theo JESD209-4 bảng 23. Test `ctrl-bank_refresh` và 5 assertion trong `test_timing.cc`                             |

Cả hai bản sửa có test mới, test này thất bại ở commit trước và đạt sau khi sửa; 55/55 regression test và mọi Catch test đạt.
Các lượt chạy không bật self-refresh và dùng refresh theo rank cho kết quả giống từng byte trước và sau sửa (6 golden test và 3 case của M9 so từng byte), nên kết quả của M2–M8 không bị ảnh hưởng.

## 7. Đánh giá

Điều kiện xong được đáp ứng: 12 khảo sát đều có bảng (và hình cho các khảo sát chính), so sánh theo cặp với điểm gốc, và nhận xét kèm nguyên nhân.

## 8. Vấn đề và giới hạn

- Mỗi khảo sát đổi một tham số quanh một cấu hình gốc; tương tác giữa các tham số (ví dụ buffer lớn cùng hàng đợi theo rank) chưa được khảo sát.
- Workload là trace tổng hợp của M5; A6 và B1 phụ thuộc vào mô hình đợt tải đã giả định.
- Công suất và năng lượng dùng mục `[power]` chưa kiểm chứng, chỉ dùng để so sánh tương đối.
- Năng lượng của refresh theo bank (A5, các điểm `BANK_LEVEL_STAGGERED`) bị tính sai: config không có `IDD5PB`, giá trị mặc định 5 mA nhỏ hơn `IDD3N`, nên mỗi lệnh REFpb bị trừ năng lượng; cột năng lượng của các điểm này không dùng được (phát hiện khi review sau M12).

## 9. Đầu vào cho milestone sau

- Khuyến nghi bổ sung cho báo cáo tổng: dùng refresh theo bank (REFpb) khi DRAM hỗ trợ; hàng đợi lệnh sâu (16–32 mỗi bank) cho CPU; giữ drain lúc rảnh; không dùng FCFS trên toàn rank.
- M10 kiểm tra các kết luận chính bằng mô phỏng vòng kín.
