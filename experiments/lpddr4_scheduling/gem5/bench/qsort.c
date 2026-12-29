/* Quicksort of random 32-bit ints: median-of-three pivot, Hoare partition,
 * insertion sort below 16 elements, explicit stack (the larger part is pushed,
 * the smaller one sorted next). Mostly sequential scans that shrink into the
 * caches as the partitions get small.
 *
 * usage: qsort [n] [seed]
 *   n     elements (default 512K: 2 MiB)
 *   seed  PRNG seed (default 1)
 * Checked at the end: the array is sorted and holds the same multiset sum. */
#include "bench.h"

static void insertion(int32_t *a, long lo, long hi)
{
    for (long i = lo + 1; i <= hi; i++) {
        int32_t v = a[i];
        long j = i - 1;

        while (j >= lo && a[j] > v) {
            a[j + 1] = a[j];
            j--;
        }
        a[j + 1] = v;
    }
}

static inline void swap(int32_t *a, long i, long j)
{
    int32_t t = a[i];

    a[i] = a[j];
    a[j] = t;
}

static void quicksort(int32_t *a, long n)
{
    long stack[2 * 64], sp = 0, lo = 0, hi = n - 1;

    for (;;) {
        while (hi - lo >= 16) {
            long mid = lo + (hi - lo) / 2, i = lo, j = hi;
            int32_t pivot;

            if (a[mid] < a[lo])
                swap(a, mid, lo);
            if (a[hi] < a[lo])
                swap(a, hi, lo);
            if (a[hi] < a[mid])
                swap(a, hi, mid);
            pivot = a[mid];
            for (;;) {                  /* Hoare partition */
                while (a[i] < pivot)
                    i++;
                while (a[j] > pivot)
                    j--;
                if (i >= j)
                    break;
                swap(a, i, j);
                i++;
                j--;
            }
            /* [lo, j] and [j + 1, hi]: push the larger, continue the other */
            if (j - lo > hi - j - 1) {
                stack[sp++] = lo;
                stack[sp++] = j;
                lo = j + 1;
            } else {
                stack[sp++] = j + 1;
                stack[sp++] = hi;
                hi = j;
            }
        }
        insertion(a, lo, hi);
        if (sp == 0)
            break;
        hi = stack[--sp];
        lo = stack[--sp];
    }
}

int main(int argc, char **argv)
{
    long n = arg_long(argc, argv, 1, 1L << 19, 1);
    long seed = arg_long(argc, argv, 2, 1, 0);
    int32_t *a = alloc64(n * sizeof(*a));
    int64_t sum_in = 0, sum_out = 0;
    long i, unsorted = 0;

    rng_seed(seed);
    for (i = 0; i < n; i++) {
        a[i] = (int32_t)rng_next();
        sum_in += a[i];
    }
    quicksort(a, n);
    for (i = 0; i < n; i++) {
        sum_out += a[i];
        if (i > 0 && a[i - 1] > a[i])
            unsorted++;
    }
    printf("qsort n=%ld seed=%ld bytes=%ld min=%d median=%d max=%d "
           "sum=%lld %s\n", n, seed, n * (long)sizeof(*a), a[0], a[n / 2],
           a[n - 1], (long long)sum_out,
           unsorted == 0 && sum_in == sum_out ? "OK" : "FAIL");
    return !(unsorted == 0 && sum_in == sum_out);
}
