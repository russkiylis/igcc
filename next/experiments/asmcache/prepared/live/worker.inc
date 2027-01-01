// SPDX-License-Identifier: GPL-3.0-or-later
// Before the parser checkpoint, keep only paths. Never inherit stdio offsets
// across sibling requests. Child-specific files must be fresh on every run.
static pid_t igcc_parser_pid;
static char igcc_input_name[4096], igcc_events_name[4096], igcc_positions_name[4096];

static bool igcc_latch(const char *input, const char *output) {
    if (igcc_parser_pid || !input || !*input || !output || !*output) return false;
    int a = snprintf(igcc_input_name, sizeof(igcc_input_name), "%s", input);
    int b = snprintf(igcc_events_name, sizeof(igcc_events_name), "%s", output);
    int c = snprintf(igcc_positions_name, sizeof(igcc_positions_name), "%s.positions", output);
    if (a < 0 || b < 0 || c < 0 || a >= (int)sizeof(igcc_input_name)
        || b >= (int)sizeof(igcc_events_name) || c >= (int)sizeof(igcc_positions_name))
        return false;
    igcc_parser_pid = getpid();
    return true;
}

static bool igcc_open_worker(bool &fresh) {
    if (!igcc_parser_pid || igcc_parser_pid != getppid() || igcc_parser_pid == getpid()
        || state || events || positions || !igcc_selection.empty()
        || !igcc_read_plan(igcc_events_name, through))
        return false;
    char marker[4096];
    int n = snprintf(marker, sizeof(marker), "%s.first", igcc_events_name);
    if (n < 0 || n >= (int)sizeof(marker)) return false;
    FILE *request = fopen(marker, "rb");
    if (request) {
        bool ok = fgetc(request) == 'A' && fgetc(request) == EOF && !ferror(request);
        if (fclose(request) || !ok) return false;
        fresh = true;
    } else if (errno != ENOENT) {
        return false;
    }
    state = fopen(igcc_input_name, fresh ? "wbx" : "rb");
    if (!state) return false;
    events = fopen(igcc_events_name, "wx");
    positions = fopen(igcc_positions_name, "wx");
    return state && events && positions;
}
