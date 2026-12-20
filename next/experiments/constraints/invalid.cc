// SPDX-License-Identifier: GPL-3.0-or-later
template<class Unused, class T> concept Ready =
    requires(T t) { t.ready(); } && (sizeof(T) > 0);
template<class T> requires Ready<int, T>
int accept(T) { return 1; }
struct Incomplete;
int x = accept(0);
static_assert(Ready<void, Incomplete>);
