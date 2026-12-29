# m12_dma: FCFS against FR-FCFS as the AI DMA interleave gets finer

AI trace of M6 (TinyLlama-1.1B sizes, 2 layers, batch 8, context 2 048), open-page, RoBaCo; only --dma-burst changes. Mean over seeds, paired difference with 95 % CI.

| DMA burst (B) | FR-FCFS (GB/s) | FCFS (GB/s) | FCFS - FR-FCFS (GB/s) | FCFS vs FR-FCFS | row hit FR-FCFS / FCFS (%) | ACT FR-FCFS / FCFS |
| --- | --- | --- | --- | --- | --- | --- |
| 2048 | 7.998 | 7.998 | +0.000 ± 0.000 | +0.0 ± 0.0 % | 97.7 / 97.7 | 42788 / 42788 |
| 512 | 7.909 | 7.909 | +0.000 ± 0.000 | +0.0 ± 0.0 % | 97.0 / 97.0 | 57189 / 57189 |
| 256 | 7.806 | 7.806 | -0.000 ± 0.001 | -0.0 ± 0.0 % | 96.1 / 96.1 | 73689 / 73680 |
| 128 | 7.804 | 7.498 | -0.306 ± 0.002 | -3.9 ± 0.0 % | 96.0 / 94.4 | 76102 / 106598 |
| 64 | 7.758 | 6.593 | -1.165 ± 0.012 | -15.0 ± 0.2 % | 95.5 / 90.9 | 85310 / 172584 |
