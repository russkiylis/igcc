#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the installed tree from the pinned lab2 and single-file experiments.

Historical experiments stay runnable against their original sources. Fail if
an input changed instead of guessing where to insert the new routing policy.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LAUNCH = HERE.parent/"launch"
VERSION = "0.5.1~lab3"
PINS = {
    "entry.py": "0902742b851c1ddcffe7e4d92897506b3fe4d889e9ee5e4f1bdd2f56875eff04",
    "session.py": "4540ae06d384a8080ed9cb327554395f2f7fbe526013d1776518633e21fdd9d6",
    "package": "5098a943758de3e439e972d929480e2a53f99161e848f31b87d3858e6a9deb3c",
    "focus.py": "4ab003878b7389328d4d685b2578b9052e6cdc43009dfa20b0e0789ca13d8972",
}


def original(name):
    folder = HERE.parent/"experiments/focus" if name == "focus.py" else LAUNCH
    data = (folder/name).read_bytes()
    if sha256(data).hexdigest() != PINS[name]:
        raise ValueError("unexpected input " + name)
    return data.decode()


def change(data, old, new):
    if data.count(old) != 1:
        raise ValueError("ambiguous layout change " + repr(old))
    return data.replace(old, new)


def entry():
    text = original("entry.py")
    text = change(text, 'if sys.argv[1:2] == ["build"]:', 'if sys.argv[1:2] in (["build"], ["edit"]):')
    text = change(text, 'session.main(sys.argv[2:])', 'session.main(sys.argv[2:], edit=sys.argv[1] == "edit")')
    text = change(text, 'demo,build}', 'demo,build,edit}')
    return change(text, 'with shared parsing\n',
                  'with shared parsing\n  edit    keep parsers for groups and individual files until q or EOF\n')


def session():
    text = change(original("session.py"), '"0.5.1~lab2"', '"'+VERSION+'"')
    text = change(text, 'groups = len({t.group for t in tasks.values()})',
                  '''if not kept or not hasattr(index, "group_count"):
        index.group_count = len({t if t.mode == "single" else t.group for t in tasks.values()})
    groups = index.group_count''')
    text = change(text, 'def execute(opts, engine=HERE):',
                  'def execute(opts, engine=HERE, *, edit=False, output=None):')
    text = change(text, '        slots = Slots(root, opts.jobs, engine)\n        index = Index(folder, ENV, opts.minimum)',
                  '''        if edit:
            import editor
            report["mode"] = "edit"
            slots = editor.Slots(root, opts.jobs, engine)
            index = editor.Index(folder, ENV, opts.minimum, slots)
        else:
            slots = Slots(root, opts.jobs, engine)
            index = Index(folder, ENV, opts.minimum)''')
    marker = '                    report["steps"].append(result)'
    text = change(text, marker, marker + '''
                    if output is not None and opts.interactive:
                        # Preserve completed steps while the session is still alive.
                        # Only update the descriptor opened with O_EXCL.
                        output.save(report)''')
    text = change(text, 'def main(argv=None, engine=HERE):', 'def main(argv=None, engine=HERE, *, edit=False):')
    text = change(text, 'prog="igcc-lab build", description=__doc__',
                  '''prog="igcc-lab edit" if edit else "igcc-lab build",
                         description=("Press Enter after saving an edit. Use r to reset, q to quit."
                                      if edit else __doc__)''')
    text = change(text, '    cli.add_argument("--interactive",',
                  '    if not edit:\n        cli.add_argument("--interactive",')
    text = change(text, '    opts = cli.parse_args(argv)',
                  '    opts = cli.parse_args(argv)\n    if edit:\n        opts.interactive = True')
    return change(text, '''        report = execute(opts, engine)
        if output:
            json.dump(report, output, sort_keys=True, indent=2)
            output.write("\\n")''', '''        from record import Progress
        progress = Progress(output) if output else None
        report = execute(opts, engine, edit=edit, output=progress)
        if progress:
            progress.save(report)''')


def focus():
    # Reuse the checked split assembly and single-file transaction, without
    # the standalone entry point, version guard or repository lookup paths.
    template = original("focus.py")
    head = template[:template.index("# The command is also usable")]
    imports = template[template.index("import routes\n"):template.index("if session.VERSION")]
    impl = template[template.index("# An offset"):template.index("\ndef execute(opts):")]
    return head + imports + impl.rstrip() + "\n"


def render(dst):
    dst.mkdir(parents=True)
    for name, data in (("entry.py",entry()), ("session.py",session()), ("focus.py",focus())):
        compile(data, name, "exec")
        (dst/name).write_text(data)
    for name in ("routes.py", "workers.py", "environment.inc", "client.c", "igcc-lab"):
        shutil.copyfile(LAUNCH/name, dst/name)
    for name in ("editor.py", "planner.py", "record.py"):
        shutil.copyfile(HERE/name, dst/name)


def package(binary, dest):
    recipe = change(original("package"), "{session.py,workers.py,routes.py,entry.py,environment.inc}",
                    "{session.py,workers.py,routes.py,entry.py,environment.inc,editor.py,planner.py,record.py,focus.py}")
    recipe = change(recipe, "with the amd64 exp2 profile", "with the lab3 hot-function profile")
    dest.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest) as tmp:
        repo = Path(tmp)
        out = repo/"next/launch"
        render(out)
        for name in ("COPYING", "NOTICE.md", "next/experiments", "next/lab"):
            (repo/name).symlink_to(ROOT/name)
        shutil.copyfile(HERE/"README.md",out/"README.md")
        (out/"package").write_text(recipe)
        subprocess.run(["bash",out/"package",binary,dest],check=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("compiler",type=Path)
    cli.add_argument("dest",type=Path)
    opt = cli.parse_args()
    package(opt.compiler.resolve(strict=True), opt.dest.resolve())
