// SPDX-License-Identifier: GPL-3.0-or-later
template<class T> T member(T t) {
    return t.missing();
}
int broken() { return member(42); }
