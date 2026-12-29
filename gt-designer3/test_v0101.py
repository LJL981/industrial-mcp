"""Offline monitor, build journal, supervision and lookup tests. No editor."""
import json
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import patch
from uuid import uuid4

import gt_background as bg
import gt_build_trace as stages
import gt_build_jobs as jobs
import gt_diagnostics as diag
import server
from test_v0995 import plan,txt


def frame(t=1, owner=0, capture=0, pos=(341,517), end=None):
    return (t,dict(foreground=7,capture=0,cursor=pos,clipboard=9,clip=(1,2,3,4)),
            (owner,capture),t if end is None else end)


class Guard(TestCase):
    def sample(self,*samples):
        self.enterContext(patch.object(bg,"_sample_input",side_effect=samples))
        self.enterContext(patch.object(bg,"_members",return_value={42}))
        g=bg.InputGuard()
        self.assertEqual(g.report()['coverage'],'no_samples')
        g.attach(100)
        return g

    def test_no_input_and_user_input(self):
        m=self.sample(frame(),frame(),frame(3,pos=(19,43)),frame(3,end=4))
        self.assertEqual(m.report()['coverage'],'baseline_only')
        m.sample()
        self.assertEqual(m.report()['coverage'],'no_input_observed')
        m.sample()
        m.sample()
        self.assertEqual(m.report()['coverage'],'input_observed')
        self.assertEqual((m.samples,m.input_intervals,m.split_samples),(4,2,1))
        self.assertIsNone(m.stop)

    def test_unknown_motion_without_input(self):
        m=self.sample(frame(),frame(pos=(339,520)))
        with self.assertRaisesRegex(bg.IsolationError,"cursor"):m.sample()
        self.assertEqual(m.stop['cursor_delta'],[-2,3])
        self.assertNotIn('341',str(m.stop['cursor_delta']))
        self.assertNotIn('foreground',m.stop['changed'])
        self.assertEqual(m.stop['reason'],'unattributed_change')
        self.assertFalse(m.stop['concurrent_input'])

    def test_owned_even_during_input(self):
        for key in ['owner','capture']:
            m=self.sample(frame(),frame(3,**{key:42}))
            with self.assertRaises(bg.IsolationError):m.sample()
            self.assertEqual(m.stop['reason'],'job_window')
            self.assertTrue(m.stop['concurrent_input'])

    def test_coverage_lost(self):
        m=self.sample(frame(),OSError('unavailable'))
        with self.assertRaises(bg.IsolationError):m.sample()
        self.assertEqual(m.stop['reason'],'sample_unavailable')

    def test_two_pixel_shift_is_still_a_stop_even_after_input(self):
        m=self.sample(frame(),frame(2,pos=(400,300)),frame(2,pos=(402,300)))
        m.sample()
        with self.assertRaises(bg.IsolationError):m.sample()
        self.assertEqual(m.stop["cursor_delta"],[2,0])
        self.assertIn("last_input_interval_age_ms",m.stop)
        with patch.object(bg,"_suspension",None),patch.object(bg,"_spawn") as spawn:
            bg._record_stop(m)
            self.assertEqual(bg.isolation_suspension(),"unattributed_change")
            self.assertFalse(bg.session_readiness())
            with self.assertRaises(bg.IsolationError),bg._job(None,True):pass
            spawn.assert_not_called()

    def test_job_drain_failure_holds_native_execution(self):
        m=bg.InputGuard()
        m.drained=False
        with patch.object(bg,"_suspension",None),patch.object(bg.job,"TerminateJobObject") as stop, \
             patch.object(bg.job,"QueryInformationJobObject",return_value={"ActiveProcesses":2}), \
             patch.object(bg.time,"monotonic",side_effect=[1,5]):
            with self.assertRaises(bg.IsolationCleanupError):bg._drain_job(77)
            stop.assert_called_once_with(77,1)
            bg._record_stop(m)
            self.assertEqual(bg.isolation_suspension(),"job_not_drained")
            with self.assertRaises(bg.IsolationError):bg.supervisor_session()

    def test_worker_cannot_use_unshielded_job(self):
        with patch.object(bg.job,'OpenJobObject'),patch.object(bg.job,'IsProcessInJob',return_value=True), \
             patch.object(bg.job,'QueryInformationJobObject',return_value=dict(UIRestrictionsClass=bg.UI_LIMITS)):
            with self.assertRaises(bg.IsolationError):bg._job_limits('ignored')

    def test_new_object_owner_and_payload_checked_before_command(self):
        from unittest.mock import MagicMock
        import gt_patch
        w=MagicMock()
        w.h=55
        w.guard.return_value=56
        with patch.object(gt_patch,"require_private") as guard,patch.object(gt_patch,"_clipboard"), \
             patch.object(gt_patch,"_write"),patch.object(gt_patch,"gui") as ui, \
             patch.object(gt_patch,"cb") as cb,patch.object(gt_patch.time,"sleep"):
            ui.CreateWindow.return_value=77
            cb.GetClipboardOwner.return_value=77
            cb.GetClipboardData.return_value=b"bad"
            with self.assertRaises(ValueError):gt_patch.paste(w,b"blob",fresh=True)
            guard.assert_called_with(clipboard=True)
            w.send_command.assert_not_called()
            ui.DestroyWindow.assert_called_once_with(77)
            cb.GetClipboardData.return_value=b"blob"
            with patch("layout_gt.geometry",return_value=[""]*4):
                gt_patch.paste(w,b"blob",fresh=True)
            self.assertEqual(w.post.call_args_list[0].args,(55,gt_patch.wc.WM_COMMAND,0xE125,0))
            self.assertEqual(w.post.call_count,3)
            self.assertEqual(ui.DestroyWindow.call_count,2)

    def test_worker_journal(self):
        with TemporaryDirectory() as d,patch.dict(stages._state,{},clear=True), \
                patch.dict(os.environ,GT_MCP_JOURNAL=str(Path(d)/'mru.jsonl')):
            stages.begin()
            stages.phase('wizard')
            stages.editor_started()
            stages.phase('reference','B-2')
            stages.phase('renumber','B-2')
            s=stages.read_stage(Path(d))
            self.assertEqual(s['editor_starts'],1)
            self.assertEqual(s['current'],dict(stage='renumber',screen='B-2'))
            self.assertEqual(s['last_completed'],dict(stage='reference',screen='B-2'))
            s['current']['screen']='foreign text'
            (Path(d)/'build-stage.json').write_text(json.dumps(s),'utf8')
            self.assertEqual(stages.read_stage(Path(d)),{})


class Jobs(IsolatedAsyncioTestCase):
    async def test_monitor_failure_retains_phase_and_cleanup(self):
        folder=Path(self.enterContext(TemporaryDirectory()))
        dest=folder/'absent'
        self.enterContext(patch.dict(os.environ,LOCALAPPDATA=str(folder)))
        self.enterContext(patch('layout_gt.editor'))
        self.enterContext(patch.object(bg,'supervisor_session',return_value=(0,0)))
        self.enterContext(patch.object(bg,'_members',return_value={42}))
        self.enterContext(patch.object(bg,'_sample_input',side_effect=[frame(),frame(pos=(335,519))]))
        self.enterContext(patch.object(bg,'JOB_LOCK','Local\\GTTest_'+uuid4().hex))
        self.enterContext(patch.dict(stages._state,{},clear=True))
        @contextmanager
        def fake(directory,clipboard,*,monitor):
            with patch.dict(os.environ,GT_MCP_JOURNAL=str(directory/'journal')):
                monitor.attach(111)
                stages.begin()
                stages.phase('wizard')
                stages.editor_started()
                stages.phase('reference','B-10')
                try:
                    monitor.sample()
                    yield 33
                finally:
                    monitor.drained=True
        tid='B'+uuid4().hex[:24]
        with patch.object(bg,'_job',fake),patch.object(bg,'_publish') as publish:
            r=await jobs.run(plan(txt()),str(dest),tid,False,None,20)
            publish.assert_not_called()
        self.assertFalse(dest.exists())
        self.assertEqual(r['error_code'],'ISOLATION_BLOCKED')
        trace=r['build_trace']
        self.assertFalse(trace['published'])
        self.assertEqual(trace['temporary_cleanup'],'removed')
        w=trace['workers'][0]
        self.assertEqual(w['last_completed']['stage'],'wizard')
        self.assertTrue(w['monitor']['job_drained'])
        self.assertEqual(w['monitor']['first_anomaly']['cursor_delta'],[-6,2])
        fn=server.app._tool_manager.get_tool("gt_task").fn
        again=await fn(task_id=tid)
        self.assertEqual(again['incident_id'],r['incident_id'])
        self.assertEqual(again['build_trace'],trace)
        self.assertEqual(diag.outcome(again),'FAILED_TASK_LOOKUP')
        stats={}
        for name,x in [('gt_build',r),('gt_task',again),('gt_task',again),('gt_build',r)]:
            diag._count(stats,name,0,diag.outcome(x),x)
        self.assertEqual(stats['gt_build']['build_isolation_events'],1)
        self.assertEqual(stats['gt_task']['failed_task_lookups'],2)
        self.assertEqual(stats['gt_task']['isolation_stops'],0)
