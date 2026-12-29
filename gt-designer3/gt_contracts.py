"""Engineering contracts for explicit control attributes. No GUI or device I/O."""
from __future__ import annotations
from typing import Literal
from collections import Counter
import math
import struct

from pydantic import BaseModel, ConfigDict, Field


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Overlay(Spec):
    configuration_only: bool = Field(False,description="仅验收新建工程的叠加窗口1通道和基本页位置，不得声明实际反馈字。")
    base: str = Field(pattern=r"^B-[1-9]\d{0,3}$")
    control_word: str
    feedback_word: str | None = None
    close_value: int = Field(ge=0, le=65535)
    targets: list[str] = Field(min_length=1, max_length=31)
    x: int = Field(default=0, ge=0)
    y: int = Field(default=0, ge=0)
    content_zone: list[int] | None = Field(None,min_length=4,max_length=4,
        description="窗口内绘图区域 [left,top,right,bottom)，不改变实际窗口尺寸。")


class StringSpec(Spec):
    words: int = Field(ge=1, le=1024,description="每项数据字数，含声明的终止符")
    offset_words: int = Field(0,ge=0,le=9999)
    reserved_words: int | None = Field(None,ge=1,le=10000)
    stride_words: int | None = Field(None,ge=1,le=10000)
    index_base: int = Field(0,ge=0,le=65535)
    encoding: Literal["utf-16-le", "gbk", "ascii"] | None = None
    termination: Literal["nul", "fixed"] | None = None
    mapping: Literal["direct", "indexed", "unconfirmed"] = "unconfirmed"
    index_word: str | None = None
    count: int = Field(default=1, ge=1, le=256)


class NumberSpec(Spec):
    input_configuration: Literal["permit_and_notify"] | None = Field(None,
        description="仅设置 REAL 输入、ON 中许可及写入结束位 ON。PLC 应答、量程、字序和取消另验。")
    format: Literal["int16", "uint16", "REAL"]
    display_only: bool = False
    word_order: Literal["low_first", "high_first"] | None = None
    decimals: int | None = Field(None, ge=0, le=9)
    minimum: float | None = None
    maximum: float | None = None
    enabled_bit: str | None = None
    complete_bit: str | None = None
    ack_bit: str | None = None
    cancel_bit: str | None = None
    completion_source: Literal["got_event","plc_signal","external"] | None = None
    timeout_ms: int | None = Field(None,ge=1,le=86400000)


class Frame(Spec):
    """Caller-supplied word snapshots, never commands to a PLC."""
    time_ms: int | None = Field(None,ge=0,le=2**53-1)
    base: str | None = Field(None,pattern=r"^B-[1-9][0-9]{0,3}$")
    words: dict[str, int] = Field(min_length=1, max_length=2048)
    bits: dict[str, bool] = Field(default_factory=dict, max_length=256)


def font_policy(series, kind):
    if series == 2000:
        return dict(supported=["轮廓黑体"], basis="adapter", editor="1.410.0.3")
    if kind.startswith(("数值", "字符串")):
        # Captured combo contents in the Chinese 1.411 default property page.
        # An observed entry is not necessarily implemented by the adapter.
        names = ["UD黑体", "UD明朝"]
        return dict(supported=names, editor="1.411.0.0", basis="observed_default_combo",
                    option_id=8664 if kind.startswith("数值") else 8552,
                    observed_options=names + (["7段字体"] if kind.startswith("数值") else []))
    return dict(supported=["微软雅黑", "UD黑体", "UD明朝", "UDP明朝"],
                editor="1.411.0.0", basis="adapter")


def capability_note(series):
    from gt_fresh import capability
    from gt_build_review import matrix
    from gt_page_creation import capability as creation_capability
    return dict(cold_readback="per_page_properties" if series==3000 else None,
                repeated_layouts=dict(min_items=3,max_items=100,max_gap=300,dispatch=False,
                                    member_comparison=True,copy_trial="source_export_and_batches",row_identity="page_id_and_geometry",scope="declared_geometry") if series==3000 else None,
                build_paths=matrix(series),fonts={k:font_policy(series,k) for k in ("文本","数值","字符串")},
                screen_switch=dict(channel="overlap_1",scope="project",before="GD101",control_word="D0-D7999",
                                   hidden_number=0,runtime_feedback_verified=False) if series==3000 else None,
                new_native_objects=capability() if series==3000 else None,
                page_creation=creation_capability() if series==3000 else None,
                evidence_receipt="offline_empty_template" if series==3000 else None,
                evidence_origins=["empty_template","wizard_reference","wizard_native"] if series==3000 else [],
                isolated_limits=(["basic_page_confirmation","window_page_confirmation","switch_text_tab","number_input_confirmation",
                                  "text_payload_basic_only"] if series==3000 else ["wizard_blocked"]),
                comparison=dict(dry_run_only=True,baseline="expanded_plan",match="screen_and_ordinal",
                    role_counts=True,window_stages=["before_save_windows","cold_windows"],
                    captures="png_size_and_sha256",reedit="object_csv",native_verified=False,
                    input_confirmation=dict(signals=["2-1.b4","1-1.b4"],user_id=[1,65535],
                        samples="raw_words",plc_ack_verified=False,dispatch=False) if series==3000 else None,
                    screen_scripts=dict(body="txt_sha256",stages=["before_save","cold_reopen"],
                        history="latest_8_words",dispatch=False) if series==3000 else None),
                dynamic_samples=dict(offset_words=True,stride_words=True,index_base=True,capacity="bytes",
                    unicode_capacity="monitored_words_and_display_half_cells",display_sample_orders=True,
                    real_events=["enabled","completion","ack","cancel","timeout"],time_unit="ms",online=False),
                overlays="preflight_and_word_trace",cross_page_touches="declared_bounds",
                overlay_configuration=dict(channel="superimpose_1",explicit="configuration_only",base_count=1,
                    close_value=0,control_word="D0-D7999",position=[0,0],feedback=False,
                    model="GT37**-WX",page_creation=True) if series==3000 else None,
                string_spec="preflight_and_word_trace",
                number_spec="see_new_native_objects" if series==3000 else "preflight_and_word_trace",
                advanced_native_write=False,
                cold_reopen_required=True)


def _device(address, plc, bit=False):
    import re
    from gt_builder import device_number
    if not isinstance(address, str) or not re.fullmatch(r"(?:GD|D|GB|M)(?:0|[1-9]\d{0,3})", address):
        raise ValueError("需要明确的 D/GD 字或 M/GB 位地址")
    return device_number(address, plc, bit)


def contract_review(plan):
    """Compile all declared address spans and collect independent capability gaps."""
    errors, spans, windows = [], [], []
    typed_count=0
    pages = {p.screen:p for p in plan.pages}
    occupied = {}
    bases = set()
    has_typed = any(i.string_spec or i.number_spec or i.character_code for p in plan.pages for i in p.items)
    loc = {}

    def issue(field, reason, status="invalid", **details):
        errors.append(dict(**loc, field=field, status=status, reason=reason,
                           stage="preflight", **details))

    def span(field, address, words, role, *, strict=True):
        try:
            code, start = _device(address, plan.plc)
            end = start + words - 1
            _device(code + str(end), plan.plc)
        except ValueError as exc:
            issue(field, str(exc), address=address)
            return
        entry = dict(**loc, field=field, start=address, end=code+str(end),
                     words=words, role=role)
        spans.append(entry)
        # Bound interval comparisons by the address space, not by the number of pairs.
        for word in range(start, end+1):
            key = (code, word)
            prev = occupied.get(key)
            if prev:
                other, previous_strict = prev
                if strict or previous_strict:
                    issue(field, "字区间重叠，须明确消除冲突", address=code+str(word), conflict=other)
                    break
        for word in range(start, end+1):
            occupied.setdefault((code,word), (entry, strict))

    if plan.screen_switch:
        span("screen_switch",plan.screen_switch.control_word,1,"project_overlap_1")
    for o in plan.overlays:
        loc = dict(screen=o.base, kind="overlay")
        if o.base not in pages or o.base in bases:
            issue("base","基本页缺失或重复")
        bases.add(o.base)
        span("control_word",o.control_word,1,"window_control")
        if o.feedback_word is not None:
            span("feedback_word",o.feedback_word,1,"window_feedback")
        elif not o.configuration_only:
            issue("feedback_word","未指定实际反馈字，无法核对请求与当前窗口","unknown")
        mapping = {str(o.close_value):None}
        for target in o.targets:
            page = pages.get(target)
            if not page or not target.startswith("W-") or target[2:] in mapping:
                issue("targets","目标窗口缺失、重复或与关闭值冲突",target=target)
                continue
            if (o.x + (page.width or plan.width) > plan.width or
                    o.y + (page.height or plan.height) > plan.height):
                issue("targets","窗口边界超出画布",target=target)
            if o.content_zone:
                a,b,c,d=o.content_zone
                if not (0<=a<c<=(page.width or plan.width) and 0<=b<d<=(page.height or plan.height)):
                    issue("content_zone","绘图区须为窗口内的非空矩形",target=target)
            mapping[target[2:]] = target
        windows.append(dict(**o.model_dump(),mapping=mapping,scope="basic_page",
                        configuration_verified=False,cold_verified=False,runtime_verified=False))
        from gt_overlay import supported
        if not supported(plan,o):
            issue("overlays", "仅支持显式单通道配置核验，尚未适配实际反馈，禁止改用静态调用",
                  "native_unavailable")

    for page in plan.pages:
        for index,i in enumerate(page.items,1):
            loc = dict(screen=page.screen, item=index, x=i.x, y=i.y, kind=i.kind)
            s, n = i.string_spec, i.number_spec
            from gt_dynamic import direct_unicode
            layout_supported=bool(plan.page_creation and direct_unicode(i))
            if i.character_code and not layout_supported:
                if s or n:
                    issue("character_code","原厂字符代码与独立协议声明不能混用")
                else:
                    typed_count+=1
                    span("character_code",i.device,i.display_digits or 6,
                         "unicode_positions" if i.display_digits else "unicode_six_positions")
                    continue
            if not s and not n:
                if i.device.startswith(("D","GD")) and (plan.overlays or has_typed or plan.screen_switch):
                    span("device",i.device,1,"base_only",strict=False)
                continue
            typed_count+=1
            if s:
                if not i.kind.startswith("字符串"):
                    issue("string_spec","只适用于字符串输入或显示")
                if not s.encoding or not s.termination or s.mapping=="unconfirmed":
                    issue("string_spec","编码、终止方式或映射未确认，预留长度不证明实际容量","unknown")
                from gt_dynamic import validate_layout
                if s.mapping=="indexed" and s.index_word:
                    span("index_word",s.index_word,1,"index")
                try:
                    space=validate_layout(s)
                    span("string_spec",i.device,space["span_words"],"string")
                except ValueError as exc:
                    issue("string_layout",str(exc))
                if not layout_supported:
                    issue("string_spec","字符串格式与编码的原厂写入及回读未确认","native_unavailable")
            if n:
                if not i.kind.startswith("数值"):
                    issue("number_spec","只适用于数值输入或显示")
                real = n.format=="REAL"
                span("number_spec",i.device,2 if real else 1,n.format)
                if n.display_only and (i.kind!="数值显示" or n.word_order or n.minimum is not None or n.maximum is not None):
                    issue("display_only","仅显示格式不能指定字序、量程或输入对象")
                from gt_numeric_input import supported as input_supported
                native_input=bool(plan.page_creation and input_supported(i))
                if n.input_configuration and not native_input:
                    issue("input_configuration","仅适配建页的两位小数实数输入、许可和结束通知，其他参数应单独声明核验")
                if real and not native_input and ((not n.display_only and not n.word_order) or n.decimals is None):
                    issue("number_spec","REAL 需要显式字序和小数位","unknown")
                if not real and n.word_order:
                    issue("word_order","单字不接受双字顺序")
                low, high = {"int16":(-32768,32767),"uint16":(0,65535),
                             "REAL":(-3.4028234663852886e38,3.4028234663852886e38)}[n.format]
                if (n.minimum is None)!=(n.maximum is None) or (
                        n.minimum is not None and not low<=n.minimum<=n.maximum<=high):
                    issue("range","量程须成对且在数据类型范围内")
                events=("enabled_bit","complete_bit","ack_bit","cancel_bit")
                bits=[getattr(n,k) for k in events if getattr(n,k) is not None]
                if (bits or n.completion_source or n.timeout_ms) and i.kind!="数值输入":
                    issue("events","显示对象不能声明输入事件")
                if i.kind=="数值输入" and not native_input:
                    fields=("minimum","maximum",*events[:3])
                    if real:
                        fields+=("word_order","decimals","completion_source","cancel_bit","timeout_ms")
                    for name in fields:
                        if getattr(n,name) is None:
                            issue("events","输入参数或事件来源未确认","unknown",attribute=name)
                if len(set(bits))!=len(bits):
                    issue("events","输入许可、完成、取消与应答位不能混用")
                for addr in bits:
                    try:
                        _device(addr,plan.plc,True)
                    except ValueError as exc:
                        issue("events",str(exc),address=addr)
                from gt_fresh import supports
                if not supports(plan,page,i):
                    issue("number_spec","该格式、字序、输入事件或机型组合缺少原厂写入证据","native_unavailable")
    return dict(blockers=errors, address_spans=spans, windows=windows,
                declared_controls=typed_count, contract_valid=not any(e["status"]=="invalid" for e in errors),
                attribute_counts=dict(Counter(e["status"] for e in errors)))


def _block(frame, address, size, plc, offset=0):
    code, start = _device(address,plc)
    _device(code+str(start+offset+size-1),plc)
    return [frame.words[code+str(start+offset+n)] for n in range(size)]


def _string(frame, item, plc):
    s=item.string_spec
    if not s.encoding or not s.termination or s.mapping=="unconfirmed":
        raise ValueError("未指定字符串协议")
    from gt_dynamic import validate_layout
    layout=validate_layout(s)
    raw_index=_block(frame,s.index_word,1,plc)[0] if s.mapping=="indexed" else 0
    index=raw_index-s.index_base
    if not 0<=index<s.count:
        raise ValueError("数组索引越界")
    offset=layout["stride_words"]*index+s.offset_words
    code,start=_device(item.device,plc)
    _device(code+str(start+layout["span_words"]-1),plc)
    block=_block(frame,item.device,s.words,plc,offset)
    data=struct.pack("<"+"H"*len(block),*block)
    width=2 if s.encoding=="utf-16-le" else 1
    if s.termination=="nul":
        end=next((i for i in range(0,len(data),width) if data[i:i+width]==bytes(width)),None)
        if end is None:
            raise ValueError("未找到对齐终止符")
        if any(data[end+width:]):
            raise ValueError("终止符后有残留数据")
        data=data[:end]
    return dict(text=data.decode(s.encoding,errors="strict"),index=index,raw_index=raw_index,
                first_word=code+str(start+offset),used_bytes=len(data),usable_bytes=layout["usable_bytes"])


def _number(frame,item,plc,*,sample_order=None):
    n=item.number_spec
    if n.format=="REAL":
        order=sample_order or n.word_order
        if not order:
            raise ValueError("未指定 REAL 字序")
        words=_block(frame,item.device,2,plc)
        if order=="high_first":
            words.reverse()
        value=struct.unpack("<f",struct.pack("<HH",*words))[0]
    else:
        value=_block(frame,item.device,1,plc)[0]
        if n.format=="int16" and value>=32768:
            value-=65536
    if not math.isfinite(value) or (n.minimum is not None and value<n.minimum) or (
            n.maximum is not None and value>n.maximum):
        raise ValueError("数值非有限或超出声明范围")
    result=dict(value=value)
    if n.decimals is not None:
        result["display"]=f"{value:.{n.decimals}f}"
    for name in ("enabled_bit","complete_bit","ack_bit","cancel_bit"):
        address=getattr(n,name)
        if address is not None:
            result[name]=frame.bits[address]
    return result


def _transitions(plan,frames):
    """Conservative edge observations. Never bridge a gap or infer a cycle from initial levels."""
    from gt_input_review import active_page
    sample_base=any(f.base is not None for f in frames)
    events=[]
    def observe(role,source,frame,event,**fields):
        events.append(dict(role=role,device=source,frame=frame,event=event,**fields))
    for page in plan.pages:
        for i in page.items:
            n=i.number_spec
            if i.kind!="数值输入" or not n or not (n.enabled_bit and n.complete_bit and n.ack_bit):
                continue
            prev=pending=None
            pending_value=None
            context_problem=None
            def log(event,**fields):
                observe("input",i.device,j,event,screen=page.screen,x=i.x,y=i.y,
                        time_ms=f.time_ms,completion_source=n.completion_source,**fields)
            for j,f in enumerate(frames):
                try:
                    sample=_number(f,i,plan.plc)
                except (KeyError,ValueError) as exc:
                    log("incomplete_sample" if isinstance(exc,KeyError) else "invalid_value",pending_since=pending)
                    prev=pending=None
                    continue
                if n.timeout_ms and f.time_ms is None:
                    log("missing_time",pending_since=pending)
                    prev=pending=None
                    continue
                enabled,complete,ack,cancel=bits=[sample.get(k,False) for k in
                                                 ("enabled_bit","complete_bit","ack_bit","cancel_bit")]
                if prev is None:
                    if complete or ack or cancel:
                        log("initial_high")
                    prev=bits
                    continue
                done=complete and not prev[1]
                reply=ack and not prev[2]
                cancelled=cancel and not prev[3]
                if pending is None:
                    context_problem=None
                if sample_base and (pending is not None or done) and context_problem is None:
                    context=active_page(plan,page.screen,f)
                    if context!="matched":
                        context_problem=context
                    elif pending is not None and frames[pending].base!=f.base:
                        context_problem="different_base"
                if pending is not None:
                    elapsed=f.time_ms-frames[pending].time_ms if f.time_ms is not None else None
                    if n.timeout_ms and elapsed>n.timeout_ms:
                        log("timeout",pending_since=pending,elapsed_ms=elapsed)
                        pending=None
                    elif sample["value"]!=pending_value:
                        log("staging_changed",pending_since=pending)
                        pending=None
                if cancelled or (cancel and (reply or done)):
                    log("ambiguous_cancel" if reply or done else "cancelled",pending_since=pending)
                    pending=None
                elif done:
                    if pending is not None:
                        log("new_completion_before_ack",pending_since=pending)
                        pending=None
                    elif not enabled:
                        log("completion_while_disabled")
                    elif ack:
                        log("ambiguous_ack" if reply else "ack_already_high")
                    else:
                        pending,pending_value=j,sample["value"]
                        log("completion",value=pending_value)
                elif reply:
                    if pending is None:
                        log("ack_without_completion")
                    else:
                        log("ack_context_unconfirmed" if context_problem else "acknowledged",
                            context=context_problem or ("matched" if sample_base else "not_sampled"),
                            pending_since=pending,frame_delta=j-pending,
                            elapsed_ms=elapsed,value=pending_value)
                        pending=None
                prev=bits
            if pending is not None:
                log("awaiting_ack",pending_since=pending)
    for o in plan.overlays:
        if not o.feedback_word:
            continue
        pending=target=None
        allowed={o.close_value,*(int(k[2:]) for k in o.targets)}
        for j,f in enumerate(frames):
            req,actual=(f.words.get(k) for k in (o.control_word,o.feedback_word))
            def log(event,**fields):
                observe("window",o.control_word,j,event,screen=o.base,requested=req,feedback=actual,**fields)
            if f.base is not None and f.base!=o.base:
                if pending is not None:
                    log("base_changed",pending_since=pending)
                pending=target=None
                continue
            if req not in allowed or actual not in allowed:
                log("incomplete_sample" if None in (req,actual) else "unmapped",pending_since=pending)
                pending=target=None
                continue
            if target!=req:
                if pending is not None:
                    log("superseded",pending_since=pending,previous=target)
                target,pending=req,j
            if pending is not None and req==actual:
                log("same_sample" if j==pending else "feedback_matched",pending_since=pending,frame_delta=j-pending)
                pending=None
            elif req!=actual and pending is None:
                log("feedback_diverged")
                pending=j
        if pending is not None:
            log("awaiting_feedback",pending_since=pending)
    return dict(events=events,counts=dict(Counter(e["event"] for e in events)),
                basis="ordered_samples_rising_edges",runtime_verified=False)


def inspect_frames(plan, frames, *, sample_orders=()):
    """Read supplied snapshots without inferring actual GOT/PLC runtime behavior."""
    if sample_orders and not frames:
        raise ValueError("样本字序必须同时提供 samples")
    if not frames:
        return None
    items=[(p.screen,j,i) for p in plan.pages for j,i in enumerate(p.items,1) if i.string_spec or i.number_spec]
    if not items and not plan.overlays and not plan.screen_switch:
        raise ValueError("采样需要窗口或显式属性")
    if (len(items)+len(plan.overlays)+int(bool(plan.screen_switch)))*len(frames)>4096:
        raise ValueError("单批采样对象总数超过 4096")
    candidates={(screen,j,i.device) for screen,j,i in items
                if i.kind=="数值显示" and i.number_spec and i.number_spec.format=="REAL"
                and i.number_spec.display_only and not i.number_spec.word_order and not i.string_spec}
    orders={}
    for entry in sample_orders:
        key=entry.screen,entry.item,entry.device
        if key not in candidates or key in orders:
            raise ValueError("样本字序须唯一对应 display_only 的 REAL 数值显示，请核对画面、序号和地址")
        orders[key]=entry.word_order
    times=[f.time_ms for f in frames]
    if any(t is not None for t in times) and (None in times or any(a>=b for a,b in zip(times,times[1:]))):
        raise ValueError("采样时间须全部给出并严格递增")
    rows=[]
    last={}
    for index,frame in enumerate(frames):
        for address,value in frame.words.items():
            _device(address,plan.plc)
            if not 0<=value<=65535:
                raise ValueError("样本须为无符号 16 位原始字")
        for address in frame.bits:
            _device(address,plan.plc,True)
        if plan.screen_switch:
            spec=plan.screen_switch
            value=frame.words.get(spec.control_word)
            target=None if value in (None,spec.hidden_number) else f"W-{value}"
            status="missing" if value is None else "unmapped" if target and target not in {p.screen for p in plan.pages} else "decoded"
            rows.append(dict(frame=index,field="screen_switch",channel=spec.channel,device=spec.control_word,
                             value=value,target=target,status=status,feedback_verified=False))
        for o in plan.overlays:
            row=dict(frame=index,screen=o.base,field="overlay",device=o.control_word)
            value=frame.words.get(o.control_word)
            row.update(value=value,active_base=frame.base,base_confirmed=frame.base==o.base)
            if frame.base is not None and frame.base!=o.base:
                row.update(status="inactive")
                rows.append(row)
                continue
            if value is None:
                row["status"]="missing"
            elif value==o.close_value:
                row.update(status="decoded",target=None)
            elif f"W-{value}" in o.targets:
                row.update(status="decoded",target=f"W-{value}")
            else:
                row["status"]="unmapped"
            if o.feedback_word and row["status"]=="decoded":
                actual=frame.words.get(o.feedback_word)
                mapped=actual==o.close_value or f"W-{actual}" in o.targets
                row.update(feedback=actual,status="missing" if actual is None else "unmapped_feedback"
                           if not mapped else "matched" if actual==value else "mismatch")
            rows.append(row)
        for screen,j,i in items:
            row=dict(frame=index,screen=screen,item=j,device=i.device,x=i.x,y=i.y,kind=i.kind)
            try:
                order=orders.get((screen,j,i.device))
                if order:
                    row.update(sample_word_order=order,word_order_verified=False)
                value=_string(frame,i,plan.plc) if i.string_spec else _number(frame,i,plan.plc,sample_order=order)
                row.update(status="decoded",**value)
                if i.string_spec:
                    key=screen,j,row["index"]
                    prev=last.get(key)
                    if prev and prev[0]+1==index:
                        row["shortened"]=row["used_bytes"]<prev[1]
                    last[key]=(index,row["used_bytes"])
            except KeyError as exc:
                row.update(status="missing",address=exc.args[0])
            except ValueError as exc:
                row.update(status="invalid",reason=str(exc))
            rows.append(row)
    return dict(source="caller_samples",online=False,frames=len(frames),rows=rows,transitions=_transitions(plan,frames),
                counts=dict(Counter(r["status"] for r in rows)))


def engineering_preflight(plan, frames=None, *, measures=(), sample_orders=()):
    """A blocked native plan can still be diagnosed and tested with raw word samples."""
    from gt_builder import compile_plan, font_blockers, validate
    problems=[]
    try:
        plan=compile_plan(plan,expand_only=True)
    except ValueError as exc:
        problems.append(dict(stage="preflight",field="edits",reason=str(exc)[:500],status="invalid"))
    review=contract_review(plan)
    blockers=font_blockers(plan)+review.pop("blockers")+problems
    from gt_reference_controls import declaration
    if plan.page_creation:
        from gt_page_creation import declarations
        review["reference_controls"]=declaration(plan)
        review["page_creation_plan"]=declarations(plan)
    from gt_build_review import geometry,item_problems,route,matrix,repeated_layouts
    boxes,errors=geometry(plan)
    if plan.overlays:
        from gt_plan_review import window_layout
        review["window_layout"]=window_layout(plan,boxes)
    reasons=item_problems(plan,boxes["boxes"],errors)
    lookup={(b["screen"],b["item"]):b for b in boxes["boxes"]}
    capabilities=matrix(plan.series)
    review.update(geometry=boxes,build_path=dict(method=route(plan),model=plan.model,plc=plan.plc,
                  editor=capabilities["editor"],checked_page_fonts=capabilities.get("checked_page_fonts",{})
                  if plan.checked_pages else {},native_verified=False))
    for problem in blockers:
        box=lookup.get((problem.get("screen"),problem.get("item")))
        if box:
            problem["size_basis"]=box["basis"]
            problem.update({k:v for k,v in box.items() if k not in problem})
    blockers.extend(errors)
    counts=dict(screens=len(plan.pages) or 1,objects=sum(len(p.items) for p in plan.pages))
    try:
        counts=validate(plan,structure_only=True,_items_reviewed=True)
    except ValueError as exc:
        msg=str(exc)[:500]
        # Independent item diagnostics already contain these failures with coordinates.
        duplicate=msg in reasons or any(msg==f"{b['screen']} {b['kind']} 默认尺寸越界"
            for b in errors if b["field"]=="geometry" and b["basis"]=="adapter_default")
        if not duplicate:
            from gt_blank import UnsupportedPageItem
            location=exc.location if isinstance(exc,UnsupportedPageItem) else {}
            blockers.append(dict(stage="preflight",field="plan",reason=msg,status="invalid",**location))
    if frames is not None or sample_orders:
        try:
            if frames is not None and not frames:
                raise ValueError("采样列表不能为空")
            review["samples"]=inspect_frames(plan,frames,sample_orders=sample_orders)
        except ValueError as exc:
            blockers.append(dict(stage="preflight",field="samples",reason=str(exc)[:500],status="invalid"))
    if review["declared_controls"] or measures:
        from gt_dynamic import describe
        review["dynamic"]=describe(plan,review,measures)
    if plan.page_creation:
        from gt_property_pass import describe as readback_plan
        review["cold_readback"]=readback_plan(plan)
        review["repeated_layouts"]=repeated_layouts(plan,boxes,blockers)
    review["contract_valid"]=not any(r["status"]=="invalid" for r in blockers)
    review["attribute_counts"]=dict(Counter(r["status"] for r in blockers))
    if blockers:
        review["blocker_counts"]=dict(Counter(r["field"] for r in blockers))
    return plan,counts,review,blockers


def native_constraints(plan):
    """Known isolated-adapter failures. Never claim a model-wide vendor limitation."""
    from gt_fresh import supports
    from gt_blank import supported_item
    from gt_reference_controls import KINDS,PENDING,gaps,VERIFIED_KINDS,allows,WORD_PENDING,WORD_VALUES
    from gt_build_review import matrix,route,measure
    capabilities=matrix(plan.series)
    issues=[]
    if plan.series==2000:
        return [dict(stage="wizard",reason="wizard_blocked",editor="1.410.0.3")]
    if plan.page_creation and plan.page_creation.method=="native":
        from gt_page_creation import NATIVE_PENDING,NATIVE_SIZES
        for page in plan.pages:
            if page.screen.startswith("W-") and (page.width,page.height) not in NATIVE_SIZES:
                issues.append(dict(stage="page_create",reason=NATIVE_PENDING,screen=page.screen,
                                   requested_size=[page.width,page.height]))
    from gt_overlay import supported as overlay_supported
    for overlay in plan.overlays:
        if not overlay_supported(plan,overlay):
            issues.append(dict(screen=overlay.base,stage="configuration",reason="per_base_overlay_pending_native"))
    for p in plan.pages:
        if not plan.checked_pages and p.screen.startswith("B-") and p.screen!="B-1":
            issues.append(dict(screen=p.screen,stage="page_create",reason="basic_page_confirmation"))
        if not plan.checked_pages and p.screen.startswith("W-"):
            issues.append(dict(screen=p.screen,stage="page_create",reason="window_page_confirmation"))
        for index,i in enumerate(p.items,1):
            reason=None
            if plan.page_creation and i.kind in KINDS:
                unsupported=gaps(plan,i)
                if not unsupported and allows(i):
                    continue
                if not unsupported and i.kind=="字开关" and i.kind in VERIFIED_KINDS:
                    issues.append(dict(screen=p.screen,item=index,x=i.x,y=i.y,kind=i.kind,stage="draw",
                                       reason=WORD_PENDING,value=i.value,verified_values=list(WORD_VALUES)))
                    continue
                width,height,basis=measure(plan,p,i)
                issues.append(dict(screen=p.screen,item=index,x=i.x,y=i.y,kind=i.kind,stage="draw",
                                   width=width,height=height,basis=basis,path=route(plan),model=plan.model,
                                   requested_font=i.font or plan.font,unsupported_fields=unsupported,
                                   reason="unsupported_empty_page_control" if unsupported else PENDING))
                continue
            if plan.checked_pages and not supported_item(plan,p,i):
                width,height,basis=measure(plan,p,i)
                fonts=capabilities.get("checked_page_fonts",{})
                issues.append(dict(screen=p.screen,item=index,x=i.x,y=i.y,kind=i.kind,stage="draw",
                                   width=width,height=height,basis=basis,path=route(plan),model=plan.model,
                                   requested_font=i.font or plan.font,adapter_font=fonts.get(i.kind),
                                   reason="unsupported_empty_page_control"))
                continue
            if supports(plan,p,i):
                continue
            if plan.model=="GT37**-FH" and i.kind=="文本" and (i.font or plan.font) in ("UD明朝","UDP明朝","UD黑体"):
                reason="unverified_object_model"
            elif i.kind=="画面切换开关":
                reason="switch_text_tab"
            elif i.kind=="数值输入":
                reason="number_input_confirmation"
            elif not plan.checked_pages and i.kind=="文本" and p.screen.startswith("W-") and (i.font or plan.font) in ("UD明朝","UDP明朝","UD黑体"):
                reason="text_payload_basic_only"
            if reason:
                issues.append(dict(screen=p.screen,item=index,x=i.x,y=i.y,kind=i.kind,stage="draw",reason=reason))
    if plan.page_creation:
        from gt_page_creation import SWITCH_PENDING,SWITCH_TARGETS
        for p in plan.pages:
            for index,i in enumerate(p.items,1):
                if i.kind=="画面切换开关" and supports(plan,p,i) and i.target[0] not in SWITCH_TARGETS:
                    issues.append(dict(screen=p.screen,item=index,x=i.x,y=i.y,kind=i.kind,
                                       stage="draw",reason=SWITCH_PENDING))
    return issues


class ObjectExport(Spec):
    path: str = Field(min_length=1,max_length=4096)
    sha256: str = Field(pattern="^[a-f0-9]{64}$")


def compare_export(plan, source, *, screens=False, layouts=None):
    """Read an existing CSV twice by digest. No claim about project identity or runtime."""
    from pathlib import Path
    from gt_context import digest
    from gtd_export import records,load_export
    from gt_blank import compare_screens
    p=Path(source.path)
    label="画面表" if screens else "对象表"
    if (not p.is_absolute() or p.drive.startswith("\\\\") or p.is_symlink() or
            any(x.is_junction() or x.is_symlink() for x in p.parents) or
            p.suffix.lower()!=".csv" or not p.is_file() or p.stat().st_size>48*1024*1024):
        raise ValueError(f"仅接受本地绝对路径的原厂{label} CSV")
    if digest(p)!=source.sha256:
        raise ValueError(label+"摘要不匹配")
    exported=load_export(p) if screens else records(p)
    if digest(p)!=source.sha256:
        raise ValueError("对照期间"+label+"变化")
    if not screens and plan.page_creation:
        from gt_reference_controls import check_columns
        check_columns(plan,load_export(p))
        if digest(p)!=source.sha256:
            raise ValueError("对照期间对象表变化")
    comparison=compare_screens(plan,exported) if screens else compare_rows(plan,exported)
    if plan.page_creation and not screens:
        from gt_browser_rows import identity
        comparison["row_identity"]=identity(exported)
    if layouts and layouts["groups"] and not screens:
        from gt_build_review import compare_sequences
        comparison["sequence_comparison"]=compare_sequences(layouts,comparison["checks"],exported)
    return dict(sha256=source.sha256,**comparison)


def compare_rows(plan, rows):
    import re
    from collections import defaultdict
    from gt_builder import TEXT_KINDS,device_number
    lookup=defaultdict(list)
    for row in rows:
        fields=row["fields"]
        lookup[(row["screen"],fields.get("X坐标"),fields.get("Y坐标"),row["kind"])].append(row)
    checks=[]
    origin={}
    def compare(field,expected,actual,state=None):
        status="matched" if actual==expected else "unknown" if actual in (None,"") else "mismatch"
        detail={}
        if (field=="device" and status=="mismatch" and expected.startswith(("X","Y"))
                and isinstance(actual,str) and len(actual)==5 and actual[0]==expected[0]):
            # GTY exports pad X/Y suffixes with zeroes. Preserve both strings
            # and compare only legal bit addresses under the declared PLC radix.
            try:
                if device_number(expected,plan.plc,True)==device_number(actual,plan.plc,True):
                    status="matched"
                    detail=dict(basis="zero_padded_io",radix=8 if plan.plc=="iQ-F" else 16)
            except ValueError:
                pass
        checks.append(dict(**origin,field=field,expected=expected,actual=actual,state=state,status=status,**detail))

    if plan.checked_pages:
        compare("objects",sum(len(p.items) for p in plan.pages),len(rows))
    for page in plan.pages:
        for i in page.items:
            kind={"填充矩形":"矩形","注释显示":"注释显示(简单)"}.get(i.kind,i.kind)
            origin=dict(screen=page.screen,kind=i.kind,x=i.x,y=i.y)
            found=lookup.get((page.screen,str(i.x),str(i.y),kind),[])
            if len(found)!=1:
                compare("matching_objects",1,len(found))
                continue
            row=found[0]
            origin.update(row=row["row"],id=row["id"])
            f=row["fields"]
            if plan.checked_pages:
                from gt_blank import object_box, data_format
                if i.width is None and (kind=="文本" or kind=="画面切换开关" or data_format(i)):
                    width,height=object_box(i)
                    from gt_formats import measured_text
                    exported=f.get("宽度","")
                    if (kind=="文本" and str(width)!=exported and isinstance(exported,str) and
                            re.fullmatch("[0-9]{1,4}",exported) and f.get("高度")==str(height) and
                            measured_text(plan,i,(i.x,i.y,int(exported),height),f)):
                        checks.append(dict(**origin,field="width",state=None,expected={"maximum":width,
                                           "font_size":30,"font_width_percent":100},actual=exported,
                                           status="matched",basis="vendor_auto_width"))
                    else:
                        compare("width",str(width),exported)
                    compare("height",str(height),f.get("高度"))
                if data_format(i) and not i.number_spec and (not i.string_spec or i.character_code):
                    compare("format",data_format(i),f.get("数据格式"))
            for name,key in (("width","宽度"),("height","高度")):
                size=getattr(i,name)
                if size is not None:
                    compare(name,str(size),f.get(key))
            if kind=="画面切换开关" and i.target:
                compare("target_type","基本" if i.target.startswith("B-") else "重叠窗口1",f.get("切换画面种类"))
                compare("target_mode","固定值",f.get("切换目标指定"))
                compare("target_number",i.target[2:],f.get("画面编号"))
                if plan.page_creation:
                    from gt_page_creation import expected_action
                    compare("target_action",expected_action(i.target)," ".join(f.get("动作设置","").split()))
                from gt_fresh import supports
                if supports(plan,page,i):
                    sub=f.get("子记录",[])
                    compare("linked","有",f.get("OFF=ON"))
                    compare("states",2,1+len(sub))
                    compare("off","画面切换开关 [条件 OFF]",f.get("种类"),0)
                    compare("on","条件 ON",sub[0].get("种类") if sub else None,1)
            if plan.page_creation and i.kind in ("位开关","字开关","位指示灯"):
                from gt_reference_controls import compare as control_checks
                for field,expected,actual,state in control_checks(plan,i,row):
                    compare(field,expected,actual,state)
                continue
            if i.device:
                compare("device",i.device,f.get("监视软元件"))
            if i.kind in TEXT_KINDS:
                for index,state in enumerate([f,*f.get("子记录",[])]):
                    if index and not any(state.get(k) for k in ("字体","图形","文本(中)","种类")):
                        continue
                    compare("font",i.font or plan.font,state.get("字体"),index)
                    if i.text:
                        compare("text",i.text,state.get("文本(中)"),index)
            if i.number_spec:
                n=i.number_spec
                compare("format",{"int16":"有符号BIN16","uint16":"无符号BIN16","REAL":"实数(32位)"}[n.format],f.get("数据格式"))
                from gt_formats import supported, DISPLAY
                if supported(i):
                    compare("display_format",DISPLAY[n.format],f.get("显示格式"))
                if n.decimals is not None:
                    compare("decimals",str(n.decimals),f.get("小数位数"))
                for attr,key in (("minimum","下限值固定值"),("maximum","上限值固定值")):
                    if getattr(n,attr) is not None:
                        observed=f.get(key)
                        try:
                            parsed=float(observed)
                            observed=parsed if math.isfinite(parsed) else None
                        except (ValueError,TypeError):
                            observed=None
                        compare(attr,getattr(n,attr),observed)
                from gt_numeric_input import supported as native_input
                if native_input(i):
                    compare("trigger_type","ON中",f.get("显示/动作触发类型"))
                    compare("enabled_bit",n.enabled_bit,f.get("显示/动作触发软元件"))
                    compare("write_completion",dict(device=n.complete_bit,action="ON",source=n.completion_source),None)
                else:
                    for attr in ("word_order","enabled_bit","complete_bit","ack_bit","cancel_bit","completion_source","timeout_ms"):
                        if getattr(n,attr) is not None:
                            compare(attr,getattr(n,attr),None)
            if i.string_spec:
                from gt_dynamic import direct_unicode
                if plan.page_creation and direct_unicode(i):
                    compare("byte_order","low_first",None)
                else:
                    for key,val in i.string_spec.model_dump(exclude_none=True).items():
                        compare(key,val,None)
            if i.character_code:
                compare("display_digits",str(i.display_digits or 6),f.get("显示位数"))
                compare("character_code",i.character_code,None)
    for o in plan.overlays:
        origin=dict(screen=o.base,kind="overlay")
        compare("window_config",o.model_dump(),None)
    return dict(scope="exported_fields_only",native_check=False,delivery_ready=False,checks=checks,
                counts=dict(Counter(i["status"] for i in checks)))
