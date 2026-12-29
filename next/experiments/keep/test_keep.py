#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from dataclasses import replace
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase,main
from unittest.mock import Mock,patch
import keep

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"debug"))
import stage


class Keep(TestCase):
    @classmethod
    def setUpClass(cls):
        temp=TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.engine=Path(temp.name).resolve()/"lib"
        stage.stage(cls.engine)
        sys.path.insert(0,str(cls.engine))
        cls.addClassCleanup(sys.path.remove,str(cls.engine))
        import editor,session
        cls.editor=editor
        cls.session=session

    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.path=self.root/"main.cpp"
        self.path.write_text('#include "tools.h"\nint main() {return 0;}\n')
        self.hot=self.editor.routes.Task(self.root,self.path,"main.cpp.o",
                                   self.editor.routes.TOOLCHAIN,("-g",),"single",b"",None)
        self.cold=replace(self.hot,path=self.root/"other.cpp",output="other.cpp.o")
        self.group=replace(self.hot,mode="nested",inner=b"#pragma once\n")
        self.Slots,self.Index=keep.extension(self.editor,self.path)

    def pool(self,n):
        lanes=self.Slots(self.root,n,self.engine,overlap=True)
        self.addCleanup(lanes.close)
        lanes.begin()
        return lanes

    def test_reservation(self):
        lanes=self.pool(2)
        with lanes.reserve(self.hot) as slot:
            self.assertIs(slot,lanes.saved)
            self.assertEqual(slot.index,2)
            self.assertEqual(slot.directory,self.root/"2")
            with lanes.reserve(self.hot) as extra:
                self.assertIsNone(extra)
            with lanes.reserve(self.cold) as ordinary:
                self.assertEqual(ordinary.reason,"initial build")
            with lanes.reserve(self.group) as sibling:
                self.assertIn(sibling,lanes.all)
                self.assertFalse(sibling.overlap)
        self.assertFalse(slot.busy)
        lanes.begin()
        with lanes.reserve(self.cold) as ordinary:
            self.assertIn(ordinary,lanes.all)
            self.assertTrue(ordinary.overlap)
            with lanes.reserve(self.hot) as kept:
                self.assertFalse(kept.overlap)

    def test_limit(self):
        slots=self.pool(1)
        with slots.reserve(self.hot) as lane:
            self.assertFalse(lane.overlap)
        slots.begin()
        with slots.reserve(self.cold):
            pass
        with slots.reserve(self.cold) as direct:
            self.assertEqual(direct.reason,"edit limit")
        # A retained file cannot consume an unbounded number of slots.
        self.assertEqual(len(slots.all),1)
        with slots.reserve(self.hot) as retained:
            self.assertIs(retained,lane)

    def test_close(self):
        slots=self.pool(2)
        parent=Mock()
        with self.assertRaises(ValueError):
            with slots.reserve(self.hot) as selected:
                selected.parent=parent
                raise ValueError("expected")
        self.assertFalse(slots.saved.busy)
        slots.close()
        parent.close.assert_called_once_with(force=False)
        self.assertIsNone(slots.saved.parent)

    def test_restore(self):
        classes=self.editor.Slots,self.editor.Index
        def see(args,engine,edit):
            self.assertNotEqual((self.editor.Slots,self.editor.Index),classes)
            self.assertEqual(args,[str(self.root)])
            self.assertTrue(edit)
            raise RuntimeError("expected")
        with patch.object(self.session,"main",side_effect=see):
            with self.assertRaises(RuntimeError):
                keep.run(self.engine,[str(self.path),str(self.root)])
        self.assertEqual((self.editor.Slots,self.editor.Index),classes)


if __name__=="__main__":
    main()
