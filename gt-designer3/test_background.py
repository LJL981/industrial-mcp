"""V0.6.1 regression tests. No editor, mouse or clipboard operations."""
import asyncio
from contextlib import contextmanager
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

import gt_background as bg
import gt_recent
import server
import layout_gt
from native_gt import digest


class Isolation(unittest.TestCase):
    def test_reject_default_and_shared_clipboard(self):
        tag = 'GTMCP_test'
        with patch.dict(os.environ,GT_MCP_STATION=tag):
            with patch.object(bg,'location',return_value=('WinSta0','Default')):
                with self.assertRaises(RuntimeError):
                    bg.require_private()
            with patch.object(bg,'location',return_value=('WinSta0',tag)),patch.object(bg,'_protected_desktop',return_value=True),patch.object(bg,'non_input_desktop',return_value=True):
                bg.require_private()
                with self.assertRaises(RuntimeError):
                    bg.require_private(clipboard=True)
            with patch.object(bg,'location',return_value=(tag,'Work')):
                bg.require_private(clipboard=True)
        with self.assertRaises(ValueError):
            server.gt_open_copy('source.GTX','new.GTX')

    def test_routes_and_required_fields(self):
        tools=server.app._tool_manager
        for name in server._handlers:
            self.assertTrue(tools.get_tool(name).is_async)
        for op in ['check','new_screen','duplicate','layout','momentary']:
            self.assertIs(tools.get_tool('gt_project_'+op).fn,tools.get_tool('gt_gtx_'+op).fn)
        for op in ['audit','check','export','new_screen']:
            self.assertNotIn('screen',tools.get_tool('gt_project_'+op).parameters.get('required',[]))
        for op in ['layout','duplicate','momentary']:
            self.assertIn('screen',tools.get_tool('gt_project_'+op).parameters['required'])
        self.assertIn('gt_gtx_patch',bg.STATION_TASKS)
        self.assertIn('gt_gtx_duplicate',bg.STATION_TASKS)
        self.assertIn('gt_gtx_batch_layout',bg.STATION_TASKS)
        self.assertEqual(set(tools.get_tool('gt_gtx_batch_layout').parameters['required']),
                         {'path','output','changes','expected_sha256','width','height'})
        self.assertNotIn('gt_id_review',server._handlers)

    def test_preflight_never_opens_wrong_target(self):
        with patch.object(layout_gt,'open_private') as open_editor:
            with self.assertRaises(ValueError):
                layout_gt.layout_copy('x','y','',[],100,640,480)
            open_editor.assert_not_called()

    def test_recent_prepend_only(self):
        p = 'test.GTY'
        with patch.object(gt_recent,'recent',return_value={'File1':(p,1)}), \
             patch.object(gt_recent.winreg,'OpenKey'),patch.object(gt_recent.winreg,'DeleteValue') as delete:
            gt_recent.restore(p,3000,{})
            delete.assert_called_once()
        with patch.object(gt_recent,'recent',return_value={'File1':(p,1),'File2':('user.GTY',1)}), \
             patch.object(gt_recent.winreg,'OpenKey') as key:
            gt_recent.restore(p,3000,{'File1':('old.GTY',1)})
            key.assert_not_called()


class Lifecycle(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Mock workers should never contend with a live editor or another test run.
        self.enterContext(patch.object(bg, 'JOB_LOCK', 'Local\\GTTest_' + uuid4().hex))
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base=Path(folder.name)
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=str(self.base)))
        self.p=self.base/'input.GTX'
        self.p.write_bytes(b'original')
        self.target=self.base/'out.GTX'
        self.args={'path':str(self.p),'output':str(self.target)}
        self.job_done = False

    @contextmanager
    def fake(self,folder,station):
        try:
            params=json.loads((folder/'in.json').read_text('utf8'))['params']
            stage=Path(params['output'])
            self.assertNotEqual(stage,self.target)
            stage.write_bytes(b'edited')
            data=dict(output=str(stage),source_sha256=digest(self.p.read_bytes()),sha256=digest(b'edited'))
            (folder/'out.json').write_text(json.dumps(dict(result=data)))
            yield 42
        finally:
            self.job_done = True

    def waited(self,h,ms):
        return bg.wc.WAIT_TIMEOUT if h==42 else bg.wc.WAIT_OBJECT_0

    async def test_busy_editor_blocks_other_workers(self):
        held=bg.event.CreateSemaphore(None,0,1,bg.JOB_LOCK)
        self.addCleanup(held.Close)
        with patch.object(bg,'_job') as job, self.assertRaisesRegex(RuntimeError,'另一个 GT'):
            await bg.execute('gt_gtx_patch',self.args)
        job.assert_not_called()
        self.assertFalse(self.target.exists())

    async def test_cancel_and_timeout_no_partial_output(self):
        wait=bg.event.WaitForSingleObject
        with patch.object(bg,'_job',self.fake),patch.object(bg.event,'WaitForSingleObject',
                side_effect=lambda h,t: self.waited(h,t) if h==42 else wait(h,t)):
            with self.assertRaises(TimeoutError):
                await bg.execute('gt_gtx_edit',self.args,timeout=0)
            self.assertTrue(self.job_done)
            self.job_done=False
            task=asyncio.create_task(bg.execute('gt_gtx_edit',self.args))
            await asyncio.sleep(.03)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertTrue(self.job_done)
        self.assertEqual(list(self.base.iterdir()),[self.p])

    async def test_publish_and_protect_existing(self):
        wait=bg.event.WaitForSingleObject
        with patch.object(bg,'_job',self.fake),patch.object(bg.event,'WaitForSingleObject',
                side_effect=lambda h,t: bg.wc.WAIT_OBJECT_0 if h==42 else wait(h,t)), \
             patch.object(bg.proc,'GetExitCodeProcess',return_value=0):
            result=await bg.execute('gt_gtx_edit',self.args)
            self.assertEqual(result['output'],str(self.target))
            self.assertEqual(result['project_file'],str(self.target))
            self.assertTrue(result['output_project_id'].startswith('P'))
            self.assertEqual(self.target.read_bytes(),b'edited')
            with self.assertRaises(ValueError):
                await bg.execute('gt_gtx_edit',self.args)
            self.assertEqual(self.p.read_bytes(),b'original')

    async def test_invalid_copy_not_published(self):
        @contextmanager
        def corrupted(folder,station):
            with self.fake(folder,station) as handle:
                path=json.loads((folder/"in.json").read_text("utf8"))["params"]["output"]
                Path(path).write_bytes(b"unexpected")
                yield handle
        wait=bg.event.WaitForSingleObject
        with patch.object(bg,"_job",corrupted),patch.object(bg.event,"WaitForSingleObject",
                side_effect=lambda h,t: bg.wc.WAIT_OBJECT_0 if h==42 else wait(h,t)), \
             patch.object(bg.proc,"GetExitCodeProcess",return_value=0):
            with self.assertRaisesRegex(ValueError,"副本文件或版本"):
                await bg.execute("gt_gtx_edit",self.args)
        self.assertFalse(self.target.exists())

    async def test_gtw_export_stays_offline(self):
        path=Path(__file__).resolve().parent/'samples'/'Sample1000.GTW'
        with patch.object(bg,'_job') as job:
            result=await bg.execute('gt_project_export',dict(path=str(path),output=str(self.base/'objects.csv')))
            job.assert_not_called()
            self.assertEqual(result['objects'],1)

    async def test_batch_progress_precedes_atomic_output(self):
        seen=[]
        @contextmanager
        def batch(folder,station):
            self.assertTrue(station)
            (folder/'progress.json').write_text(json.dumps(dict(progress=1,total=4,message='B-2')))
            with self.fake(folder,station) as handle:
                yield handle
        async def notify(**entry):
            self.assertFalse(self.target.exists())
            seen.append(entry)
        wait=bg.event.WaitForSingleObject
        states=iter((bg.wc.WAIT_TIMEOUT,bg.wc.WAIT_TIMEOUT,bg.wc.WAIT_OBJECT_0))
        with patch.object(bg,'_job',batch),patch.object(bg.event,'WaitForSingleObject',
                side_effect=lambda h,t:next(states) if h==42 else wait(h,t)), \
             patch.object(bg.proc,'GetExitCodeProcess',return_value=0):
            result=await bg.execute('gt_gtx_batch_layout',self.args,progress=notify)
        self.assertEqual(seen,[dict(progress=1,total=4,message='B-2')])
        self.assertEqual(result['execution'],'private_window_station')
        self.assertEqual(self.target.read_bytes(),b'edited')


if __name__=='__main__':
    unittest.main()
