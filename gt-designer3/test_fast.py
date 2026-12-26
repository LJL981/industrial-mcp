"""Offline checks of session isolation and report completion."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
import gt_fast

class Guards(unittest.TestCase):
    def test_one_session_audit(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)/'original.GTX'
            p.write_bytes(b'fixture')
            target = p.parent/'reports'
            window = Mock(series=2000)
            def export(w,path,mode,series,*,batch):
                self.assertTrue(batch)
                path.write_bytes(b'objects')
                return [],[dict(screen='B-1')]
            def check(w,folder,*,batch):
                self.assertTrue(batch)
                result = folder/'report.csv'
                result.write_bytes(b'check')
                return result,0,1,[],[]
            with patch("gt_display.read_display",return_value={}), patch.object(gt_fast.gt,'editor',return_value=(2000,None)), \
                 patch.object(gt_fast.gt,'open_private',return_value=window) as opened, \
                 patch.object(gt_fast.gt,'close_after_check') as closed, \
                 patch.object(gt_fast.gt,'_export_open',side_effect=export), \
                 patch.object(gt_fast.gt,'_check_open',side_effect=check):
                data=gt_fast.audit(p,'B-1',target)
                self.assertEqual(Path(data['export']).read_bytes(),b'objects')
                self.assertEqual(Path(data['check']).read_bytes(),b'check')
                with self.assertRaises(ValueError):
                    gt_fast.audit(p,'B-1',target)
                opened.assert_called_once()
                closed.assert_called_once_with(window)
                self.assertNotEqual(opened.call_args.args[0],p)

    def test_3000_reports_keep_original_timing(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(gt_fast.gt,'_export_open',return_value=([],[])) as export, \
             patch.object(gt_fast.gt,'_check_open',return_value=('report',0,0,[],[])) as check:
            gt_fast.reports(Mock(series=3000),Path(tmp)/'out',gt_fast.Timing(),'audit')
            self.assertFalse(export.call_args.kwargs['batch'])
            self.assertFalse(check.call_args.kwargs['batch'])

    def test_wait_for_writer_before_reading_export(self):
        import win32file
        handle=Mock()
        with patch.object(win32file,'CreateFile',side_effect=[
                win32file.error(32,'CreateFile','sharing violation'),handle]) as create, \
             patch.object(win32file,'GetFileSize',return_value=64):
            gt_fast.gt._wait_export_closed('probe.csv')
            self.assertEqual(create.call_count,2)
            handle.Close.assert_called_once()
