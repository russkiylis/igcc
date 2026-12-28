// SPDX-License-Identifier: GPL-3.0-or-later
// Exercise the actual prefix filter without a compiler build or Qt installation.
#include <cassert>
#include <cstring>
#include <string>
using uchar = unsigned char;
using std::size_t;

static bool igcc_inside_header;
static size_t igcc_cut;
static const uchar *igcc_prefix;
#include "header.inc"

int main ()
{
  using std::string;
  const string tail = ".qml\n#include <QtQml/qqmlprivate.h>\n";
  const string prefix = "// /qt-project.org/imports/QtQuick/Controls/Basic/";
  for (const string name : {"A", "Button", "V2_A2", "Bar.Item", "One-More"})
    {
      const string pre = prefix + name + tail;
      const string src = pre + "#include <QtCore/qobject.h>\n";
      igcc_prefix = reinterpret_cast<const uchar *> (src.data ());
      igcc_cut = pre.size ();
      assert (igcc_qml_parent ());
      assert (igcc_qml_header (src.data (), src.size ()) == pre.size ());
      for (size_t n = 0; n < pre.size (); n++)
        assert (!igcc_qml_header (src.data (), n));
      igcc_cut++;
      assert (!igcc_qml_parent ());
      igcc_cut--;
      igcc_inside_header = true;
      assert (!igcc_qml_parent ());
      igcc_inside_header = false;
    }
  for (const string invalid : {"", "trailing/", "X\\", "A\n#error", "A\r", "A?", "x*",
                               "A\tB", "x ", "x\n", "X\"Y", "X\n\n// A"})
    {
      const auto src = prefix + invalid + tail;
      assert (!igcc_qml_header (src.data (), src.size ()));
    }
  const string before = prefix + "Valid";
  for (size_t i = 0; i < tail.size (); ++i)
    {
      string bad = before + tail;
      bad[before.size () + i] = '\0';
      assert (!igcc_qml_header (bad.data (), bad.size ()));
    }
  const string huge = prefix + string (1024, 'x') + tail;
  assert (!igcc_qml_header (huge.data (), huge.size ()));
}
