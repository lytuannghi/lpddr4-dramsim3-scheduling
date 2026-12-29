/* Shared helpers of the M10 benchmarks: a deterministic PRNG, argument
 * parsing and 64-byte aligned allocation. The programs are single-threaded,
 * take every size from the command line and print one result line that ends
 * in OK or FAIL (exit status 0 or 1), identical on every host. */
#ifndef BENCH_H
#define BENCH_H

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

/* splitmix64 (Steele, Lea, Flood 2014): one 64-bit state, full period. */
static uint64_t rng_state;

static inline void rng_seed(uint64_t seed) { rng_state = seed; }

static inline uint64_t rng_next(void)
{
    uint64_t z = (rng_state += 0x9E3779B97F4A7C15ull);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    return z ^ (z >> 31);
}

/* Uniform in [0, n): high half of a 64x64-bit product (one mulhu). */
static inline uint64_t rng_below(uint64_t n)
{
    return (uint64_t)(((unsigned __int128)rng_next() * n) >> 64);
}

/* argv[i] as a number >= min, or def when absent. */
static long arg_long(int argc, char **argv, int i, long def, long min)
{
    char *end;
    long v;

    if (argc <= i)
        return def;
    v = strtol(argv[i], &end, 0);
    if (*end != '\0' || end == argv[i] || v < min) {
        fprintf(stderr, "argument %d '%s': expected a number >= %ld\n",
                i, argv[i], min);
        exit(2);
    }
    return v;
}

static void *alloc64(size_t bytes)
{
    void *p = NULL;

    if (posix_memalign(&p, 64, bytes) != 0) {
        fprintf(stderr, "out of memory (%zu bytes)\n", bytes);
        exit(2);
    }
    return p;
}

#endif /* BENCH_H */
