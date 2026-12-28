"""V0.9.25. All editor and window calls are test doubles."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import gt_inplace as inplace
import gt_page_editor as pages
import gt_patch
import layout_gt as gt
from test_patch import change, row


class PropertyDialogs(unittest.TestCase):
    def test_group_repeated_objects_by_screen_and_id_in_export_order(self):
        rows = [dict(screen=p,id=n) for p,n in
                (("B-7","10000"),("B-7","10001"),("B-8","10000"))]
        off=change(id=10001,field="OFF图形颜色")
        on=change(id=10001,field="ON图形颜色")
        text=change()
        size=change(field="字号",before="24",after="26")
        other=change(screen="B-8")
        request=[on,text,other,off,size]
        self.assertEqual(inplace._dialog_plan(rows,request),[[text,size],[off,on],[other]])
        self.assertEqual(request,[on,text,other,off,size])

    def test_unchanged_rgb565_does_not_open_a_dialog(self):
        rows=[row("注释显示(简单)","10000")]
        self.assertEqual(inplace._dialog_plan(rows,[change(after="000300")]),[])

    def test_mixed_targets_blocked_before_open(self):
        rows=[row("注释显示(简单)",str(10000+i),box=(i*20,20,16,16)) for i in range(2)]
        for r in rows:
            r["fields"].update(组号="1",注释号="2")
        with patch.object(gt,"require_private"), patch.object(inplace,"open_page") as open_page:
            with self.assertRaisesRegex(ValueError,"目标不一致"):
                inplace.interact(Mock(),rows,[change(),change(id=10001)],None,Mock(),{})
            open_page.assert_not_called()

    def test_coordinate_snapshot_previous_selection_and_guard(self):
        w=Mock(pid=39)
        w.guard.return_value=10
        readers=Mock()
        old=("5","6","20","20")
        new=("10","15","20","20")
        readers.map.side_effect=[old,new]
        metrics={"tabs":0,"selection_scans":0}
        with patch.object(gt,"fields",return_value=[1,2,3,4]), \
             patch.object(gt,"readtext",side_effect=[*new,*new,*new,*old]), \
             patch.object(gt.win32process,"GetWindowThreadProcessId",return_value=(22,39)), \
             patch.object(inplace,"_key") as key:
            self.assertEqual(inplace._select_object(w,10,11,(10,15,20,20),100,
                                                     (9,old),readers,metrics),new)
            self.assertEqual(key.call_count,2)
            self.assertEqual(metrics,{"tabs":2,"selection_scans":0})
            w.pick.assert_not_called()
            readers.map.side_effect=[old,new]
            with self.assertRaisesRegex(ValueError,"选中对象变化"):
                inplace._select_object(w,10,11,(10,15,20,20),100,(9,old),readers,metrics)

    def test_coordinate_readers_must_share_editor_thread(self):
        w=Mock(pid=39)
        readers=Mock()
        with patch.object(gt,"fields",return_value=[1,2,3,4]), \
             patch.object(gt.win32process,"GetWindowThreadProcessId",
                          side_effect=lambda h:(22 if h!=4 else 25,39)):
            with self.assertRaisesRegex(ValueError,"线程"):
                inplace._select_object(w,10,11,(10,15,20,20),100,None,readers,{})
            readers.map.assert_not_called()
            w.post.assert_not_called()

    def test_transient_tab_match_cannot_bypass_selection_scan(self):
        w=Mock(pid=39)
        w.guard.return_value=10
        readers=Mock()
        box=(10,15,20,20)
        old=("5","6","20","20")
        new=tuple(map(str,box))
        readers.map.side_effect=[old,new]
        metrics={"tabs":0,"selection_scans":0}
        with patch.object(gt,"fields",return_value=[1,2,3,4]), \
             patch.object(gt,"readtext",side_effect=[*old,*new]), \
             patch.object(gt.win32process,"GetWindowThreadProcessId",return_value=(22,39)), \
             patch.object(inplace,"_key"):
            self.assertEqual(inplace._select_object(w,10,11,box,100,(9,old),readers,metrics),new)
        w.pick.assert_called_once_with(box,100,readers=readers)
        self.assertEqual(metrics["selection_scans"],1)

    def test_selection_scan_rechecks_rectangle_before_dialog(self):
        w=Mock(pid=39)
        w.guard.return_value=10
        readers=Mock()
        box=(10,15,20,20)
        old=("5","6","20","20")
        readers.map.side_effect=[old,old]
        metrics={"tabs":0,"selection_scans":0}
        with patch.object(gt,"fields",return_value=[1,2,3,4]), \
             patch.object(gt,"readtext",side_effect=old), \
             patch.object(gt.win32process,"GetWindowThreadProcessId",return_value=(22,39)), \
             patch.object(inplace.time,"monotonic",side_effect=[0,10]), \
             patch.object(inplace,"_key"):
            with self.assertRaisesRegex(ValueError,"选中对象变化"):
                inplace._select_object(w,10,11,box,100,(9,old),readers,metrics)
        w.pick.assert_called_once_with(box,100,readers=readers)
        w.post.assert_not_called()
        self.assertEqual(metrics,{"tabs":2,"selection_scans":1})

    def test_switch_groups_off_then_on_once(self):
        w = Mock()
        def child(panel,cls,key):
            return key
        def read(item):
            return "9" if item==3861 else inplace.SHAPE
        self.enterContext(patch.object(gt,"dialog",return_value=111))
        self.enterContext(patch.object(gt,"readtext",side_effect=read))
        self.enterContext(patch.object(gt,"child",side_effect=child))
        self.enterContext(patch.object(gt,"children",return_value=[777]))
        self.enterContext(patch.object(gt,"shown",return_value=True))
        self.enterContext(patch.object(gt.gui,"EnumChildWindows",side_effect=lambda panel,cb,arg:cb(555,arg)))
        self.enterContext(patch.object(gt.gui,"GetDlgCtrlID",side_effect=lambda h:1000 if h==555 else 2767))
        self.enterContext(patch.object(gt.gui,"GetClassName",return_value="Afx:test"))
        self.enterContext(patch.object(gt.gui,"SendMessage",side_effect=lambda h,*args:int(h==4489)))
        self.enterContext(patch.object(gt.gui,"GetParent",return_value=444))
        self.enterContext(patch.object(gt.gui,"IsWindow",return_value=False))
        self.enterContext(patch.object(inplace.time,"sleep"))
        click=self.enterContext(patch.object(inplace,"click_relative"))
        choose=self.enterContext(patch.object(inplace,"choose"))
        confirm=self.enterContext(patch.object(inplace,"confirm"))
        edits=[change(field=field) for field in ("OFF图形颜色","ON图形颜色","ON边框色")]
        inplace.switch(w,edits,"9")
        self.assertEqual([(c.args[1],c.args[2]) for c in choose.call_args_list],
                         [(2135,edits[0]),(2135,edits[1]),(1937,edits[2])])
        self.assertEqual([c.args[1] for c in click.call_args_list],[555,777])
        confirm.assert_called_once_with(w,111)
        w.guard.assert_called_once()


class SessionSignals(unittest.TestCase):
    def test_save_waits_for_changed_stable_file(self):
        path=Mock()
        def stat(stamp,size):
            return SimpleNamespace(st_mtime_ns=stamp,st_size=size)
        path.stat.side_effect=[stat(1,8),stat(1,8),stat(2,0),stat(2,0),stat(2,8),
                               FileNotFoundError(),stat(2,8),stat(2,16),stat(2,16)]
        with patch.object(gt.time,"sleep"):
            gt._wait_saved(path,1)
        self.assertEqual(path.stat.call_count,9)

    def test_command_requires_isolation_and_owner(self):
        w=SimpleNamespace(pid=43)
        private=self.enterContext(patch.object(gt,"require_private"))
        self.enterContext(patch.object(gt.win32process,"GetWindowThreadProcessId",
                                     side_effect=lambda h:(11,42 if h==99 else 43)))
        send=self.enterContext(patch.object(gt.gui,"SendMessageTimeout",return_value=(1,0)))
        for pair in ((23,99),(99,23)):
            with self.assertRaisesRegex(RuntimeError,"进程"):
                gt.EditWindow.send_command(w,pair[0],22,pair[1])
        send.assert_not_called()
        gt.EditWindow.send_command(w,23,22)
        send.assert_called_once()
        self.assertEqual(private.call_count,3)
        send.return_value=(0,0)
        with self.assertRaisesRegex(RuntimeError,"未确认"):
            gt.EditWindow.send_command(w,23,22)

    def test_mdi_revisit_requires_unique_owned_page(self):
        w=Mock(h=1,pid=44)
        children=[3,4]
        self.enterContext(patch.object(gt.gui,"FindWindowEx",return_value=2))
        self.enterContext(patch.object(gt.gui,"EnumChildWindows",
                                     side_effect=lambda mdi,cb,arg:[cb(ch,arg) for ch in children]))
        self.enterContext(patch.object(gt.gui,"GetParent",return_value=2))
        self.enterContext(patch.object(gt.gui,"GetWindowLong",return_value=gt.wc.WS_EX_MDICHILD))
        self.enterContext(patch.object(gt.gui,"GetWindowText",side_effect=lambda ch:"B-33:test" if ch==3 else "B-3:test"))
        pid=self.enterContext(patch.object(gt.win32process,"GetWindowThreadProcessId",return_value=(8,35)))
        self.enterContext(patch.object(gt.gui,"SendMessageTimeout",return_value=(1,4)))
        self.enterContext(patch.object(pages.active_gt,"current_page",return_value="B-3:test"))
        self.assertFalse(pages._activate_open_page(w,"W-3"))
        with self.assertRaisesRegex(ValueError,"当前编辑器"):
            pages._activate_open_page(w,"B-3")
        pid.return_value=(8,44)
        children.append(5)
        with self.assertRaisesRegex(ValueError,"不唯一"):
            pages._activate_open_page(w,"B-3")
        w.post.assert_not_called()
        children.pop()
        self.assertTrue(pages._activate_open_page(w,"B-3"))
        w.post.assert_called_once_with(2,gt.wc.WM_MDIACTIVATE,4,0)

    def test_window_evidence_reused_only_for_current_pages(self):
        root=Path(self.enterContext(TemporaryDirectory()))
        def capture(w,pages,dest):
            dest.mkdir()
            self.assertEqual(pages,["B-2"])
            (dest/"B-2.png").write_bytes(b"new capture")
        (root/"B-1.png").write_bytes(b"original")
        (root/"B-2.png").write_bytes(b"unused")
        with patch.object(gt_patch,"capture",side_effect=capture) as cap:
            gt_patch._preview_pages(None,["B-1","B-2"],root/"out",root,{"B-1":[10,20]})
            self.assertEqual((root/"out/B-1.png").read_bytes(),b"original")
            self.assertEqual((root/"out/B-2.png").read_bytes(),b"new capture")
            with self.assertRaises(FileNotFoundError):
                gt_patch._preview_pages(None,["W-3"],root/"other",root,{"W-3":[10,20]})
            cap.assert_called_once()
