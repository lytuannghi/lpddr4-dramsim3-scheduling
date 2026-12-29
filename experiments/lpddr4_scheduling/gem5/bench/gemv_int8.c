/* int8 matrix-vector product y = W x, as in the weight-streaming GEMV of LLM
 * decode: W (rows x cols int8) is read once per pass, sequentially, while x
 * (cols int8) stays in the L1. y is accumulated modulo 2^32 (uint32), so
 * any size or number of passes is well defined.
 *
 * usage: gemv_int8 [rows] [cols] [passes] [seed]
 *   rows, cols  matrix size (default 4096 x 4096: 16 MiB); cols % 8 == 0
 *   passes      products computed, accumulated into y (default 1)
 *   seed        seed of the fill generator (default 1)
 * Checked at the end: rows 0, rows/2 and rows-1 against a plain loop. */
#include "bench.h"

/* 8 int8 values per step of a 64-bit LCG (Knuth's MMIX constants), stored
 * as one 64-bit word (both hosts are little-endian): cheap to fill 16 MiB. */
static void fill(void *p, long n, uint64_t seed)
{
    uint64_t *q = p, s = seed * 0x9E3779B97F4A7C15ull + 1;

    for (long i = 0; i < n / 8; i++) {
        s = s * 6364136223846793005ull + 1442695040888963407ull;
        q[i] = s;
    }
}

static uint32_t dot(const int8_t *w, const int8_t *x, long cols)
{
    uint32_t acc = 0;

    for (long c = 0; c < cols; c += 8)
        acc += (uint32_t)(w[c] * x[c] + w[c + 1] * x[c + 1] +
                          w[c + 2] * x[c + 2] + w[c + 3] * x[c + 3] +
                          w[c + 4] * x[c + 4] + w[c + 5] * x[c + 5] +
                          w[c + 6] * x[c + 6] + w[c + 7] * x[c + 7]);
    return acc;
}

int main(int argc, char **argv)
{
    long rows = arg_long(argc, argv, 1, 4096, 1);
    long cols = arg_long(argc, argv, 2, 4096, 8);
    long passes = arg_long(argc, argv, 3, 1, 1);
    long seed = arg_long(argc, argv, 4, 1, 0);
    int8_t *w, *x;
    uint32_t *y;
    uint64_t checksum = 0;
    long r, p, errors = 0;
    long check_rows[3];

    if (cols % 8) {
        fprintf(stderr, "cols must be a multiple of 8\n");
        return 2;
    }
    w = alloc64(rows * cols);       /* 64-byte aligned, a multiple of 8 */
    x = alloc64(cols);
    y = alloc64(rows * sizeof(*y));
    fill(w, rows * cols, seed);
    fill(x, cols, seed + 1);
    for (r = 0; r < rows; r++)
        y[r] = 0;

    for (p = 0; p < passes; p++)
        for (r = 0; r < rows; r++)
            y[r] += dot(w + r * cols, x, cols);

    check_rows[0] = 0;
    check_rows[1] = rows / 2;
    check_rows[2] = rows - 1;
    for (int k = 0; k < 3; k++) {
        const int8_t *wr = w + check_rows[k] * cols;
        uint32_t ref = 0;

        for (long c = 0; c < cols; c++)
            ref += (uint32_t)(wr[c] * x[c]);
        if (y[check_rows[k]] != (uint32_t)(ref * (uint32_t)passes))
            errors++;
    }
    for (r = 0; r < rows; r++)
        checksum += (uint64_t)y[r] * (uint64_t)(r + 1);
    printf("gemv_int8 rows=%ld cols=%ld passes=%ld seed=%ld bytes=%ld "
           "checksum=%llu %s\n", rows, cols, passes, seed, rows * cols,
           (unsigned long long)checksum, errors ? "FAIL" : "OK");
    return errors != 0;
}
