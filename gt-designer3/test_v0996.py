"""GTY new-object regression. No real editor, project or captured clipboard payload."""
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import patch
import struct

import gt_builder as b
from gt_contracts import native_constraints
import gt_fresh as fresh
import server
from test_v0995 import plan, value


def switch(**changes):
    return dict(dict(kind="画面切换开关", target="B-1", x=80, y=46, text="首页"), **changes)


def blank(item):
    # Synthetic field layout only. Deliberately contains no real object data.
    raw = bytearray(24000)
    if item.kind == "画面切换开关":
        name, klass, screen, ident = b"CGTDSwitch", 1001, 57, 87
        width, coords = 80, [91]
        struct.pack_into("<4s5I", raw, 10473, b"\xff\xfe\xff\0",0,0,1,0,0xffffffff)
        raw[2729:2739] = b"\xff\xfe\xff\x03b\0i\0d\0"
        for pos in (15347, 15754):
            struct.pack_into("<III", raw, pos, 261, 16, 100)
        for pos in (15253, 15281):
            struct.pack_into("<II4s", raw, pos-8, 1, 1, b"\xff\xfe\xff\0")
    else:
        numeric = item.kind.startswith("数值")
        if numeric:
            name, klass, screen, ident = b"CGTDNumDisp", 1000, 58, 88
            width, coords = 280, [12315, 12437]
            io, font, addr, flag = 120, 188, 359, 495
        else:
            name, klass, screen, ident = b"CGTDAsciiDispIp", 1000, 586, 616
            width, coords = 240, [106, 248]
            io, font, addr, flag = 302, 303, 450, 568
        raw[io] = int(item.kind.endswith("输入"))
        struct.pack_into("<III", raw, font, 251, 80, 100)
        raw[addr-16:addr-12] = b"\xff\xfe\xff\0"
        struct.pack_into("<I", raw, addr+12, 105 if numeric else 117)
        raw[flag-8:flag] = b"\xff\xfe\xff\0" + b"\xff"*4
    header = bytes.fromhex("fffeff05") + "1.411".encode("utf-16le") + bytes.fromhex("0100ffff")
    raw[9:31+len(name)] = header + struct.pack("<HH", klass, len(name)) + name
    struct.pack_into("<I4s", raw, screen, 1, b"\xff\xfe\xff\0")
    raw[ident-14:ident] = bytes.fromhex("fffeff00fffeff03320037003300")
    struct.pack_into("<I", raw, ident, 10000)
    for p in coords:
        struct.pack_into("<4i", raw, p, item.x, item.y, item.x+width-1, item.y+79)
    return raw, (item.x, item.y, width, 80)


class FreshTests(TestCase):
    def test_header_and_input_mode(self):
        for kind in fresh._DATA:
            i = b.Item(**value(kind))
            raw, box = blank(i)
            numeric = kind.startswith("数值")
            for p in [9, 22, 23, 27, 31, 58 if numeric else 586, 87 if numeric else 615,
                      120 if numeric else 302, 188 if numeric else 303, 359 if numeric else 450,
                      495 if numeric else 568, 12315 if numeric else 248, 12437 if numeric else 106]:
                changed = raw.copy()
                changed[p] ^= 1
                with self.subTest(kind=kind, offset=p), self.assertRaises(ValueError):
                    fresh.data_payload(changed, "B-1", box, i, "UD明朝", "iQ-F")

    def test_declared_address_only(self):
        for kind in fresh._DATA:
            for number in (0, 100, 1206, 7999):
                i = b.Item(**value(kind, "D"+str(number)))
                raw, box = blank(i)
                result = fresh.data_payload(bytes(raw), "B-1", box, i, "UD明朝", "iQ-F")
                f, a, t = (188, 359, 495) if kind.startswith("数值") else (303, 450, 568)
                struct.pack_into("<I", raw, f, 252)
                struct.pack_into("<III", raw, a, number*16, 0, 0x8083)
                struct.pack_into("<H", raw, t, 2)
                self.assertEqual(result, bytes(raw))

    def test_reject_wrong_scope(self):
        i = b.Item(**value())
        raw, box = blank(i)
        for screen, device, font, plc in [("W-1","D1","UD明朝","iQ-F"), ("B-1","GD1","UD明朝","iQ-F"),
                ("B-1","D8000","UD明朝","iQ-F"), ("B-1","D10","UDP明朝","iQ-F"), ("B-1","D10","UD明朝","MX")]:
            with self.assertRaises(ValueError):
                fresh.data_payload(raw, screen, box, i.model_copy(update={"device":device}), font, plc)
        with self.assertRaises(ValueError):
            fresh.data_payload(raw, "B-1", box, i.model_copy(update={"x":i.x+2}), "UD明朝", "iQ-F")

    def test_linked_labels(self):
        i = b.Item(**switch(text="手动操作"))
        raw, box = blank(i)
        encoded = i.text.encode("utf-16le")
        result = fresh.switch_payload(raw, "B-1", box, i, "UDP明朝")
        self.assertEqual(result.count(encoded), 2)
        for offset in (15347,15754):
            self.assertEqual(struct.unpack_from("<I", result, offset+len(encoded)*2)[0], 262)
        for p in [27,57,91,2729,15253,15284,15347,15754]:
            changed = raw.copy()
            changed[p] ^= 1
            with self.assertRaises(ValueError):
                fresh.switch_payload(changed, "B-1", box, i, "UDP明朝")
        with self.assertRaises(ValueError):
            fresh.switch_payload(raw, "B-1", box, i.model_copy(update={"target":"B-2"}), "UDP明朝")

    def test_require_both_states_and_fixed_target(self):
        i = b.Item(**switch())
        props = {"字体":"UDP明朝","文本(中)":i.text}
        on = dict(props, 种类="条件 ON")
        fields = dict(props, 种类="画面切换开关 [条件 OFF]", 切换目标指定="固定值", 子记录=[on])
        fields["OFF=ON"]="有"
        fresh.verify_switch(i, fields)
        for changed in (dict(fields,子记录=[]),dict(fields,切换目标指定="软元件"),
                        dict(fields,子记录=[dict(on,字体="UD明朝")]),dict(fields,子记录=[dict(on,**{"文本(中)":"错"})])):
            with self.assertRaises(ValueError):
                fresh.verify_switch(i, changed)

    def test_routing(self):
        for entry in [switch(),*(value(k,font="UD明朝") for k in fresh._DATA)]:
            p = plan(entry)
            self.assertTrue(b.needs_private_clipboard(p))
            self.assertFalse(native_constraints(p))
            p.pages[0].title="已命名"
            self.assertFalse(b.needs_private_clipboard(p))
        limits=native_constraints(plan(switch(target="B-10"),pages=[dict(screen="B-10",items=[switch()])]))
        self.assertEqual({l["reason"] for l in limits},{"basic_page_confirmation","switch_text_tab"})

    def test_compare_actual_size_and_switch(self):
        from gt_contracts import compare_rows
        p = plan(switch(width=320,height=96))
        fields = {"X坐标":"80","Y坐标":"46","宽度":"315","高度":"96","字体":"UDP明朝",
                  "文本(中)":"首页","画面编号":"10","切换目标指定":"固定值","切换画面种类":"基本",
                  "OFF=ON":"有","种类":"画面切换开关 [条件 OFF]"}
        row = dict(row=8,id="10",screen="B-1",kind="画面切换开关",fields=fields)
        result = compare_rows(p,[row])
        self.assertEqual({c["field"] for c in result["checks"] if c["status"]=="mismatch"},
                         {"width","target_number","states"})
        self.assertEqual(result["counts"]["unknown"],1)
        self.assertFalse(result["delivery_ready"])
        fields.update(宽度="320",画面编号="1",子记录=[{"种类":"条件 ON","字体":"UDP明朝","文本(中)":"首页"}])
        self.assertEqual(set(compare_rows(p,[row])["counts"]),{"matched"})


class ExposureTests(IsolatedAsyncioTestCase):
    async def test_new_controls_preflight(self):
        build=server.app._tool_manager.get_tool("gt_build").fn
        p=plan(value("数值输入",font="UD明朝"),switch())
        with patch("gt_background.session_readiness",return_value=True), \
             patch("gt_background.offline_only",return_value=False), patch("gt_build_jobs.run") as start:
            result=await build(plan=p)
            self.assertTrue(result["ready"] and result["executable"])
            self.assertEqual(result["native_limits"],[])
            self.assertEqual(result["next_args"]["plan"]["pages"][0]["items"][0]["font"],"UD明朝")
            p.plc="MX"
            rejected=await build(plan=p)
            self.assertFalse(rejected["executable"])
            self.assertNotIn("next_args",rejected)
            start.assert_not_called()

    async def test_internal_limit_before_job(self):
        import gt_background as bg
        with patch("gt_background._job") as start:
            with self.assertRaisesRegex(ValueError, "basic_page_confirmation"):
                await bg.execute("gt_build",dict(plan=plan(switch(),pages=[dict(screen="B-10",items=[switch()])])))
            start.assert_not_called()
