from unittest import TestCase
from tempfile import TemporaryDirectory
from pathlib import Path

from gt_context import Store,save,digest
from gt_verification import window_changes
from test_v0914 import window,receipt


class Review(TestCase):
    def test_duplicate_window_calls(self):
        a,b=window(),window(width=1,height=1)
        self.assertEqual(window_changes([a,a],[a,b])["review_count"],1)
        self.assertEqual(window_changes([a,a],[b,b])["review_count"],2)
        self.assertFalse(window_changes([a,b],[b,a])["review_required"])

    def test_legacy_task_checked_without_rewriting(self):
        with TemporaryDirectory() as folder:
            store=Store(Path(folder))
            tid="T"+"1"*24
            dest=store.root/tid
            dest.mkdir()
            detail=dest/"detail.json"
            obj=receipt()
            obj["verified"]["review_sizes"]=[{"before":[100,25],"after":[1,1]}]*15
            save(detail,obj)
            state=dict(ok=True,state="done",operation="gt_gtx_patch",output=str(dest/"result"),
                       artifacts={str(detail):digest(detail)})
            save(dest/"state.json",state)
            before=digest(dest/"state.json")
            result=store.task(tid)
            self.assertFalse(result["delivery_ready"])
            self.assertEqual(result["review_count"],15)
            self.assertEqual(before,digest(dest/"state.json"))
