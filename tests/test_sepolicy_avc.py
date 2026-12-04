# SPDX-License-Identifier: Apache-2.0
"""tools/sepolicy_port/avc.py reads a denial and tells whether the policy allows it."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("avc", ROOT / "tools/sepolicy_port/avc.py")
avc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(avc)

CIL = """
(type dom_a) (type dom_b) (type old_t) (type new_t) (type other_t)
(typeattribute grp) (typeattributeset grp (dom_a dom_b))
(allow grp new_t (file (read open)))
(allow dom_a dom_b (binder (call)))
"""
LOG = [
    'avc:  denied  { read } for  path="/sys/x/y/val" dev="sysfs" scontext=u:r:dom_a:s0 tcontext=u:object_r:old_t:s0 tclass=file',
    'avc:  denied  { write } for  path="/sys/x/y/val" dev="sysfs" scontext=u:r:dom_a:s0 tcontext=u:object_r:old_t:s0 tclass=file',
    'avc:  denied  { call } for  scontext=u:r:dom_b:s0 tcontext=u:r:dom_a:s0 tclass=binder',
    'avc:  denied  { call } for  scontext=u:r:dom_a:s0 tcontext=u:r:dom_b:s0 tclass=binder',
]


class AvcTest(unittest.TestCase):
    def test_classify(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "p.cil").write_text(CIL)
            (d / "genfs_contexts").write_text("genfscon sysfs /x/y u:object_r:new_t:s0\n")
            (d / "file_contexts").write_text("")
            res, _ = avc.classify(avc.Policy([d / "p.cil"]), avc.Labels(d), avc.denials(LOG))
        self.assertEqual(res["allowed after relabeling with the port"], 1)
        self.assertEqual(res["relabeled but not allowed"], 1)
        self.assertEqual(res["allowed by a rule with the current name"], 1)
        self.assertEqual(res["not allowed (domain, socket or binder)"], 1)

    def test_attribute_expression(self):
        pol = avc.Policy([])
        pol.types |= {"a", "b", "c"}
        pol.all = set(pol.types)
        pol.sets["x"].append(["and", "a", ["not", "b"]])
        pol.sets["a"].append("a")
        self.assertEqual(pol.name("x"), {"a"})


if __name__ == "__main__":
    unittest.main()
