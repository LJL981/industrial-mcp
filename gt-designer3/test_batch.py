from copy import deepcopy
import unittest
from unittest.mock import Mock, patch
import win32con as wc

from gt_batch import prepare, Placement, _submit, _wait_rect
from gt_identity import review, verify_layout


def obj(n=10001, x=5, page='B-1', device='M3', kind='开关'):
    props = dict(画面=page,种类=kind,对象ID=str(n),动作设置='点动',监视软元件=device,
                 X坐标=str(x),Y坐标='10',宽度='30',高度='20',
                 子记录=[dict(row=5,种类='条件 ON',文本颜色='红',偏置软元件='D20')])
    return dict(screen=page,kind=kind,id=str(n),fields=props)


def move(**kwargs):
    return Placement(**dict(dict(screen='B-1',id=10001,before=(5,10,30,20),after=(60,10,30,20)),**kwargs))


class BatchTiming(unittest.TestCase):
    @patch('win32gui.IsWindowEnabled',return_value=True)
    def test_one_group_shrinks_first_and_skips_unchanged(self, enabled):
        w=Mock()
        _submit(w,[11,12,13,14],move(after=(777,10,22,28)))
        events=[c.args for c in w.post.call_args_list]
        self.assertEqual([h for h,msg,k,_ in events if msg==wc.WM_KEYDOWN and k==wc.VK_RETURN],
                         [13,11,14])
        self.assertNotIn(12,[e[0] for e in events])
        for handle,expected in [(13,'22'),(11,'777'),(14,'28')]:
            self.assertEqual(''.join(chr(k) for h,msg,k,_ in events if h==handle and msg==wc.WM_CHAR),
                             expected)

    @patch('win32gui.IsWindowEnabled',side_effect=lambda h:h!=12)
    def test_disabled_field_rejected_before_first_write(self, enabled):
        w=Mock()
        with self.assertRaises(ValueError):
            _submit(w,[11,12,13,14],move(after=(7,8,30,20)))
        w.post.assert_not_called()

    @patch('gt_batch.time.sleep')
    def test_transient_match_does_not_complete(self, sleep):
        expected=('10','20','30','40')
        read=Mock(side_effect=[expected,('5','20','30','40'),expected,expected])
        _wait_rect(read,expected,'B-1')
        self.assertEqual(read.call_count,4)

    def test_reject_partial_update_without_replaying(self):
        with self.assertRaisesRegex(ValueError,'B-1 对象 11'):
            _wait_rect(lambda:('10','20','15','40'),('10','20','30','40'),'B-1 对象 11',seconds=0)


class Identity(unittest.TestCase):
    def test_swap_reuse_on_page_only(self):
        a = [obj(),obj(10002,60,device='M4'),obj(page='B-2')]
        b = [obj(10002),obj(10001,60,device='M4'),obj(page='B-2')]
        out = review(a,b)
        self.assertEqual((out['matched'],out['renumbered'],out['reused']),(3,2,2))
        with self.assertRaises(ValueError):
            verify_layout(a,b,{})

    def test_duplicates_require_exact_unique_geometry(self):
        before = [obj(),obj(10002,60)]
        self.assertTrue(review(before,before)['same_ids'])
        self.assertFalse(review(before,[obj(),obj(10002,61)])['same_ids'])
        with self.assertRaises(ValueError):
            review(before,[obj(),obj()])

    def test_subrows_and_style_are_protected(self):
        for field in ('偏置软元件','文本颜色'):
            b = obj()
            b['fields']['子记录'][0][field]='变化'
            with self.assertRaises(ValueError):
                verify_layout([obj()],[b],{})
        b = obj()
        b['fields']['子记录'][0]['row']=9
        self.assertTrue(review([obj()],[b])['same_ids'])
        self.assertEqual(verify_layout([obj()],[b],{})['renumbered'],0)

    def test_comment_reference_reuse_with_identical_label(self):
        a,b=obj(),obj()
        a['fields']['注释号']='1'
        b['fields']['注释号']='2'
        result=review([a],[b])
        self.assertFalse(result['same_ids'])
        self.assertEqual(result['reused'],1)

    def test_unchanged_id_does_not_hide_unplanned_drawings(self):
        with self.assertRaises(ValueError):
            verify_layout([obj()],[obj(),obj('',kind='矩形')],{})

    def test_window_dimensions_disclosed(self):
        a = obj('',kind='画面调用')
        a['fields'].update(画面种类='窗口画面',画面编号='3')
        b = deepcopy(a)
        b['fields'].update(宽度='1',高度='1')
        self.assertEqual(len(verify_layout([obj(),a],[obj(),b],{})['review_sizes']),1)
        b['fields']['画面编号']='4'
        with self.assertRaises(ValueError):
            verify_layout([obj(),a],[obj(),b],{})

    def test_layout_preserves_every_other_field(self):
        tasks,targets = prepare([obj()],[move()],800,480)
        self.assertEqual(len(tasks),1)
        self.assertEqual(verify_layout([obj()],[obj(x=60)],targets)['controls'],1)
        self.assertFalse(prepare([obj(x=60)],[move()],800,480)[0])
        for b in [obj(),obj(x=61),obj(x=60,device='M9')]:
            with self.assertRaises(ValueError):
                verify_layout([obj()],[b],targets)

    def test_stale_or_ambiguous_plan(self):
        for items in ([obj(x=6)],[obj(),obj(10002)],[obj(),obj(10002,60)]):
            with self.assertRaises(ValueError):
                prepare(items,[move()],800,480)
        with self.assertRaises(ValueError):
            prepare([obj()],[move(),move()],800,480)

    def test_outside_panel(self):
        c = move(before=(771,10,30,20))
        self.assertTrue(prepare([obj(x=771,kind='画面切换开关')],[c],800,480)[0])
        for i,plan in [(obj(x=771),c),(obj(),move(after=(771,10,30,20))),
                       (obj(x=850),move(before=(850,10,30,20)))]:
            with self.assertRaises(ValueError):
                prepare([i],[plan],800,480)
