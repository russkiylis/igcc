# SPDX-License-Identifier: GPL-3.0-or-later
"""Link the existing guarded source observations to the complete selective replay protocol."""
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPLICE = HERE.parents[4]/"splice"
PINS = {
    "splice.cc": "8d32446775def8645cc7e792b357cadb79d8eb812f1200377ba226787889a37f",
    "pause.inc": "a5483843b57a573ba10af8f2decba4894363f31e38cd3ae23ba398c77d65045f",
    "semantic.py": "9f3616affb7d612ba03e61a4d86aa9628cd71a710dd63489cfbe90bfadd185e7",
    "tokens.py": "864c92351d3ceed67edbb4709644bb0ce244aed507520410f7000fa6cc748fd2",
}


def pinned(name):
    raw = (SPLICE/name).read_bytes()
    if sha256(raw).hexdigest() != PINS[name]:
        raise ValueError("different splice probe")
    return raw.decode()


def change(text, old, new):
    if text.count(old) != 1:
        raise ValueError("changed template")
    return text.replace(old, new)


def edits():
    full = pinned("splice.cc")
    core = full[full.index('#include "pause.inc"'):full.index("void begin() {")]
    core = change(core, '#include "pause.inc"', pinned("pause.inc"))
    point = "    observing=static_cast<tree>(arg);"
    core = change(core, point, point+"""
    // A previous use may already contain the old result or a complete body.
    if (!observing || TREE_CODE(observing) != FUNCTION_DECL ||
        DECL_DECLARED_CONSTEXPR_P(observing) || DECL_IMMEDIATE_FUNCTION_P(observing) ||
        DECL_DISREGARD_INLINE_LIMITS(observing) ||
        lookup_attribute("always_inline", DECL_ATTRIBUTES(observing))) return;""")
    point = "Node nodes[Max];"
    core = change(core, point, point+"\nbool foreign_owner[Max], derived_body[Max];")
    point = "    const auto owner=DECL_UID(current_function_decl);"
    core = change(core, point, point+"""
    if (!edited) {
        for (unsigned i = 0; i < total; ++i) {
            const Key &key = nodes[i].key;
            if (key.line != p.line || key.column != p.column) continue;
            if (key.uid != owner) foreign_owner[i] = true;
            else {
                cgraph_node *node = cgraph_node::get(current_function_decl);
                if (!node || node->clones || node->clone_of || node->former_clone_of ||
                    node->inlined_to || node->simd_clones || node->alias || node->thunk)
                    derived_body[i] = true;
            }
        }
    }""")
    return "namespace igcc_late {\n"+core+(HERE/"body.inc").read_text()+"\n}\n"


def generate(raw):
    text = raw.decode()
    point = '#include "tree.h"'
    text = change(text, point, point+'''
#include "cp/cp-tree.h"
#include "stringpool.h"
#include "attribs.h"
#include "gimple.h"
#include "gimple-iterator.h"''')
    text = change(text, '#include <cstdio>', '#include <cstdio>\n#include <sys/resource.h>')
    point = "void begin() {"
    text = change(text, point, edits()+"\n"+point)
    text = change(text, '        check(igcc_open_worker(fresh), "invalid worker");',
                  '''        igcc_late::checkpoint();
        check(igcc_open_worker(fresh) && fresh != igcc_late::edited, "invalid worker");''')
    point = "    FILE *capture = open_memstream(&data, &size);"
    text = change(text, point, "    igcc_late::visit(index_+1);\n"+point)
    point = "void end() {"
    text = change(text, point, point+"\n    igcc_late::finish_body();")
    point = "int plugin_init(plugin_name_args *info, plugin_gcc_version *v) {"
    text = change(text, point, point+'''
    if (info->argc == 1 && info->argv[0].key && !strcmp(info->argv[0].key, "probe"))
        return !(plugin_default_version_check(v, &gcc_version)
                 && igcc_late::attach(info->base_name, info->argv[0].value, true));''')
    marker = "    register_callback(info->base_name, PLUGIN_OVERRIDE_GATE, gate, nullptr);"
    text = change(text, marker, "    if (!igcc_late::attach(info->base_name, igcc_events_name, false)) return 1;\n"+marker)
    return text.encode()
