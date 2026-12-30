# SPDX-License-Identifier: GPL-3.0-or-later
from unittest import TestCase, main
import verify_steps as v


class Steps(TestCase):
    def setUp(self):
        self.docs = v.unpack("chain")
        self.direct = v.unpack("anchored")
        self.model = v.unpack("refresh")

    def check(self):
        return v.check(self.docs, self.direct, self.model)

    def test_refusal(self):
        self.assertEqual(list(self.check()), list("ABC"))

    def test_partial_not_accepted(self):
        self.direct["accepted"] = True
        with self.assertRaisesRegex(ValueError, "refusal"):
            self.check()

    def test_discarded_gap(self):
        self.direct["replay"]["discarded"]["actual_bytes"] += 1
        with self.assertRaisesRegex(ValueError, "position"):
            self.check()

    def test_stale_method(self):
        self.direct["replay"]["changes"][1]["start"] -= 18
        with self.assertRaisesRegex(ValueError, "edits"):
            self.check()

    def test_changed_object(self):
        self.direct["candidate"]["obj"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "different"):
            self.check()

    def test_projection(self):
        self.model["bytes"]["C"]["state"]["reused"] += 1
        with self.assertRaisesRegex(ValueError, "byte counts"):
            self.check()


if __name__ == "__main__":
    main()
