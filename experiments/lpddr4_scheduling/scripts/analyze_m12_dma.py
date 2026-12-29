#!/usr/bin/env python3
"""FCFS against FR-FCFS on the AI trace as the DMA interleave gets finer (results/m12_dma).

usage: python3 scripts/analyze_m12_dma.py

The AI trace of M6 interleaves its two DMA streams (weights, KV) in 2 KiB bursts.
configs/matrices/m12_dma.json reruns it with bursts of 2048, 512, 256, 128 and 64 B,
open-page, RoBaCo, both schedulers, 3 seeds. Writes results/m12_dma/tables.md:
bandwidth, row hit and ACT count per point, and the paired FCFS - FR-FCFS difference
with its 95 % confidence interval (Student t, 2 degrees of freedom).
"""
import json
import os
import statistics

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, '..', 'results', 'm12_dma')
T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776}


def load():
    data = {}
    for name in os.listdir(os.path.join(RES, 'cases')):
        r = json.load(open(os.path.join(RES, 'cases', name)))
        m = r['metrics']
        if m.get('status') != 'OK':
            raise SystemExit('not OK: %s' % name)
        key = (int(r['tags']['dma_burst']), r['tags']['scheduler'])
        data.setdefault(key, {})[r['seed']] = m
    return data


def ci(xs):
    if len(xs) < 2:
        return statistics.mean(xs), float('nan')
    return statistics.mean(xs), T95[len(xs) - 1] * statistics.stdev(xs) / len(xs) ** 0.5


def main():
    data = load()
    bursts = sorted({b for b, _ in data}, reverse=True)
    md = ['# m12_dma: FCFS against FR-FCFS as the AI DMA interleave gets finer', '',
          'AI trace of M6 (TinyLlama-1.1B sizes, 2 layers, batch 8, context 2 048), open-page, RoBaCo; '
          'only --dma-burst changes. Mean over seeds, paired difference with 95 % CI.', '',
          '| DMA burst (B) | FR-FCFS (GB/s) | FCFS (GB/s) | FCFS - FR-FCFS (GB/s) | FCFS vs FR-FCFS | '
          'row hit FR-FCFS / FCFS (%) | ACT FR-FCFS / FCFS |',
          '| --- | --- | --- | --- | --- | --- | --- |']
    for b in bursts:
        fr, fc = data[(b, 'FRFCFS')], data[(b, 'FCFS')]
        seeds = sorted(set(fr) & set(fc))
        bw_fr = [fr[s]['bw_gbps'] for s in seeds]
        bw_fc = [fc[s]['bw_gbps'] for s in seeds]
        d, h = ci([y - x for x, y in zip(bw_fr, bw_fc)])
        rel, hr = ci([(y - x) / x * 100 for x, y in zip(bw_fr, bw_fc)])
        md.append('| %d | %.3f | %.3f | %+.3f ± %.3f | %+.1f ± %.1f %% | %.1f / %.1f | %.0f / %.0f |' % (
            b, statistics.mean(bw_fr), statistics.mean(bw_fc), d, h, rel, hr,
            statistics.mean(fr[s]['row_hit_pct'] for s in seeds),
            statistics.mean(fc[s]['row_hit_pct'] for s in seeds),
            statistics.mean(fr[s]['act_cmds'] for s in seeds),
            statistics.mean(fc[s]['act_cmds'] for s in seeds)))
    with open(os.path.join(RES, 'tables.md'), 'w') as f:
        f.write('\n'.join(md) + '\n')
    print('\n'.join(md))


if __name__ == '__main__':
    main()
