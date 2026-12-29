# Log Lệnh Chu Kỳ Thực Tế (`-DCMD_TRACE=1`, `dramsim3ch_0cmd.trace`)

### 1. CPU (10k req): FR-FCFS vs FCFS tại Bank 0
```text
FR-FCFS (ACT=8508, cyc=200484)           | FCFS (ACT=9034, cyc=200410)
-----------------------------------------+-----------------------------------------
clk=50012   precharge b0 r-1    c-1      | clk=50012   precharge b0 r-1    c-1
clk=50292   activate b0 r351f  c30       | clk=50291   activate b0 r351f  c30
clk=50321   read     b0 r351f  c30       | clk=50312   read     b0 r351f  c30
clk=50642   precharge b0 r2dff  c0       | clk=50642   precharge b0 r2dff  c0
clk=50663   activate b0 r2dff  c0        | clk=50663   activate b0 r2dff  c0
clk=50683   read     b0 r2dff  c0        | clk=50683   read     b0 r2dff  c0
clk=50708   precharge b0 r38d6  cf       | clk=50708   precharge b0 r38d6  cf
clk=50740   activate b0 r38d6  cf        | clk=50740   activate b0 r38d6  cf
clk=50760   read     b0 r38d6  cf        | clk=50760   read     b0 r38d6  cf
clk=50791   precharge b0 r350d  c7       | clk=50791   precharge b0 r350d  c7
clk=50833   activate b0 r350d  c7        | clk=50833   activate b0 r350d  c7
clk=50853   write    b0 r350d  c7        | clk=50853   write    b0 r350d  c7
clk=50892   precharge b0 r276c  c2b      | clk=50892   precharge b0 r276c  c2b
clk=50912   activate b0 r276c  c2b       | clk=50912   activate b0 r276c  c2b
clk=50932   write    b0 r276c  c2b       | clk=50932   write    b0 r276c  c2b
clk=50971   precharge b0 r32f8  c1e      | clk=50971   precharge b0 r32f8  c1e
clk=50991   activate b0 r32f8  c1e       | clk=50991   activate b0 r32f8  c1e
clk=51011   write    b0 r32f8  c1e       | clk=51011   write    b0 r32f8  c1e
clk=51050   precharge b0 r352a  c16      | clk=51050   precharge b0 r352a  c16
clk=51070   activate b0 r352a  c16       | clk=51070   activate b0 r352a  c16
clk=51090   write    b0 r352a  c16       | clk=51090   write    b0 r352a  c16
clk=54132   precharge b0 r-1    c-1      | clk=54132   precharge b0 r-1    c-1
```

### 2. AI (5k req): OPEN_PAGE vs CLOSE_PAGE tại Bank 0
```text
OPEN_PAGE (ACT=127, BW=7.948)            | CLOSE_PAGE (ACT=5022, BW=2.396)
-----------------------------------------+-----------------------------------------
clk=2       activate b0 r0     c0        | clk=2       activate b0 r0     c0
clk=22      read     b0 r0     c0        | clk=22      read_p   b0 r0     c0
clk=30      read     b0 r0     c1        | clk=76      activate b0 r0     c1
clk=38      read     b0 r0     c2        | clk=137     read_p   b0 r0     c1
clk=46      read     b0 r0     c3        | clk=165     activate b0 r0     c2
clk=54      read     b0 r0     c4        | clk=194     read_p   b0 r0     c2
clk=62      read     b0 r0     c5        | clk=234     activate b0 r0     c3
clk=70      read     b0 r0     c6        | clk=273     read_p   b0 r0     c3
clk=78      read     b0 r0     c7        | clk=301     activate b0 r0     c4
clk=86      read     b0 r0     c8        | clk=328     read_p   b0 r0     c4
clk=94      read     b0 r0     c9        | clk=368     activate b0 r0     c5
clk=102     read     b0 r0     ca        | clk=407     read_p   b0 r0     c5
clk=110     read     b0 r0     cb        | clk=435     activate b0 r0     c6
clk=118     read     b0 r0     cc        | clk=462     read_p   b0 r0     c6
clk=126     read     b0 r0     cd        | clk=502     activate b0 r0     c7
clk=436     read     b0 r0     ce        | clk=541     read_p   b0 r0     c7
clk=444     read     b0 r0     cf        | clk=569     activate b0 r0     c8
clk=452     read     b0 r0     c10       | clk=596     read_p   b0 r0     c8
clk=460     read     b0 r0     c11       | clk=1334    activate b0 r0     c9
clk=468     read     b0 r0     c12       | clk=1362    read_p   b0 r0     c9
clk=476     read     b0 r0     c13       | clk=1402    activate b0 r0     ca
clk=484     read     b0 r0     c14       | clk=1441    read_p   b0 r0     ca
```

### 3. AI (10k req): REFab (Rank) vs REFpb (Bank) quanh cửa sổ Refresh (~clk 4000)
```text
REFab (REF=20, BW=7.980)                 | REFpb (REFb=155, BW=8.461)
-----------------------------------------+-----------------------------------------
clk=4002    read     b4 r0     c3d       | clk=4001    read     b4 r0     c3b
clk=4010    read     b4 r0     c3e       | clk=4009    read     b4 r0     c3c
clk=4018    read     b4 r0     c3f       | clk=4017    read     b4 r0     c3d
clk=4043    write    b6 r5d8e  c0        | clk=4025    read     b4 r0     c3e
clk=4051    write    b6 r5d8e  c1        | clk=4033    read     b4 r0     c3f
clk=4059    write    b6 r5d8e  c2        | clk=4058    write    b6 r5d8e  c0
clk=4067    write    b6 r5d8e  c3        | clk=4066    write    b6 r5d8e  c1
clk=4075    write    b6 r5d8e  c4        | clk=4074    write    b6 r5d8e  c2
clk=4083    write    b6 r5d8e  c5        | clk=4082    write    b6 r5d8e  c3
clk=4091    write    b6 r5d8e  c6        | clk=4090    write    b6 r5d8e  c4
clk=4099    write    b6 r5d8e  c7        | clk=4098    write    b6 r5d8e  c5
clk=4129    read     b5 r0     c20       | clk=4106    write    b6 r5d8e  c6
clk=4137    read     b5 r0     c21       | clk=4114    write    b6 r5d8e  c7
clk=4138    precharge b6 r3132  c0       | clk=4144    read     b5 r0     c20
clk=4145    read     b5 r0     c22       | clk=4152    read     b5 r0     c21
clk=4153    read     b5 r0     c23       | clk=4153    precharge b6 r3132  c0
clk=4158    activate b6 r3132  c0        | clk=4160    refresh_bank b7 r-1    c-1
clk=4161    read     b5 r0     c24       | clk=4161    read     b5 r0     c22
clk=4164    precharge b0 r-1    c-1      | clk=4169    read     b5 r0     c23
clk=4168    precharge b1 r-1    c-1      | clk=4173    activate b6 r3132  c0
clk=4172    precharge b2 r-1    c-1      | clk=4177    read     b5 r0     c24
clk=4176    precharge b3 r-1    c-1      | clk=4185    read     b5 r0     c25
clk=4180    precharge b4 r-1    c-1      | clk=4193    read     b6 r3132  c0
clk=4184    precharge b5 r-1    c-1      | clk=4201    read     b5 r0     c26
```
