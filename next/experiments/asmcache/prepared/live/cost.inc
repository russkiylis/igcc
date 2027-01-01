// SPDX-License-Identifier: GPL-3.0-or-later
// The successful nested worker inherits all counters accumulated before fork.
using IgccNs = unsigned long long;
static char igcc_metrics_name[4096];
static IgccNs igcc_started, igcc_front, igcc_begin, igcc_end, igcc_header, igcc_body;
static IgccNs igcc_state, igcc_boundary, igcc_at_cut, igcc_bytes;

static IgccNs igcc_clock() {
    struct timespec value;
    check(!clock_gettime(CLOCK_MONOTONIC, &value), "timer");
    return static_cast<IgccNs>(value.tv_sec) * 1000000000ull + value.tv_nsec;
}

struct IgccCost {
    IgccNs &total;
    IgccNs start;
    explicit IgccCost(IgccNs &value) : total(value), start(igcc_clock()) {}
    ~IgccCost() { total += igcc_clock() - start; }
};

static void igcc_measurements() {
    const IgccNs elapsed = igcc_clock() - igcc_started;
    FILE *out = fopen(igcc_metrics_name, "wx");
    check(out && fprintf(out, "%u %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu\n",
                         index_, elapsed, igcc_front, igcc_begin, igcc_end, igcc_header,
                         igcc_body, igcc_state, igcc_boundary, igcc_at_cut, igcc_bytes) > 0
          && !ferror(out) && !fclose(out), "metrics");
}
