#!/usr/bin/env python3
"""Produce a self-contained, read-only snapshot from the public view."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import tempfile

if __package__:
    from . import server
else:
    import server


def html(state, changes):
    here = server.HERE
    template = (here / "index.html").read_text(encoding="utf-8")
    script = (here / "app.js").read_text(encoding="utf-8")
    style = (here / "style.css").read_text(encoding="utf-8")
    logo = base64.b64encode((here / "logo.svg").read_bytes()).decode()
    public = json.dumps({"state": state, "changes": changes}, ensure_ascii=False, allow_nan=False,
                        separators=(",", ":"))
    public = public.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    policy = ("default-src 'none'; img-src data:; style-src 'unsafe-inline'; "
              f"script-src 'sha256-{digest}'; connect-src 'none'; base-uri 'none'; form-action 'none'")
    embed = ('<script id="archive" type="application/json">' + public + '</script>\n'
             '<script>' + script + '</script>\n')
    page = template.replace('<script src="/app.js" defer></script>', '')
    page = page.replace('<meta name="theme-color"', '<meta http-equiv="Content-Security-Policy" content="' +
                        policy + '">\n<meta name="theme-color"')
    page = page.replace('/logo.svg', "data:image/svg+xml;base64," + logo)
    page = page.replace('<link rel="stylesheet" href="/style.css">', '<style>' + style + '</style>')
    page = page.replace('СЕЙЧАС В РАБОТЕ', 'АРХИВ СЕАНСА').replace('Монитор сборки', 'Снимок сборки')
    if 'src="/' in page or 'href="/' in page or "</script" in script.lower() or "</body>" not in page:
        raise ValueError("Unexpected external resource or template change")
    return page.replace("</body>", embed + "</body>")


def save(destination):
    public = server.change_data.read_public(server.HERE, server.contents)
    if not public["rows"]:
        raise ValueError("Missing change history")
    payload = html(server.state(), public)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False, dir=destination.parent) as f:
        f.write(payload)
    os.replace(f.name, destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, nargs="?",
                        default=server.HERE.parents[1] / "dist/igcc-monitor.html")
    path = parser.parse_args().destination
    save(path)
    print(path.name, path.stat().st_size, "bytes")
