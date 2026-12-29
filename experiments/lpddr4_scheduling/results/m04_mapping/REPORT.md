# M4. Address mapping và row policy

## 1. Mục tiêu

Chuẩn bị hai trong ba yếu tố so sánh chính của đề tài và chứng minh mỗi tham số thật sự có tác dụng:

- 4 phương án address mapping, kèm ví dụ giải mã địa chỉ cụ thể;
- 2 row policy: open-page và close-page.

Milestone này ứng với tuần 5 của kế hoạch.
Điều kiện xong: có ví dụ giải mã địa chỉ; có test chứng minh mỗi tham số có tác dụng.

## 2. Việc đã làm

- `scripts/addrmap.py`: bộ giải mã và mã hóa địa chỉ, làm theo đúng `Config::CalculateSize`, `SetAddressMapping` và `AddressMapping` của DRAMsim3, kể cả `bank_xor`.
- `workloads/gen_mapped.py`: sinh trace đặt request vào bank, row và column chỉ định, theo đúng mapping của case.
- Mapping thứ tư `bank_xor` được cài đặt ở commit `bfacc7e` (cùng commit với FCFS, xem M3).
- Bốn phần thí nghiệm (`configs/matrices/m04.json` và `m04_prefix.json`), 94 lần chạy (83 với simulator `abe920e`, 11 với `5cd0e04`, bản trước khi sửa lỗi timing, cho phần D):
  - A: kiểm chứng bộ giải mã bằng chính DRAMsim3;
  - B: latency của từng row policy khi không có hàng đợi;
  - C: 4 mapping × 2 row policy trên 5 mẫu truy cập cơ bản;
  - D: tác động của lỗi timing close-page sửa ở M1.

## 3. Cách làm

### 3.1 Bốn mapping

Config mục tiêu có 1 channel, 1 rank, 8 bank, 32 768 row, 64 column-burst (64 B) mỗi row.
Địa chỉ dùng 30 bit (1 GB); 6 bit thấp là offset trong một request 64 B.

| Tên        | `address_mapping`                  | Bit row | Bit bank             | Bit column | Ý tưởng                                                                                                                |
| ---------- | ---------------------------------- | ------- | -------------------- | ---------- | ---------------------------------------------------------------------------------------------------------------------- |
| RoBaCo     | `rochrababgco`                     | [29:15] | [14:12]              | [11:6]     | Mỗi page 4 KB (64 request) nằm trọn một bank; page kế tiếp sang bank kế tiếp. Kiểu MC tham khảo, mặc định của DRAMsim3 |
| RoCoBa     | `rochrabgcoba`                     | [29:15] | [8:6]                | [14:9]     | Các request 64 B liên tiếp sang 8 bank khác nhau                                                                       |
| BaRoCo     | `chrabgbaroco`                     | [26:12] | [29:27]              | [11:6]     | Mỗi bank giữ một vùng 128 MB liên tục                                                                                  |
| RoBaCo-XOR | `rochrababgco` + `bank_xor = true` | [29:15] | [14:12] XOR row[2:0] | [11:6]     | Như RoBaCo, nhưng các row khác nhau của cùng một "bank" được rải sang các bank khác (Zhang và cộng sự, MICRO 2000)     |

Ví dụ giải mã (b = bank, r = row, c = column-burst):

| Địa chỉ      | RoBaCo        | RoCoBa        | BaRoCo        | RoBaCo-XOR    |
| ------------ | ------------- | ------------- | ------------- | ------------- |
| `0x0`        | b0 r0 c0      | b0 r0 c0      | b0 r0 c0      | b0 r0 c0      |
| `0x40`       | b0 r0 c1      | b1 r0 c0      | b0 r0 c1      | b0 r0 c1      |
| `0x1000`     | b1 r0 c0      | b0 r0 c8      | b0 r1 c0      | b1 r0 c0      |
| `0x8000`     | b0 r1 c0      | b0 r1 c0      | b0 r8 c0      | b1 r1 c0      |
| `0x10000`    | b0 r2 c0      | b0 r2 c0      | b0 r16 c0     | b2 r2 c0      |
| `0x2468ACC0` | b2 r18641 c51 | b3 r18641 c22 | b4 r18058 c51 | b3 r18641 c51 |

Cách tự kiểm tra: `python3 scripts/addrmap.py configs/LPDDR4_2133_x32.ini --set system.address_mapping=rochrabgcoba decode 0x40`.

### 3.2 Hai row policy

- `OPEN_PAGE`: sau READ/WRITE, row giữ mở; request sau cùng row là row hit, khác row là row conflict (PRECHARGE rồi ACTIVATE).
- `CLOSE_PAGE`: mọi READ/WRITE kèm auto-precharge; mọi request là row miss (chỉ cần ACTIVATE).

## 4. Kết quả

### 4.1 A: bộ giải mã khớp với DRAMsim3

Với mỗi mapping, bộ giải mã chọn địa chỉ cho ba tình huống; DRAMsim3 cho đúng số lệnh dự kiến ở cả 4 mapping:

| Tình huống                                         | Dự kiến                        | Đo được (cả 4 mapping)                           |
| -------------------------------------------------- | ------------------------------ | ------------------------------------------------ |
| 64 request cùng bank 3, row 100                    | 1 ACTIVATE, 63 row hit         | 1 ACTIVATE, hit 98,4 % (63/64)                   |
| 1 request vào mỗi bank, cùng row                   | 8 ACTIVATE, 8 miss, 0 conflict | 8 ACTIVATE, 100 % miss, 0 % conflict, 128 chu kỳ |
| 64 request xen kẽ row 100 và 101 của bank 3 (FCFS) | 64 ACTIVATE, 63 conflict       | 64 ACTIVATE, conflict 98,4 %                     |

Vậy cả 4 mapping (kể cả XOR) hoạt động đúng như thiết kế, và `addrmap.py` có thể dùng để thiết kế trace và giải thích kết quả.

### 4.2 B: latency của row policy khi không có hàng đợi

2 000 request, mỗi 200 chu kỳ một request, mapping RoBaCo:

| Mẫu                       | Row policy | p50 (chu kỳ) | Tính tay                         | Trung bình | Loại truy cập   |
| ------------------------- | ---------- | ------------ | -------------------------------- | ---------- | --------------- |
| Cùng một row              | OPEN       | 29           | RL + burst + 1 = 29              | 35,5       | 95,2 % hit      |
| Cùng một row              | CLOSE      | 49           | tRCD + RL + burst + 1 = 49       | 55,8       | 100 % miss      |
| Hai row xen kẽ, cùng bank | OPEN       | 69           | tRP + tRCD + RL + burst + 1 = 69 | 76,7       | 95,7 % conflict |
| Hai row xen kẽ, cùng bank | CLOSE      | 49           | 49                               | 55,8       | 100 % miss      |

Latency khớp tính tay tới từng chu kỳ.
Close-page đổi một row hit (29) lấy một miss (49), nhưng tránh được row conflict (69).
Close-page có lợi về latency khi tỉ lệ conflict lớn hơn tỉ lệ hit, cụ thể khi 20 × hit < 20 × conflict.

### 4.3 C: 4 mapping × 2 row policy trên 5 mẫu truy cập

200 000 lần đọc, tải bão hòa, FR-FCFS.
`rand_read` là trung bình 3 seed, nửa khoảng tin cậy 95 % là ±0,007 GB/s.

Bandwidth (GB/s):

| Mapping / policy   | Tuần tự   | Ngẫu nhiên | Stride 4 KB | Stride 32 KB | Pingpong 8 bank |
| ------------------ | --------- | ---------- | ----------- | ------------ | --------------- |
| RoBaCo / OPEN      | **8,001** | 5,781      | 5,808       | 0,997        | **8,001**       |
| RoBaCo / CLOSE     | 2,377     | 5,793      | 5,809       | 0,995        | 5,809           |
| RoCoBa / OPEN      | **8,002** | 5,782      | 4,948       | 0,997        | 7,998           |
| RoCoBa / CLOSE     | 5,809     | 5,794      | 0,995       | 0,995        | 5,809           |
| BaRoCo / OPEN      | 7,476     | 5,781      | 0,998       | 1,006        | 0,997           |
| BaRoCo / CLOSE     | 0,995     | 5,793      | 0,996       | 1,004        | 0,995           |
| RoBaCo-XOR / OPEN  | 7,986     | 5,784      | 5,807       | **5,808**    | **8,001**       |
| RoBaCo-XOR / CLOSE | 2,284     | 5,796      | 5,809       | **5,809**    | 5,809           |

Row hit (open-page; close-page luôn 0 %):

| Mapping    | Tuần tự | Ngẫu nhiên | Stride 4 KB | Stride 32 KB | Pingpong 8 bank |
| ---------- | ------- | ---------- | ----------- | ------------ | --------------- |
| RoBaCo     | 98,0 %  | 0,0 %      | 0,0 %       | 0,0 %        | 74,0 %          |
| RoCoBa     | 96,8 %  | 0,0 %      | 87,2 %      | 0,0 %        | 74,0 %          |
| BaRoCo     | 98,2 %  | 0,0 %      | 0,0 %       | 0,0 %        | 0,0 %           |
| RoBaCo-XOR | 98,0 %  | 0,0 %      | 0,0 %       | 0,0 %        | 74,0 %          |

Ba mức giới hạn giải thích gần như mọi ô của bảng:

| Mức                                                  | Giá trị   | Khi nào                                       |
| ---------------------------------------------------- | --------- | --------------------------------------------- |
| Bus dữ liệu (trừ refresh)                            | 8,00 GB/s | Row hit liên tục                              |
| tRRD: một ACTIVATE mỗi 11 chu kỳ, các bank khác nhau | 5,8 GB/s  | Mỗi request một ACTIVATE, rải trên nhiều bank |
| tRC: một ACTIVATE mỗi 65 chu kỳ trong một bank       | 1,0 GB/s  | Mỗi request một ACTIVATE, dồn vào một bank    |

Nhận xét:

1. **Truy cập ngẫu nhiên không phụ thuộc mapping và row policy.**
   Mọi tổ hợp cho 5,78–5,80 GB/s: mỗi request cần một ACTIVATE và các request đã rải đều trên 8 bank, nên tRRD là giới hạn.
   Close-page tốt hơn khoảng 0,2 % vì bỏ được PRECHARGE trước mỗi ACTIVATE.
2. **Close-page rất bất lợi cho luồng tuần tự, mức độ tùy mapping.**
   Với RoBaCo, 64 request liên tiếp vào cùng một bank, mỗi request một ACTIVATE, nên bị giới hạn bởi tRC; các bank chỉ chồng lên nhau một phần, đạt 2,38 GB/s (−70 %).
   RoCoBa rải các request liên tiếp sang 8 bank nên đạt mức tRRD, 5,81 GB/s.
   BaRoCo dồn cả luồng vào một bank: 0,995 GB/s, đúng 64 B / tRC.
3. **Stride là lũy thừa của 2 có thể dồn mọi request vào một bank.**
   Stride 32 KB đúng bằng một row: với RoBaCo, mọi request vào cùng một bank, row khác nhau, nên chỉ đạt 1,0 GB/s.
   **XOR rải chúng sang 8 bank: 5,81 GB/s, gấp 5,8 lần**, mà không làm hỏng luồng tuần tự (7,99 so với 8,00 GB/s).
   Với stride 4 KB, chiều ngược lại xảy ra với RoCoBa: bit 12 thuộc column nên mọi request vào bank 0.
4. **BaRoCo chỉ tốt khi các luồng nằm ở các vùng 128 MB khác nhau.**
   Một luồng duy nhất dồn vào một bank: không có song song giữa các bank, row conflict không che được (7,48 GB/s với đọc tuần tự).
5. **Pingpong 8 bank** (hai row xen kẽ trong mỗi bank) cho thấy FR-FCFS gom row hit (74 %) và đạt 8,0 GB/s ở open-page với RoBaCo, RoCoBa và XOR; BaRoCo đặt mọi thứ vào một bank.

### 4.4 D: tác động của lỗi timing close-page (M1)

Cùng thí nghiệm, close-page, mapping RoBaCo, chạy với simulator trước khi sửa (`5cd0e04`) và sau khi sửa (`abe920e`):

| Mẫu                    | Trước      | Sau        | Thay đổi                         |
| ---------------------- | ---------- | ---------- | -------------------------------- |
| Đọc tuần tự            | 2,377 GB/s | 2,377 GB/s | 0,0 %                            |
| Đọc ngẫu nhiên         | 5,793      | 5,793      | 0,0 %                            |
| Hai row xen kẽ, 1 bank | 0,995      | 0,995      | 0,0 %                            |
| Tuần tự, 30 % ghi      | 2,496      | 2,539      | **+1,7 %** (±0,009)              |
| Ngẫu nhiên, 30 % ghi   | 4,675      | 4,650      | −0,5 % (±0,03, không có ý nghĩa) |

Lỗi thừa 8 chu kỳ ở khoảng READ có auto-precharge → ACTIVATE thường không phải giới hạn, vì tRC = 65 chu kỳ lớn hơn 20 + 8 + 20 + 8 = 56.
Nó chỉ có tác dụng khi READ bị trễ sau ACTIVATE của nó, ví dụ vì phải đổi chiều bus khi có ghi.
Tác động đo được tối đa 1,7 %, nhỏ hơn đánh giá ban đầu ở M1; báo cáo M1 và CHANGELOG đã được sửa theo số đo này.

## 5. Đánh giá

Điều kiện xong được đáp ứng:

- Có ví dụ giải mã địa chỉ và công cụ để tự giải mã.
- Phần A chứng minh mapping và bank XOR có tác dụng đúng như thiết kế (cả 4 mapping cho đúng số ACTIVATE dự kiến).
- Phần B chứng minh row policy có tác dụng (latency khớp tính tay tới từng chu kỳ).
- Phần C cho thấy mỗi tổ hợp thay đổi kết quả theo cách giải thích được bằng ba mức giới hạn bus, tRRD và tRC.

## 6. Vấn đề và giới hạn

- Chuỗi `address_mapping` của DRAMsim3 chỉ cho hoán vị các trường nguyên khối, không tách một trường thành hai phần (ví dụ column cao và column thấp ở hai phía bank).
  Vì vậy mapping kiểu "row | column cao | bank | column thấp", phổ biến ở controller thật, không thử được mà không sửa code.
- Mẫu ở mục 4.3 là mẫu cơ bản để hiểu cơ chế; kết luận về workload thật nằm ở M6–M8.

## 7. Đầu vào cho milestone sau

- M6 dùng 4 mapping và 2 row policy ở trên, kết hợp với 2 scheduler (M3) và 2 workload (M5).
- Dự đoán cần kiểm chứng ở M6:
  - Với AI (đọc tuần tự weights và KV), open-page cùng RoBaCo hoặc XOR sẽ tốt nhất.
  - Với CPU (ngẫu nhiên nhiều), mapping và policy ít quan trọng hơn, trừ các luồng stride.
