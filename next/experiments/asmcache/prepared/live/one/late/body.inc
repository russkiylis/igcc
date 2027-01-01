// SPDX-License-Identifier: GPL-3.0-or-later
// Finish the entire backend trial. The original splice prototype stopped at
// the last change and left the rest of the translation unit unobserved.
static bool capture_ready;

static void checkpoint() {
    check(!started && !probe && !ferror(early) && !fclose(early) && !fflush(stderr),
          "late semantic observations");
    pause_before_expansion();
    events = open_file(edited ? "delta" : "offsets", "wx");
    if (edited) {
        request();
    } else {
        check(fprintf(events, "C %d %d %d %d %d %d\n", int(LT_EXPR), int(LE_EXPR), int(GT_EXPR),
                      int(GE_EXPR), int(EQ_EXPR), int(NE_EXPR)) > 0, "late codes");
    }
    capture_ready = true;
}

static void visit(unsigned number) {
    check(capture_ready && number == ++index_, "late order");
    affected = false;
    entry = ftell(asm_out_file);
    check(entry >= 0, "late entry");
    // Scan callers as well as the function declaring the original expression.
    // An inlined use in a different owner invalidates this site.
    basic_block bb;
    FOR_EACH_BB_FN(bb, cfun)
        for (auto it = gsi_start_bb(bb); !gsi_end_p(it); gsi_next(&it))
            inspect_statement(gsi_stmt(it));
}

static void finish_body() {
    if (!affected) return;
    const long stop = ftell(asm_out_file);
    check(entry >= 0 && stop > entry && fprintf(events, "F %u %ld %ld\n", index_, entry, stop) > 0,
          "late body");
}

static void done(void *, void *) {
    check(started && index_ && capture_ready && !probe && (!edited || !remaining),
          "late unfinished request");
    if (!edited) {
        FILE *claims = open_file("claims", "wx");
        for (unsigned i = 0; i < total; ++i) {
            const auto &n = nodes[i];
            check(fprintf(claims, "%u %d %d %u %u %u\n", n.key.uid, n.key.line, n.key.column,
                          n.emitted, unsigned(foreign_owner[i]), unsigned(derived_body[i])) > 0,
                  "late claim");
        }
        check(fprintf(claims, "E %u\n", total) > 0 && !ferror(claims) && !fclose(claims),
              "late claim close");
    }
    check(fprintf(events, "E %u\n", index_) > 0 && !ferror(events) && !fclose(events),
          "late positions close");
}

static char location[4096];

static bool attach(const char *name, const char *path, bool is_probe) {
    if (!path || path[0] != '/') return false;
    int n = snprintf(location, sizeof(location), "%s", path);
    if (n <= 0 || n >= int(sizeof(location))) return false;
    probe = is_probe;
    if (!probe) {
        if (n <= 7 || strcmp(location+n-7, "/events")) return false;
        location[n-7] = '\0';
    }
    folder = location;
    if (probe) request();
    early = open_file(probe ? "result" : "facts", "wx");
    register_callback(name, PLUGIN_PRE_GENERICIZE, parse, nullptr);
    register_callback(name, PLUGIN_FINISH_UNIT, done, nullptr);
    return true;
}
