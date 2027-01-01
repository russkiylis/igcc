# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional C++20 operator!= rewrite. The original checkpoint generator stays byte-identical."""
from late_source import HERE, change


def extend(raw):
    text = raw.decode()
    head = '#include "gimple-iterator.h"'
    text = change(text, head, head+'''
#include "gimple-ssa.h"
#include "tree-ssa-operands.h"
#include "tree-phinodes.h"
#include "ssa-iterators.h"''')
    # Move the plain request data in front of the new callbacks. Reuse the
    # existing record framing, count cap and end-of-file validation.
    start, end = text.index("struct Edit {"), text.index("void request() {")
    shared = text[start:end]
    text = text[:start]+text[end:]
    marker = 'tree inspect(tree *tp,int *walk,void *) {'
    text = change(text, marker, shared+(HERE/"bool.inc").read_text()+"\n"+marker)
    marker = '    if (code!=RETURN_EXPR && !comparable(code)) return NULL_TREE;'
    text = change(text, marker, '    if (code==IF_STMT) bool_call::observe(t);\n'+marker)
    marker = '        } else check(e.next && e.next!=e.previous && !e.old_code && !e.new_code,"record value");'
    text = change(text, marker, '''        } else if (e.previous == e.next) {
            check(e.old_code == -1 && e.new_code == -2, "boolean inversion");
'''+marker)
    marker = '    const bool assign=is_gimple_assign(s);'
    text = change(text, marker, '    if (gimple_code(s)==GIMPLE_COND) bool_call::lower(s,p,owner);\n'+marker)
    return text.encode()
