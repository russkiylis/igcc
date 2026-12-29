// SPDX-License-Identifier: GPL-3.0-or-later
// The parent keeps names only. Neither the file offsets nor buffering in
// the state and event streams may be shared across compiler requests.
const char *input_path, *events_path, *plan_path;

void open_request() {
    check(!state && !events && !index_ && !replay && !rollback && !changed,
          "not a new backend worker");
    FILE *request = fopen(plan_path, "rb");
    check(request, "missing selection");
    int mode = fgetc(request), c = fgetc(request);
    unsigned bound = 0, digits = 0;
    while (c >= '0' && c <= '9') {
        check(++digits <= 7 && (digits == 1 || bound), "invalid number");
        bound = 10 * bound + unsigned(c - '0');
        c = fgetc(request);
    }
    check(digits && c == '\n' && fgetc(request) == EOF && !ferror(request)
          && !fclose(request), "bad selection");
    check((mode == 'R' && !bound) || (mode == 'M' && bound && bound <= 1000000),
          "invalid source range");
    through = bound;
    allow_continue = rollback = replay = mode == 'M';
    state = fopen(input_path, replay ? "rb" : "wbx");
    events = fopen(events_path, "wx");
    check(state && events, "state open");
}
