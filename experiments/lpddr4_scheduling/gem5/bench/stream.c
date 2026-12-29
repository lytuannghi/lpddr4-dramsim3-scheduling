/* STREAM-like kernels (copy, scale, add, triad) on three double arrays,
 * after J. D. McCalpin's STREAM: sequential, bandwidth-bound, 2/3 reads.
 *
 * usage: stream [n] [ntimes]
 *   n       elements per array (default 1M: 3 x 8 MiB = 24 MiB)
 *   ntimes  passes over the four kernels (default 2)
 * The result is checked against the scalar recurrence, as STREAM does, on
 * one element of every 64-byte line (sum = sum of the checked elements). */
#include <math.h>

#include "bench.h"

int main(int argc, char **argv)
{
    long n = arg_long(argc, argv, 1, 1L << 20, 1);
    long ntimes = arg_long(argc, argv, 2, 2, 1);
    double *a = alloc64(n * sizeof(double));
    double *b = alloc64(n * sizeof(double));
    double *c = alloc64(n * sizeof(double));
    const double scalar = 3.0;
    double aj = 1.0, bj = 2.0, cj = 0.0, sum = 0.0;
    long i, k, errors = 0;

    for (i = 0; i < n; i++) {
        a[i] = 1.0;
        b[i] = 2.0;
        c[i] = 0.0;
    }
    for (k = 0; k < ntimes; k++) {
        for (i = 0; i < n; i++)
            c[i] = a[i];
        for (i = 0; i < n; i++)
            b[i] = scalar * c[i];
        for (i = 0; i < n; i++)
            c[i] = a[i] + b[i];
        for (i = 0; i < n; i++)
            a[i] = b[i] + scalar * c[i];
    }

    for (k = 0; k < ntimes; k++) {
        cj = aj;
        bj = scalar * cj;
        cj = aj + bj;
        aj = bj + scalar * cj;
    }
    for (i = 0; i < n; i += 8) {        /* one element per 64-byte line */
        if (fabs(a[i] - aj) > 1e-13 * aj || fabs(b[i] - bj) > 1e-13 * bj ||
            fabs(c[i] - cj) > 1e-13 * cj)
            errors++;
        sum += a[i] + b[i] + c[i];
    }
    printf("stream n=%ld ntimes=%ld bytes=%ld sum=%.6e errors=%ld %s\n",
           n, ntimes, 3 * n * (long)sizeof(double), sum, errors,
           errors ? "FAIL" : "OK");
    return errors != 0;
}
