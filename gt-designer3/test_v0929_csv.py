"""Offline CSV menu and Save As regressions. All native interactions are mocks."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, call, patch

import layout_gt as gt


class CsvGuards(TestCase):
    def mock(self, obj, name, **kw):
        return self.enterContext(patch.object(obj, name, **kw))

    def setUp(self):
        self.window = Mock(pid=42, series=2000)
        self.require_private = self.mock(gt, "require_private")
        self.clock = self.mock(gt, "time")
        self.clock.monotonic.side_effect = (i * .1 for i in range(400))
        self.dialog = self.mock(gt, "dialog", return_value=None)
        self.pid = self.mock(gt.win32process, "GetWindowThreadProcessId", return_value=(3, 42))
        self.read = self.mock(gt, "readtext", return_value="选项")
        self.enabled = self.mock(gt.gui, "IsWindowEnabled", return_value=True)
        self.post = self.mock(gt.gui, "PostMessage")
        self.sent = self.mock(gt.gui, "SendMessageTimeout", return_value=(1, 24))
        self.count = self.mock(gt.gui, "GetMenuItemCount", return_value=2)
        self.ident = self.mock(gt.gui, "GetMenuItemID", return_value=40105)
        self.state = self.mock(gt.gui, "GetMenuState", return_value=0)

    def test_visible_popups_scoped_to_owner(self):
        self.mock(gt.gui, "EnumWindows", side_effect=lambda fn, arg: [fn(i, arg) for i in range(1, 5)])
        self.pid.side_effect = lambda hwnd: (3, 99 if hwnd==1 else 42)
        self.mock(gt.gui, "GetClassName", side_effect=lambda hwnd: "#32770" if hwnd==2 else "#32768")
        self.mock(gt, "shown", side_effect=lambda hwnd: hwnd!=3)
        self.assertEqual(gt._popup_windows(42), [4])

    def test_browser_waits_for_stable_enabled_menu_then_sends_once(self):
        self.mock(gt, "_popup_windows", side_effect=[[], [], [8], [8], [8], [9], [9], [9], [9]])
        self.sent.side_effect = [(1, 0), (1, 23), (1, 23), (1, 24), (1, 24), (1,0), (1,24), (1,24)]
        self.state.side_effect = [gt.wc.MF_GRAYED, 0, 0, 0, 0, gt.wc.MF_HILITE, 0, gt.wc.MF_HILITE]
        self.mock(gt.gui,"IsWindow",return_value=False)
        gt.request_export(self.window, {1005: 5})
        self.assertEqual(self.window.post.call_args_list, [
            call(5, gt.wc.BM_CLICK, 0, 0), call(9, gt.wc.WM_KEYDOWN, gt.wc.VK_RETURN, 0x1c0001)])
        self.assertEqual(self.sent.call_count, 8)
        self.sent.assert_any_call(9,0x1e5,1,0,gt.wc.SMTO_ABORTIFHUNG,500)
        self.clock.sleep.assert_any_call(.48)
        self.clock.sleep.assert_called_with(.12)
        self.require_private.assert_called_once()

    def test_confirmed_stale_popup_uses_only_its_own_mnemonic(self):
        self.mock(gt, "_popup_windows", return_value=[9]).side_effect=[[]]+[[9]]*12
        self.mock(gt.gui,"IsWindow",return_value=True)
        self.mock(gt,"shown",return_value=True)
        self.state.return_value=gt.wc.MF_HILITE
        gt.request_export(self.window,{1005:5})
        self.assertEqual(self.window.post.call_args_list[-1],call(9,gt.wc.WM_CHAR,ord("x"),1))
        self.assertEqual(self.window.post.call_count,3)

    def test_no_confirmation_without_highlight(self):
        self.mock(gt,"_popup_windows",side_effect=[[]]+[[8]]*100)
        with self.assertRaisesRegex(RuntimeError,"菜单选择未确认"):
            gt.request_export(self.window,{1005:5})
        self.window.post.assert_called_once_with(5,gt.wc.BM_CLICK,0,0)

    def test_unexpected_browser_command_never_dispatched(self):
        self.mock(gt, "_popup_windows", side_effect=[[]]+[[8]]*150)
        self.ident.return_value = 40000
        with self.assertRaisesRegex(RuntimeError, r'\[csv:screens:menu\].*不匹配'):
            gt.request_export(self.window, {1005: 5}, "screens")
        self.window.post.assert_called_once_with(5, gt.wc.BM_CLICK, 0, 0)

    def test_check_menu_settings_then_export(self):
        self.mock(gt.gui, "GetParent", return_value=5)
        self.mock(gt.gui, "GetDlgItem", return_value=8)
        self.mock(gt, "_popup_windows", side_effect=[[], [3], [3], [], [4], [4]])
        self.ident.side_effect = lambda _, i: 24748+i
        gt.check_options(self.window, {24744: 7}, "s")
        gt.check_options(self.window, {24744: 7}, "x")
        self.assertEqual(self.window.post.call_args_list, [
            call(8, gt.wc.BM_CLICK, 0, 0), call(3, gt.wc.WM_CHAR, ord("s"), 1),
            call(8, gt.wc.BM_CLICK, 0, 0), call(4, gt.wc.WM_CHAR, ord("x"), 1)])

    def test_no_input_on_old_popup_or_wrong_desktop(self):
        windows = self.mock(gt, "_popup_windows", return_value=[8])
        with self.assertRaisesRegex(RuntimeError, "已有菜单"):
            gt.request_export(self.window, {1005: 5})
        self.require_private.side_effect = RuntimeError("隔离环境不匹配")
        with self.assertRaisesRegex(RuntimeError, "隔离环境不匹配"):
            gt.request_export(self.window, {1005: 5})
        windows.assert_called_once_with(42)
        self.window.post.assert_not_called()

    def setup_dialog(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "out.csv"
        self.dialog.return_value = 50
        self.mock(gt, "_popup_windows", return_value=[])
        self.mock(gt, "child", side_effect=lambda hwnd, cls, ident: ident)
        self.values = {1136: "CSV (*.csv)", 1148: "", 1: "保存(&S)"}
        self.read.side_effect = lambda h, capacity=128: self.values[h]
        self.set_edit = self.mock(gt, "set_edit", side_effect=self.values.__setitem__)
        self.mock(gt.gui, "IsWindow", return_value=False)
        self.closed = self.mock(gt, "_wait_export_closed")
        return path

    def test_late_csv_type_and_control_do_not_repeat_save(self):
        dest = self.setup_dialog()
        self.dialog.side_effect = [None, 50, 50, 50, 50]
        gt.child.side_effect = [RuntimeError("not ready"), 1136, 1148, 1, 1136, 1148, 1, 1136, 1148, 1]
        self.read.side_effect = ["", "CSV (*.CSV)", "保存", "", "CSV (*.CSV)", "保存", str(dest.resolve())]
        self.post.side_effect = lambda *args: dest.write_bytes(b"test")
        gt.save_export(42, dest, kind="objects", batch=True)
        self.set_edit.assert_called_once_with(1148, str(dest.resolve()))
        self.post.assert_called_once_with(1, gt.wc.BM_CLICK, 0, 0)
        self.closed.assert_called_once_with(dest.resolve())

    def test_menu_still_open_diagnosis_no_replay(self):
        dest = self.setup_dialog()
        self.dialog.return_value = None
        gt._popup_windows.return_value = [8]
        with self.assertRaisesRegex(RuntimeError, r'\[csv:objects:save_dialog\].*可见菜单数 1'):
            gt.save_export(42, dest)
        self.set_edit.assert_not_called()
        self.post.assert_not_called()

    def test_reject_non_csv_and_replaced_save_button(self):
        dest = self.setup_dialog()
        self.read.side_effect = None
        self.read.return_value = "Text (*.txt)"
        with self.assertRaisesRegex(RuntimeError, r'\[csv:check:save_dialog\].*类型'):
            gt.save_export(42, dest, kind="check")
        self.set_edit.assert_not_called()
        self.read.side_effect = ["*.csv", "保存", ""]
        self.pid.return_value = (3, 99)
        with self.assertRaisesRegex(RuntimeError, r'\[csv:check:save_confirm\]'):
            gt.save_export(42, dest, kind="check")
        self.post.assert_not_called()

    def test_existing_path_never_overwritten(self):
        dest = self.setup_dialog()
        def destination_appears(h, path):
            self.values[h] = path
            dest.write_bytes(b"keep")
        self.set_edit.side_effect = destination_appears
        with self.assertRaisesRegex(RuntimeError, r'\[csv:objects:save_confirm\]'):
            gt.save_export(42, dest)
        self.post.assert_not_called()
        self.assertEqual(dest.read_bytes(), b"keep")

    def test_no_save_if_controls_recreated_after_path_entry(self):
        dest = self.setup_dialog()
        for replaced in (1136, 1148, 1):
            with self.subTest(replaced=replaced):
                self.values[1148] = ""
                def control(hwnd, cls, ident):
                    return ident + 100 if self.values[1148] and ident == replaced else ident
                gt.child.side_effect = control
                with self.assertRaisesRegex(RuntimeError, r'\[csv:objects:save_confirm\]'):
                    gt.save_export(42, dest)
                self.post.assert_not_called()

    def test_no_save_if_text_changes_while_waiting_for_save(self):
        dest = self.setup_dialog()
        original = self.values.copy()
        for control, text in [(1148, "private-other.csv"), (1136, "Text (*.txt)"),
                              (1136, "Another CSV (*.csv)"), (1, "保存副本")]:
            with self.subTest(control=control, text=text):
                self.values.update(original)
                def enabled(hwnd):
                    if hwnd == 1 and self.values[1148]:
                        self.values[control] = text
                    return True
                self.enabled.side_effect = enabled
                with self.assertRaisesRegex(RuntimeError, r'\[csv:objects:save_confirm\]') as error:
                    gt.save_export(42, dest)
                self.assertNotIn(text, str(error.exception))
                self.post.assert_not_called()

    def test_final_path_readback_uses_utf16_capacity(self):
        dest = self.setup_dialog().with_name("\U0001f4e6" * 60 + ".csv")
        self.post.side_effect = lambda *args: dest.write_bytes(b"test")
        gt.save_export(42, dest, batch=True)
        units = len(str(dest.resolve()).encode("utf-16-le")) // 2
        self.read.assert_called_with(1148, units + 2)
        self.post.assert_called_once_with(1, gt.wc.BM_CLICK, 0, 0)

    def test_writer_timeout_is_not_editor_startup_or_retry(self):
        dest = self.setup_dialog()
        self.post.side_effect = lambda *args: dest.write_bytes(b"partial")
        self.closed.side_effect = RuntimeError("writer busy")
        with self.assertRaisesRegex(RuntimeError, r'\[csv:check:file_ready\]'):
            gt.save_export(42, dest, kind="check")
        self.post.assert_called_once_with(1, gt.wc.BM_CLICK, 0, 0)

    def test_export_diagnosis_survives_modal_cleanup_failure(self):
        import gt_fast
        self.mock(gt, "open_private", return_value=self.window)
        close = self.mock(gt, "close_after_check", side_effect=RuntimeError("modal"))
        with self.assertRaisesRegex(RuntimeError, r'\[csv:objects:save_dialog\]') as error:
            with gt_fast.session("sample.GTX", ""):
                raise RuntimeError("[csv:objects:save_dialog] save dialog timeout")
        close.assert_called_once_with(self.window)
        self.assertEqual(len(error.exception.__notes__), 1)
        with self.assertRaisesRegex(RuntimeError, "modal"):
            with gt_fast.session("sample.GTX", ""):
                pass

    def test_nonempty_edit_fails_before_setting_path(self):
        dest = self.setup_dialog()
        self.read.side_effect = ["*.csv", "保存", "unrelated-name"]
        with self.assertRaisesRegex(RuntimeError, r'\[csv:objects:save_path\]') as error:
            gt.save_export(42, dest)
        self.assertNotIn("unrelated-name", str(error.exception))
        self.set_edit.assert_not_called()
        self.post.assert_not_called()
