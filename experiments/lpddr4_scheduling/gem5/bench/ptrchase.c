/* Pointer chase through a random cyclic linked list: one node per 64-byte
 * line, linked in the order of one random cycle over all nodes (Sattolo's
 * algorithm), so every hop is a dependent load of an unpredictable line:
 * latency-bound, one outstanding miss at a time.
 *
 * usage: ptrchase [nodes] [hops] [seed]
 *   nodes  list length (default 256K nodes x 64 B = 16 MiB)
 *   hops   hops timed after the setup (default 4M)
 *   seed   PRNG seed (default 1)
 * The setup is checked: the list is one cycle through all nodes. */
#include "bench.h"

struct node {
    struct node *next;
    uint64_t id;
    uint64_t pad[6];
};

int main(int argc, char **argv)
{
    long n = arg_long(argc, argv, 1, 1L << 18, 2);
    long hops = arg_long(argc, argv, 2, 1L << 22, 1);
    long seed = arg_long(argc, argv, 3, 1, 0);
    struct node *nodes = alloc64(n * sizeof(*nodes));
    uint32_t *perm = malloc(n * sizeof(*perm));
    struct node *p;
    uint64_t sum = 0;
    long i, len;
    int ok;

    if (!perm || n > 0xffffffffL) {
        fprintf(stderr, "bad size\n");
        return 2;
    }
    for (i = 0; i < n; i++)
        perm[i] = i;
    rng_seed(seed);
    for (i = n - 1; i > 0; i--) {           /* Sattolo: j < i, not <= i */
        long j = rng_below(i);
        uint32_t t = perm[i];
        perm[i] = perm[j];
        perm[j] = t;
    }
    for (i = 0; i < n; i++) {
        nodes[i].next = &nodes[perm[i]];
        nodes[i].id = i;
    }
    free(perm);

    /* check: starting from node 0 the list returns there after n hops */
    p = nodes[0].next;
    for (len = 1; p != &nodes[0] && len <= n; len++)
        p = p->next;
    ok = (len == n);

    p = &nodes[0];
    for (i = 0; i < hops; i++) {
        p = p->next;
        sum += p->id;
    }
    printf("ptrchase nodes=%ld hops=%ld seed=%ld bytes=%ld cycle=%ld "
           "end=%lu sum=%lu %s\n", n, hops, seed, n * (long)sizeof(*nodes),
           len, (unsigned long)p->id, (unsigned long)sum, ok ? "OK" : "FAIL");
    return !ok;
}
