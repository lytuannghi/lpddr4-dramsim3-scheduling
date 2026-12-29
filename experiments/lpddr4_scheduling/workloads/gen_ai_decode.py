#!/usr/bin/env python3
"""Synthetic DRAM trace of one LLM decode step (milestone M5, approved design).

usage: gen_ai_decode.py --out FILE [--seed S] [--layers L] [--batch B]
                        [--context T] [--model NAME] [--hidden H] ...

What one decode step reads and writes in DRAM, per decoder layer, for a batch
of B sequences that each have T tokens of context:

  weights  Wq (H x H), Wk and Wv (H x KV), Wo (H x H), MLP gate, up and down
           (3 x H x F), int8, read once per step (shared by the batch),
           stored contiguously one matrix after the other;
  KV cache K and V of every sequence: T x KV x 2 bytes (fp16) each, read once
           by the attention of that sequence; stored in blocks of 16 tokens
           (PagedAttention, Kwon et al., SOSP 2023) placed at random free
           slots of a KV pool, as a block allocator leaves them after a while;
  KV write K and V of the new token of every sequence (KV x 2 bytes each)
           are written into the current block of that sequence.

Two DMA engines work in parallel, one on the weights and one on the KV cache
(the KV writes first, then the reads), and share the memory in proportion to
their amount of data, so both finish a layer at the same time: the trace
interleaves the two streams in bursts of --dma-burst bytes, with a deficit
counter. Layers follow one another. Every request is at cycle 0: the decode
step is memory-bound, so the trace offers requests as fast as the memory
accepts them (saturating load).

Memory map (1 GiB target): weights from 0, KV pool from --kv-base for
--kv-pool bytes. All addresses are 64-byte aligned.

Defaults (approved): a model of about 1B parameters with H = 2048, KV = 256
(4 KV heads x 64, grouped-query attention), F = 5632, 2 layers, batch 8,
context 2048: 42.5 MiB of weights and 16 MiB of KV cache per layer, about
1.92 M requests in total, 27 % of them KV traffic.
--model tinyllama / qwen05 select the published shapes of TinyLlama-1.1B and
Qwen2.5-0.5B, and --full simulates the whole model: all its layers and the
lm_head read once after the last layer (milestone M8). Qwen2.5-0.5B int8
(about 494 MiB of weights) fits the 1 GiB target with its KV cache;
TinyLlama-1.1B (about 987 MiB) does not.
"""
import argparse
import json
import random
import sys

LINE = 64
MODELS = {
    # hidden, kv_dim (kv_heads x head_dim), mlp, layers in the model, vocabulary
    "default": (2048, 256, 5632, 22, 32000),
    # TinyLlama-1.1B (config.json of TinyLlama/TinyLlama-1.1B-Chat-v1.0):
    # hidden 2048, 32 heads, 4 KV heads, head 64, MLP 5632, 22 layers, vocab 32000
    "tinyllama": (2048, 256, 5632, 22, 32000),
    # Qwen2.5-0.5B (config.json of Qwen/Qwen2.5-0.5B): hidden 896, 14 heads,
    # 2 KV heads, head 64, MLP 4864, 24 layers, vocab 151936, tied embeddings
    "qwen05": (896, 128, 4864, 24, 151936),
}


def lines(base, nbytes):
    for off in range(0, nbytes, LINE):
        yield base + off


def interleave(a, b, size_a, size_b, burst_lines):
    """Merge two request streams in bursts so that both end together."""
    a, b = iter(a), iter(b)
    done_a = done_b = False
    sent_a = sent_b = 0
    while not (done_a and done_b):
        # pick the stream that is behind its share of the total
        pick_a = not done_a and (done_b or sent_a * size_b <= sent_b * size_a)
        src = a if pick_a else b
        for _ in range(burst_lines):
            try:
                item = next(src)
            except StopIteration:
                if pick_a:
                    done_a = True
                else:
                    done_b = True
                break
            if pick_a:
                sent_a += 1
            else:
                sent_b += 1
            yield item


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--model", choices=sorted(MODELS), default="default")
    ap.add_argument("--layers", type=int, default=2, help="decoder layers simulated")
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--context", type=int, default=2048, help="tokens already in the KV cache")
    ap.add_argument("--block-tokens", type=int, default=16)
    ap.add_argument("--weight-bytes", type=int, default=1, help="1 = int8")
    ap.add_argument("--kv-bytes", type=int, default=2, help="2 = fp16")
    ap.add_argument("--kv-layout", choices=["paged", "contiguous"], default="paged",
                    help="paged: blocks at random pool slots; contiguous: one region per sequence")
    ap.add_argument("--kv-base", type=int, default=256 << 20)
    ap.add_argument("--kv-pool", type=int, default=512 << 20)
    ap.add_argument("--dma-burst", type=int, default=2048, help="bytes per DMA burst")
    ap.add_argument("--full", action="store_true",
                    help="whole model: every layer of --model plus the lm_head "
                         "(vocab x hidden) read after the last layer; the KV pool "
                         "starts after the weights")
    ap.add_argument("--stats", action="store_true", help="print a JSON summary on stderr")
    args = ap.parse_args()

    H, KV, F, model_layers, vocab = MODELS[args.model]
    lm_head = 0
    if args.full:
        args.layers = model_layers
        lm_head = vocab * H * args.weight_bytes
    rnd = random.Random(args.seed)
    wb, kb = args.weight_bytes, args.kv_bytes
    mats = [("Wq", H * H), ("Wk", H * KV), ("Wv", H * KV), ("Wo", H * H),
            ("Wgate", H * F), ("Wup", H * F), ("Wdown", F * H)]
    layer_w = sum(n for _, n in mats) * wb
    layer_w = (layer_w + 4095) // 4096 * 4096
    lm_base = args.layers * layer_w
    if args.full:
        # KV pool right after the weights (1 MiB aligned), up to 1 GiB
        args.kv_base = (lm_base + lm_head + (1 << 20) - 1) >> 20 << 20
        args.kv_pool = (1 << 30) - args.kv_base
    if lm_base + lm_head > args.kv_base:
        sys.exit("weights do not fit below --kv-base")

    tok_bytes = KV * kb                       # one token of K (or V) of one layer
    blk_bytes = tok_bytes * args.block_tokens
    nblocks_ctx = (args.context + args.block_tokens - 1) // args.block_tokens
    # blocks per (layer, sequence, K/V): the context plus the block of the new
    # token when the context is a multiple of the block size
    nblk = (args.context + 1 + args.block_tokens - 1) // args.block_tokens
    slots = args.kv_pool // blk_bytes
    need = args.layers * args.batch * 2 * nblk
    if need > slots:
        sys.exit("KV pool too small: %d blocks needed, %d slots" % (need, slots))
    if args.kv_layout == "paged":
        chosen = rnd.sample(range(slots), need)
    else:
        chosen = list(range(need))
    it = iter(chosen)
    table = {}
    for l in range(args.layers):
        for s in range(args.batch):
            for kvk in (0, 1):
                table[l, s, kvk] = [args.kv_base + next(it) * blk_bytes for _ in range(nblk)]

    burst = max(1, args.dma_burst // LINE)
    n_r = n_w = 0
    out = open(args.out, "w")
    for l in range(args.layers):
        wbase = l * layer_w

        def weights():
            for addr in lines(wbase, sum(n for _, n in mats) * wb):
                yield addr, "READ"

        def kv():
            # append K and V of the new token (position = context)
            pos = args.context
            for s in range(args.batch):
                for kvk in (0, 1):
                    blk = table[l, s, kvk][pos // args.block_tokens]
                    off = (pos % args.block_tokens) * tok_bytes
                    for addr in lines(blk + off, tok_bytes):
                        yield addr, "WRITE"
            # attention: read K then V of every sequence, block by block
            for s in range(args.batch):
                for kvk in (0, 1):
                    left = args.context * tok_bytes
                    for blk in table[l, s, kvk][:nblocks_ctx]:
                        n = min(blk_bytes, left)
                        for addr in lines(blk, n):
                            yield addr, "READ"
                        left -= n
        size_w = sum(n for _, n in mats) * wb
        size_kv = args.batch * 2 * (args.context + 1) * tok_bytes
        for addr, op in interleave(weights(), kv(), size_w, size_kv, burst):
            out.write("0x%X %s 0\n" % (addr, op))
            if op == "READ":
                n_r += 1
            else:
                n_w += 1
    # lm_head: logits of every sequence of the batch, the matrix read once
    for addr in lines(lm_base, lm_head):
        out.write("0x%X READ 0\n" % addr)
        n_r += 1
    out.close()
    if args.stats:
        print(json.dumps({
            "model": args.model, "hidden": H, "kv_dim": KV, "mlp": F,
            "layers": args.layers, "batch": args.batch, "context": args.context,
            "weights_per_layer_mib": layer_w / 2**20,
            "kv_read_per_layer_mib": args.batch * 2 * args.context * tok_bytes / 2**20,
            "requests": n_r + n_w, "reads": n_r, "writes": n_w,
            "lm_head_mib": lm_head / 2**20, "kv_base_mib": args.kv_base / 2**20,
            "kv_share_pct": 100.0 * (n_r + n_w - (args.layers * size_w + lm_head) // LINE) / (n_r + n_w),
        }, indent=1), file=sys.stderr)


if __name__ == "__main__":
    main()
