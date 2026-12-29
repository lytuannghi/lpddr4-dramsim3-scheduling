/* Random updates of an open-addressing hash table (linear probing) with
 * 16-byte slots {key, count}. Each operation draws a key from a key space of
 * half the table size and increments its count, inserting the key when it is
 * absent: one random read-modify-write per operation, so most lines become
 * dirty and the run makes DRAM writes as well as reads.
 *
 * usage: hashtable [log2_slots] [ops] [seed]
 *   log2_slots  table of 2^log2_slots slots (default 21: 2M x 16 B = 32 MiB)
 *   ops         updates (default 1M)
 *   seed        PRNG seed (default 1)
 * Checked at the end: the counts add up to ops and every key is findable. */
#include <string.h>

#include "bench.h"

struct slot {
    uint64_t key;       /* 0: empty; keys are 1..keyspace */
    uint64_t count;
};

static size_t find(const struct slot *t, size_t mask, int lg, uint64_t key)
{
    size_t h = (key * 0x9E3779B97F4A7C15ull) >> (64 - lg);

    while (t[h].key != 0 && t[h].key != key)
        h = (h + 1) & mask;
    return h;
}

int main(int argc, char **argv)
{
    int lg = (int)arg_long(argc, argv, 1, 21, 4);
    long ops = arg_long(argc, argv, 2, 1L << 20, 1);
    long seed = arg_long(argc, argv, 3, 1, 0);
    size_t nslots, mask, i;
    uint64_t keyspace, inserted = 0, used = 0, total = 0, check = 0;
    uint64_t missing = 0;
    struct slot *t;
    long op;
    int ok;

    if (lg > 40) {
        fprintf(stderr, "log2_slots too large\n");
        return 2;
    }
    nslots = (size_t)1 << lg;
    mask = nslots - 1;
    keyspace = nslots / 2;          /* load factor stays <= 0.5 */
    t = alloc64(nslots * sizeof(*t));
    memset(t, 0, nslots * sizeof(*t));

    rng_seed(seed);
    for (op = 0; op < ops; op++) {
        uint64_t key = 1 + rng_below(keyspace);
        size_t h = find(t, mask, lg, key);

        if (t[h].key == 0) {
            t[h].key = key;
            inserted++;
        }
        t[h].count++;
    }

    for (i = 0; i < nslots; i++) {
        if (t[i].key == 0)
            continue;
        used++;
        total += t[i].count;
        check += t[i].key * t[i].count;
        if (t[find(t, mask, lg, t[i].key)].key != t[i].key)
            missing++;
    }
    ok = (total == (uint64_t)ops && used == inserted && missing == 0);
    printf("hashtable slots=%zu ops=%ld seed=%ld bytes=%zu keys=%lu "
           "check=%lu %s\n", nslots, ops, seed, nslots * sizeof(*t),
           (unsigned long)used, (unsigned long)check, ok ? "OK" : "FAIL");
    return !ok;
}
