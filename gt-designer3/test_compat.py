"""Offline tests for sample templates, archive bounds and cross-family guards."""
from pathlib import Path
import tempfile
import unittest
import zipfile

import active_gt
import layout_gt
import native_gt
import server

SAMPLES=Path(__file__).resolve().parent/'samples'


class Offline(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dest=Path(folder.name)

    def test_templates(self):
        for series,ext in [(1000,'.gtw'),(3000,'.gty')]:
            copy=self.dest/('新建工程'+ext)
            res=server.gt_project_sample(str(copy))
            self.assertEqual(res['sha256'],native_gt.digest(copy.read_bytes()))
            self.assertEqual(copy.read_bytes(),(SAMPLES/f'Sample{series}{ext}').read_bytes())
            with self.assertRaises(FileExistsError):
                server.gt_project_sample(str(copy))
            with self.assertRaises(ValueError):
                native_gt.readfile(copy)
            with self.assertRaises(ValueError):
                layout_gt._ready(copy,self.dest/'invalid.GTX','B-2')

    def test_title_match(self):
        for series,ext in [(1000,'.GTW'),(2000,'.GTX'),(3000,'.GTY')]:
            file=Path(r'C:\Users\Administrator\Documents\G3abc12345'+ext)
            head=f'MELSOFT GT Designer3 (GOT{series}) '
            for name in [str(file),r'C:\Users\Admin...\G3abc12345'+ext]:
                self.assertTrue(active_gt.title_matches(head+name,file))
                self.assertTrue(active_gt.title_matches(head+name+' - [B-2:测试]',file))
                self.assertFalse(active_gt.title_matches(head+name,file.with_name('demo'+ext)))
            other=2000 if series!=2000 else 3000
            self.assertFalse(active_gt.title_matches(head.replace(str(series),str(other))+str(file),file))

    def test_nested_screen_and_xref(self):
        src=str(SAMPLES/'Sample1000.GTW')
        screens=server.gt_screens(src)
        self.assertEqual(screens['total'],2)
        self.assertEqual(screens['items'][1]['Title'],'MCP离线测试')
        out=str(self.dest/'objects.csv')
        server.gt_project_export(out,path=src)
        with self.assertRaises(ValueError):
            server.gt_project_export(out,path=src)
        self.assertEqual(server.gt_xref(out,'M10')['total'],0)
        hits=server.gt_xref(out,'M100')
        self.assertEqual(hits['total'],1)
        self.assertEqual(hits['items'][0]['size'],'129 × 65')
        with self.assertRaisesRegex(ValueError,'仅供核对'):
            server.gt_batch_draft(out,[])

    def test_bad_archive(self):
        path=self.dest/'bad.GTW'
        with zipfile.ZipFile(path,'w') as z:
            z.writestr('first/_hdb',b'x')
            z.writestr('second/_hdb',b'y')
        with self.assertRaisesRegex(ValueError,'唯一'):
            server.gt_screens(str(path))
        with self.assertRaisesRegex(ValueError,'gt_project_export'):
            server.gt_screens(str(SAMPLES/'Sample3000.GTY'))

    def test_geometry(self):
        source=(0,0,129,65)
        for target in (source,(-1,40,128,64),(630,40,128,64),(10,460,128,64)):
            with self.assertRaises(ValueError):
                layout_gt.check_moves([layout_gt.Move(before=source,after=target)],640,480)


if __name__=='__main__':
    unittest.main()
