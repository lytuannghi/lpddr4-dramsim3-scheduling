// sort_array: sort a large array of random 64-bit keys with std::sort
// (libstdc++ introsort), the "sort of a large array" workload of M8.
//
//   sort_array [log2_elements=25] [seed=1] [sort=1]
//
// sort=0 skips the sort; it is used only to count the instructions of the
// initialisation (see capture.sh calibration).
//
// Phases: allocate and fill the array with splitmix64 keys (initialisation,
// skipped by the capture), std::sort (the traced part), then a check that the
// array is sorted and a checksum, so the compiler cannot drop the work.
// Single-threaded. Build: g++ -std=c++11 -O2 -o sort_array sort_array.cc

#include <algorithm>
#include <cinttypes>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>

static uint64_t SplitMix64(uint64_t *state) {
    uint64_t z = (*state += 0x9E3779B97F4A7C15ULL);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
    return z ^ (z >> 31);
}

int main(int argc, char **argv) {
    int log2n = argc > 1 ? atoi(argv[1]) : 25;
    uint64_t seed = argc > 2 ? strtoull(argv[2], NULL, 10) : 1;
    bool do_sort = argc > 3 ? atoi(argv[3]) != 0 : true;
    if (log2n < 10 || log2n > 30) {
        fprintf(stderr, "log2_elements must be in 10..30\n");
        return 2;
    }
    size_t n = (size_t)1 << log2n;
    std::vector<uint64_t> a(n);
    uint64_t state = seed;
    for (size_t i = 0; i < n; ++i) a[i] = SplitMix64(&state);

    if (do_sort) std::sort(a.begin(), a.end());

    uint64_t sum = 0;
    for (size_t i = 0; i < n; ++i) {
        if (do_sort && i > 0 && a[i - 1] > a[i]) {
            fprintf(stderr, "not sorted at %zu\n", i);
            return 1;
        }
        sum += a[i] * (i + 1);
    }
    printf("sorted %zu keys (%.0f MiB), checksum %016" PRIx64 "\n", n,
           n * 8.0 / (1 << 20), sum);
    return 0;
}
