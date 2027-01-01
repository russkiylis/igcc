// SPDX-License-Identifier: GPL-3.0-or-later
// Private x86-64 experiment. Included inside the plugin's anonymous namespace.
// Little-endian u32 pairs: magic/count then function number and action.
#if __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error "The retention table only supports little-endian machines"
#endif
struct IgccSelection {
    unsigned number;
    unsigned action; // 0 skip, 1 compile, 2 compile with inherited .text
};
static_assert(sizeof(unsigned) == 4 && sizeof(IgccSelection) == 8);
std::vector<IgccSelection> igcc_selection;

static bool igcc_read_plan(const char *event_path, unsigned prefix) {
    char path[4096];
    const int len = snprintf(path, sizeof(path), "%s.plan", event_path);
    if (len < 0 || len >= (int)sizeof(path)) return false;
    FILE *input = fopen(path, "rb");
    if (!input) return false;

    unsigned header[2]{};
    bool ok = fread(header, sizeof(header), 1, input) == 1
              && header[0] == 0x31504749u && header[1] <= 262144u
              && prefix && prefix < header[1];
    std::vector<IgccSelection> rows;
    if (ok) {
        rows.resize(header[1]);
        ok = fread(rows.data(), sizeof(IgccSelection), rows.size(), input) == rows.size()
             && fgetc(input) == EOF && !ferror(input);
    }
    if (fclose(input) != 0 || !ok || rows[prefix].action) return false;
    bool retained = false;
    unsigned previous = 1;
    unsigned index = 0;
    for (const auto &row : rows) {
        if (row.number == ~0u || row.action > 2 || (row.action == 2 && previous)) return false;
        if (++index > prefix && row.action) retained = true;
        previous = row.action;
    }
    if (!retained) return false;
    igcc_selection.swap(rows);
    return true;
}
