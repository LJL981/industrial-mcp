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


def mock_proof(clipboard):
    return dict(station="GTMCP_"+"b"*32,desktop="Work",policy=bg.POLICY,job_verified=True,
                input_desktop=False,station_visible=False,private_clipboard=clipboard,foreground_fallback=False)


class Isolation(unittest.TestCase):
    def test_input_monitor_no_content_and_no_unexplained_change(self):
        base=(12,dict(foreground=8,capture=0,cursor=(1,2)),(14,0),12)
        def case(tick,owner):
            return (tick,dict(foreground=15,capture=0,cursor=(7,9)),(owner,0),tick)
        with patch.object(bg,'_members',return_value={42}):
            for current in (case(12,17),case(13,42),(15,base[1],(14,42),15)):
                with patch.object(bg,'_sample_input',side_effect=[base,current]):
                    watcher=bg.InputGuard()
                    watcher.attach(100)
                    with self.assertRaises(bg.IsolationError) as caught:
                        watcher.sample()
                    self.assertNotIn('(7, 9)',str(caught.exception))
            with patch.object(bg,'_sample_input',side_effect=[base,case(13,17)]):
                watcher=bg.InputGuard()
                watcher.attach(100)
                watcher.sample()
                self.assertEqual(watcher.samples,2)

    def test_review_kit_blocks_before_launch_even_if_env_says_off(self):
        with patch.dict(os.environ,GT_MCP_OFFLINE_ONLY='0'), \
             patch.object(bg,'OFFLINE_REVIEW',True),patch.object(bg,'require_private'), \
             patch.object(bg.proc,'CreateProcess') as create:
            self.assertFalse(bg.session_readiness())
            with self.assertRaises(bg.IsolationError):bg.supervisor_session()
            with self.assertRaises(bg.IsolationError):bg.start_editor('GTD3_2000.exe')
            create.assert_not_called()

    def test_secure_desktop_and_protocol_change(self):
        self.enterContext(patch.object(bg,"offline_only",return_value=False))
        self.enterContext(patch.object(bg,"_sample_input"))
        with patch.object(bg,"station_visible",return_value=True), \
             patch.object(bg,"session_state",return_value=(0,0)), \
             patch.object(bg,"receives_input",return_value=False):
            self.assertFalse(bg.session_readiness())
            with self.assertRaises(bg.IsolationError):
                bg.supervisor_session()
        with patch.object(bg,"session_state",return_value=(0,2)), \
             patch.object(bg,"station_visible",return_value=True), \
             patch.object(bg,"receives_input",return_value=True):
            self.assertTrue(bg.session_readiness())
            with self.assertRaises(bg.IsolationError):
                bg.supervisor_session((0,0))

    def test_empty_desktop_marker_is_mandatory(self):
        import win32gui
        with patch.object(bg,"require_private"),patch.object(bg,"check_editor_window"), \
             patch.object(win32gui,"CreateWindow",return_value=17), \
             patch.object(win32gui,"EnumWindows"), patch.object(win32gui,"DestroyWindow") as close, \
             self.assertRaises(bg.IsolationError):
            with bg.desktop_marker():
                self.fail("must stop before editor startup")
        close.assert_called_once_with(17)

    def test_probe_failure_is_not_ordinary_status(self):
        with patch.object(bg,"isolation_probe",side_effect=bg.IsolationError("unsafe")), \
             patch.object(server.subprocess,"run") as probe:
            status=server.gt_status(isolation_probe=True)
        self.assertFalse(status["ok"] or status["retryable"] or status["foreground_allowed"])
        self.assertEqual(status["error_code"],"ISOLATION_BLOCKED")
        probe.assert_not_called()

    def test_old_desktop_worker_rejected_before_dispatch(self):
        tag="GTMCP_"+"a"*32
        with patch.object(bg,"location",return_value=("WinSta0",tag)), \
             patch.object(bg,"start_editor") as spawn, self.assertRaises(bg.IsolationError):
            bg._worker(None,tag)
        spawn.assert_not_called()

    def test_reject_default_and_shared_clipboard(self):
        tag = 'GTMCP_'+'b'*32
        with patch.dict(os.environ,GT_MCP_STATION=tag):
            with patch.object(bg,'location',return_value=('WinSta0','Default')):
                with self.assertRaises(RuntimeError):
                    bg.require_private()
            with patch.object(bg,"location",return_value=("WinSta0",tag)):
                for use_clipboard in (False,True):
                    with self.assertRaises(bg.IsolationError):
                        bg.require_private(clipboard=use_clipboard)
            with patch.object(bg,"location",return_value=(tag,"Work")), \
                 patch.object(bg,"station_visible",return_value=False), \
                 patch.object(bg,"non_input_desktop",return_value=True), \
                 patch.object(bg,"_job_limits",return_value=0):
                bg.require_private(clipboard=True)
        for allow in (True,False):
            with self.assertRaises(ValueError):
                server.gt_open_copy("source.GTX","new.GTX",allow)

    def test_unsafe_worker_fails_before_creating_any_process(self):
        tag = "GTMCP_"+"c"*32
        with patch.dict(os.environ,GT_MCP_STATION=tag), patch.object(bg.proc,"CreateProcess") as start:
            for location,visible,non_input in [
                (("WinSta0",tag),False,True), ((tag,"Default"),False,True),
                ((tag,"Work"),True,True), ((tag,"Work"),False,False)]:
                with patch.object(bg,"location",return_value=location), \
                     patch.object(bg,"station_visible",return_value=visible), \
                     patch.object(bg,"non_input_desktop",return_value=non_input), \
                     self.assertRaises(bg.IsolationError):
                    bg.start_editor("unused.exe")
            start.assert_not_called()

    def test_desktop_and_job_must_match_before_resume(self):
        self.enterContext(patch.object(bg,"offline_only",return_value=False))
        tag="GTMCP_"+"d"*32
        from unittest.mock import Mock
        handle,thread=Mock(),Mock()
        with patch.object(bg,"require_private",return_value=tag), \
             patch.object(bg.proc,"CreateProcess",return_value=(handle,thread,11,12)) as spawn, \
             patch.object(bg,"_job_limits",side_effect=bg.IsolationError("wrong job")), \
             patch.object(bg.proc,"ResumeThread") as resume, patch.object(bg.api,"TerminateProcess") as kill:
            with self.assertRaises(bg.IsolationError):
                bg.start_editor("unused.exe")
            self.assertEqual(spawn.call_args.args[-1].lpDesktop,tag+"\\Work")
            self.assertTrue(spawn.call_args.args[5]&bg.wc.CREATE_SUSPENDED)
            resume.assert_not_called()
            kill.assert_called_once_with(handle,1)

    def test_evidence_must_exclude_input_station(self):
        proof=mock_proof(False)
        bg.check_proof(proof,False)
        for key,value in (("station","WinSta0"),("policy",None),("desktop","Default"),
                          ("station_visible",True),("input_desktop",True),("job_verified",False),
                          ("private_clipboard",True),("foreground_fallback",True)):
            with self.subTest(key=key), self.assertRaises(bg.IsolationError):
                bg.check_proof(dict(proof,**{key:value}),False)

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
        self.enterContext(patch.object(bg,'supervisor_session',return_value=(0,0)))
        self.enterContext(patch.object(bg.InputGuard,'sample'))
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
    def fake(self,folder,station,*,monitor=None):
        try:
            params=json.loads((folder/'in.json').read_text('utf8'))['params']
            stage=Path(params['output'])
            self.assertNotEqual(stage,self.target)
            stage.write_bytes(b'edited')
            data=dict(isolation=mock_proof(station),output=str(stage),source_sha256=digest(self.p.read_bytes()),sha256=digest(b'edited'))
            (folder/'out.json').write_text(json.dumps(dict(result=data)))
            yield 42
        finally:
            self.job_done = True

    def waited(self,h,ms):
        return bg.wc.WAIT_TIMEOUT if h==42 else bg.wc.WAIT_OBJECT_0

    async def test_stop_on_unobservable_desktop_before_start_and_publication(self):
        with patch.object(bg,'supervisor_session',side_effect=bg.IsolationError('locked')), \
             patch.object(bg,'_job') as worker,self.assertRaises(bg.IsolationError):
            await bg.execute('gt_gtx_edit',self.args)
        worker.assert_not_called()
        wait=bg.event.WaitForSingleObject
        with patch.object(bg,'_job',self.fake), \
             patch.object(bg.event,'WaitForSingleObject',side_effect=lambda h,t: bg.wc.WAIT_OBJECT_0 if h==42 else wait(h,t)), \
             patch.object(bg.proc,'GetExitCodeProcess',return_value=0), \
             patch.object(bg,'supervisor_session',side_effect=[(0,0)]*3+[bg.IsolationError('locked')]), \
             self.assertRaises(bg.IsolationError):
            await bg.execute('gt_gtx_edit',self.args)
        self.assertTrue(self.job_done)
        self.assertFalse(self.target.exists())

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
        def corrupted(folder,station,*,monitor=None):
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
        def batch(folder,station,*,monitor=None):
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
