"""New objects only, on a verified, disposable GTY 1.411 canvas."""
import re
import struct
from gt_checks import require

_DATA = ("数值输入", "数值显示", "字符串输入", "字符串显示")
_D = re.compile(r"D(?:0|[1-9][0-9]{0,2}|[1-7][0-9]{3})")
_HEADER = b"\xff\xfe\xff\x05" + "1.411".encode("utf-16le") + b"\x01\x00\xff\xff"
_EMPTY = b"\xff\xfe\xff\x00"


def model_marker(model):
    code = {"GT37**-X":"272","GT37**-WX":"273"}.get(model)
    require(code is not None, "没有该机型的原生新对象标识证据")
    return _EMPTY + b"\xff\xfe\xff\x03" + code.encode("utf-16le")


def capability():
    return dict(model="GT37**-WX", plc="iQ-F", screen="B-1", title="",
                data_kinds=list(_DATA), data_font="UD明朝", address="D0-D7999",
                format="vendor_default", switch_font="UDP明朝", fixed_target="B-1",
                number_display=dict(kind="数值显示",int16=True,real=dict(display_only=True,decimals=[0,2]),
                                    word_order_verified=False,events_verified=False),
                numeric_input=dict(scope="page_creation",input_configuration="permit_and_notify",
                    format="REAL",decimals=2,enabled_bit="ON",complete_bit="ON",completion_source="got_event",
                    ack_verified=False,interlock_verified=False),
                string_controls=dict(character_code="Unicode",display_digits=6,protocol_verified=False,
                                     direct_layout=dict(encoding="utf-16-le",offset_words=0,mapping="direct",
                                                        words="display_digits",termination_verified=False),
                                     explicit_digits=dict(kind="字符串显示",scope="page_creation",
                                                          interval=[1,64],words_per_digit=1,dimensions="explicit")),
                scope="new_objects_only", readback=["before_save", "cold_reopen"],
                empty_template=dict(models=["GT37**-X","GT37**-WX"],series=3000,plc="iQ-F",
                    screens="existing_basic_and_window", creates_pages=False,
                    controls=["文本","画面切换开关",*_DATA],clear_existing=False,
                    requires=["path","sha256","exact_inventory","zero_objects"]))


def supports(plan, page, item):
    """Only use the writer on the verified wizard or a checked empty page set."""
    from gt_formats import supported
    from gt_dynamic import direct_unicode
    if (plan.series != 3000 or plan.plc != "iQ-F" or not supported(item)
            or item.string_spec and not (plan.page_creation and direct_unicode(item))):
        return False
    if item.number_spec and item.number_spec.input_configuration and not plan.page_creation:
        return False
    if item.character_code and item.kind not in ("字符串显示","字符串输入"):
        return False
    if item.display_digits is not None and not (
            plan.page_creation and item.kind=="字符串显示" and item.character_code=="Unicode"
            and item.width and item.height and item.width%item.display_digits==0):
        return False
    if plan.checked_pages:
        if plan.model not in ("GT37**-X","GT37**-WX") or (
                not any(page is p for p in plan.pages) and page not in plan.pages):
            return False
    elif plan.model != "GT37**-WX" or page.screen != "B-1" or page.title:
        return False
    font = item.font or plan.font
    if item.kind in _DATA:
        return font == "UD明朝" and bool(_D.fullmatch(item.device))
    return (item.kind == "画面切换开关" and font == "UDP明朝"
            and (item.target in {p.screen for p in plan.pages} if plan.checked_pages else item.target == "B-1"))


def verify_switch(item, fields):
    states = fields.get("子记录", [])
    require(fields.get("切换目标指定") == "固定值" and fields.get("OFF=ON") == "有"
            and fields.get("种类") == "画面切换开关 [条件 OFF]" and len(states) == 1
            and states[0].get("种类") == "条件 ON" and
            all(state.get("文本(中)", "") == item.text and state.get("字体") == "UDP明朝"
                for state in (fields, states[0])), "切换开关目标类型或两状态原厂回读不符")


def _u32(data, index):
    return struct.unpack_from("<I", data, index)[0]


def page_shift(raw, screen, page, title):
    """MFC stores the source title inline before the B/W discriminator."""
    require(re.fullmatch(r"[BW]-[1-9][0-9]{0,3}", screen) and len(raw) >= page+12,
            "页面类型或编号不符")
    count = raw[page+7]
    delta = count*2
    require(count <= 48 and len(raw) >= page+delta+12
            and _u32(raw, page) == int(screen[2:])
            and raw[page+4:page+7] == _EMPTY[:3]
            and (title is None or raw[page+8:page+8+delta] == title.encode("utf-16le"))
            and _u32(raw, page+8+delta) == int(screen.startswith("W-")),
            "原厂对象来源画面编号、标题或种类不符")
    return delta


def _source(raw, screen, kind, ident, name, page, object_id, minimum, title, model):
    header = _HEADER + struct.pack("<HH", ident, len(name)) + name
    require(len(raw) >= minimum and raw[9:9+len(header)] == header,
            f"{kind} 原厂版本、对象数或类型不符")
    require(title is not None or screen == "B-1", "多画面需要明确标题")
    delta = page_shift(raw, screen, page, title or "")
    object_id += delta
    marker = model_marker(model)
    require(len(raw) >= minimum + delta and raw[object_id-len(marker):object_id] == marker
            and 10000 <= _u32(raw, object_id) < 65536, f"{kind} 对象标识不符")
    return delta


def _location(raw, item, box, offset, width, height):
    x, y = box[:2]
    # The editor may snap the initial gesture by one pixel. The selection
    # and the native rectangle must agree exactly before toolbar correction.
    require(abs(x-item.x) <= 1 and abs(y-item.y) <= 1 and tuple(box[2:]) == (width, height) and
            struct.unpack_from("<4i", raw, offset) == (x, y, x+width-1, y+height-1),
            f"{item.kind} 选择框与原厂默认对象位置不符")


def data_payload(raw, screen, box, item, font, plc, *, title=None, model="GT37**-WX"):
    """Apply a D address and a font to an untouched default data control."""
    kind = item.kind
    from gt_formats import supported
    require(kind in _DATA and plc == "iQ-F" and font == "UD明朝"
            and not item.string_spec and supported(item)
            and _D.fullmatch(item.device), "原生数据控件参数未适配")
    numeric = kind.startswith("数值")
    if numeric:
        delta = _source(raw, screen, kind, 1000, b"CGTDNumDisp", 58, 88, 12518, title, model)
        _location(raw, item, box, 12315+delta, 280, 80)
        _location(raw, item, box, 12437+delta, 280, 80)
        font_at, device, flag, io = 188+delta, 359+delta, 495+delta, 120+delta
    else:
        _source(raw, screen, kind, 1000, b"CGTDAsciiDispIp", 586, 616, 8285, title, model)
        _location(raw, item, box, 248, 240, 80)
        _location(raw, item, box, 106, 240, 80)
        font_at, device, flag, io = 303, 450, 568, 302
    require(raw[io] == int(kind.endswith("输入")) and
            struct.unpack_from("<III", raw, font_at) == (251, 80, 100) and
            raw[device-16:device] == _EMPTY + bytes(12) and
            raw[device:device+12] == bytes(12) and _u32(raw, device+12) == (105 if numeric else 117)
            and raw[flag-8:flag+2] == _EMPTY + b"\xff"*4 + bytes(2),
            f"{kind} 默认输入模式、字族或软元件结构已变化")
    changed = bytearray(raw)
    struct.pack_into("<I", changed, font_at, 252)
    struct.pack_into("<III", changed, device, int(item.device[1:])*16, 0, 0x8083)
    struct.pack_into("<H", changed, flag, 2)
    return bytes(changed)


def apply(w, item, plan):
    """Do not load a saved template or accept any external object bytes."""
    import layout_gt as gt
    from gt_patch import grab, paste

    gt.require_private(clipboard=True)
    w.guard()
    page = gt.only([p for p in plan.pages if p.screen == w.screen])
    require(w.series == 3000 and gt.active_gt.current_page(w.h) == page.screen+":"+page.title
            and supports(plan, page, item),
            "原生新控件的工程或画面条件不符")
    box = tuple(map(int, gt.geometry(w.h)))
    font = item.font or plan.font
    raw = grab(w, w.screen, cut=True, select=False)
    if item.kind in _DATA:
        blob = data_payload(raw, w.screen, box, item, font, plan.plc, title=page.title, model=plan.model)
        before = "UD黑体"
    else:
        blob = switch_payload(raw, w.screen, box, item, font, title=page.title, model=plan.model,
                              targets={p.screen for p in plan.pages} if plan.checked_pages else {"B-1"})
        before = "UDP黑体"
    paste(w, blob, fresh=True)
    gt.pause_until(lambda: gt.geometry(w.h) == list(map(str, box)), 2, interval=.04)
    return dict(screen=w.screen, x=item.x, y=item.y, kind=item.kind, before=before,
                requested=font, method="new_native_object", initial_box=list(box))


def switch_payload(raw, screen, box, item, font, *, title=None, targets=("B-1",), model="GT37**-WX"):
    require(item.kind == "画面切换开关" and item.target in targets and font == "UDP明朝"
            and re.fullmatch(r"[BW]-[1-9][0-9]{0,3}",item.target),
            "切换目标或字族未适配")
    delta = _source(raw, screen, item.kind, 1001, b"CGTDSwitch", 57, 87, 22528, title, model)
    _location(raw, item, box, 91+delta, 80, 80)
    require(raw[2729+delta:2739+delta] == b"\xff\xfe\xff\x03b\x00i\x00d\x00" and
            _u32(raw,379+delta) == 0 and
            raw[10473+delta:10497+delta] == _EMPTY + struct.pack("<5I",0,0,1,0,0xffffffff),
            "切换开关默认动作不符")
    encoded = item.text.encode("utf-16le")
    require(len(encoded) <= 240, "文本超过长度限制")
    changed = bytearray(raw)
    struct.pack_into("<I", changed, 379+delta, int(item.target.startswith("W-")))
    # This value controls the basic-screen destination only. For overlap
    # switches keep this field untouched and set the active grid row after paste.
    if item.target.startswith("B-"):
        struct.pack_into("<I", changed, 10485+delta, int(item.target[2:]))
    for off in (15347+delta, 15754+delta):
        require(struct.unpack_from("<III", raw, off) == (261, 16, 100),
                "开关状态字族已变化")
        struct.pack_into("<I", changed, off, 262)
    for off in (15281+delta, 15253+delta):
        require(raw[off-8:off+4] == struct.pack("<II",1,1) + _EMPTY, "开关状态文本非空")
        changed[off+3:off+4] = bytes([len(encoded)//2]) + encoded
    return bytes(changed)
