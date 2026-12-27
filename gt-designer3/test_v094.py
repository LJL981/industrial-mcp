import struct
import unittest
from gt_patch_native import apply_group
from gt_preflight import inspect_plan
from test_patch import group, row, change


class SparseRecords(unittest.TestCase):
    def inspect(self, buf, ident=10003):
        rows = [row("注释显示(简单)",str(ident))]
        if buf[23]==2:
            rows.append(row("注释显示(简单)","10000"))
        result = inspect_plan(rows,[change(id=ident)],lambda page:buf,None)[0]
        self.assertFalse(result["eligible"])
        self.assertEqual(result["code"],"NONCONTIGUOUS_IDS")
        return result["diagnostic"]

    def sparse(self):
        buf=group()
        struct.pack_into("<I",buf,90,10003)
        return buf

    def test_match_never_allows_paste(self):
        buf=self.sparse()
        info=self.inspect(buf)
        self.assertEqual(info["status"],"PROPERTY_MATCH")
        self.assertEqual(info["missing_count"],3)
        with self.assertRaises(ValueError):
            apply_group("B-7",buf,1,[change(id=10003)])

    def test_mismatch(self):
        buf=self.sparse()
        buf[68+238]=255
        self.assertEqual(self.inspect(buf)["status"],"PROPERTY_MISMATCH")

    def test_absent(self):
        self.assertEqual(self.inspect(self.sparse(),10001)["status"],"ID_ABSENT")

    def test_duplicate(self):
        buf=self.sparse()
        buf[23]=2
        buf.extend(self.sparse()[64:])
        self.assertEqual(self.inspect(buf)["status"],"INVALID_GROUP")

    def test_reordered(self):
        buf=self.sparse()
        buf[23]=2
        buf.extend(group()[64:])
        info=self.inspect(buf)
        self.assertTrue(info["reordered"])
        self.assertEqual(info["missing_count"],2)
        self.assertEqual(info["record_number"],1)
