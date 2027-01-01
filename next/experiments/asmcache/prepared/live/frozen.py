# SPDX-License-Identifier: GPL-3.0-or-later
"""Hold one validated snapshot. A sealed state may be audited separately."""
from dataclasses import dataclass, replace
from pathlib import Path

from prepare import digest, load, private, read, require
from snapshot import PARTS, Snapshot


@dataclass(frozen=True)
class Frozen:
    root: Path
    context: str
    original: bytes
    anchor: Snapshot
    manifest: bytes
    store: object = None

    @property
    def payload_bytes(self):
        return len(self.anchor.state) + len(self.anchor.assembly) + len(self.anchor.events)

    @classmethod
    def open(cls, root, prep, original, *, store=None):
        anchor = load(root, "A", prep.context, original, None)
        manifest = read(root/"A/manifest.json", 1 << 20)
        require(anchor.seal == prep.seal == digest(manifest), "unsealed A")
        # The validation helpers only iterate or index these sequences.
        immutable = replace(anchor, index=tuple(anchor.index), spans=tuple(anchor.spans))
        if store is not None:
            store.bind(root/"A/state.bin", immutable.state)
        return cls(root, prep.context, original, immutable, manifest, store)

    def check(self, root, prep, original):
        require(root == self.root and prep.context == self.context and original == self.original
                and prep.seal == self.anchor.seal, "different identity")
        private(root)
        path = root/"A"
        private(path)
        require({p.name for p in path.iterdir()} == {*PARTS, "manifest.json", "complete"},
                "snapshot files changed")
        blobs = (self.manifest, self.anchor.seal.encode()+b"\n", self.anchor.state,
                 self.anchor.assembly, self.anchor.events)
        for name, expected in zip(("manifest.json", "complete", *PARTS), blobs, strict=True):
            if name == "state.bin" and self.store is not None:
                self.store.verify(path/name)
                continue
            require(read(path/name, len(expected)+1) == expected, "snapshot bytes changed")
        return self.anchor
