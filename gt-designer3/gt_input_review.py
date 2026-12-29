"""SH-082600CHN-B 10.5. Review supplied system signal snapshots, never a PLC write."""
from collections import Counter
from typing import Annotated

from pydantic import Field

from gt_checks import require
from gt_contracts import Spec, _device

Word=Annotated[str,Field(pattern=r"^(?:GD|D)(?:0|[1-9][0-9]{0,3})$")]


class InputTarget(Spec):
    screen: str = Field(pattern=r"^[BW]-[1-9][0-9]{0,3}$")
    item: int = Field(ge=1,le=128)
    device: Word
    user_id: int = Field(ge=1,le=65535,description="调用方逐项声明的用户 ID。与对象 ID 和画面号分开。")


class InputConfirmation(Spec):
    signal_2_1: Word = Field(description="系统信号 2-1 所在字，只检查 b4。")
    signal_1_1: Word = Field(description="系统信号 1-1 所在字，只检查 b4。")
    input_id_word: Word = Field(description="系统信息的数值输入编号所在字。")
    targets: list[InputTarget] = Field(min_length=1,max_length=128)


def active_page(plan,screen,frame):
    """A plan and a matching frame establish consistency only, never display or ownership."""
    if frame.base is None:
        return "missing_base"
    if screen.startswith("B-"):
        return "matched" if screen==frame.base else "different_base"
    options=[o for o in plan.overlays if o.base==frame.base and screen in o.targets]
    if len(options)!=1:
        return "unresolved_window"
    o=options[0]
    if o.configuration_only or not o.feedback_word or o.feedback_word==o.control_word:
        return "unresolved_window"
    n=int(screen[2:])
    if n==o.close_value:
        return "unresolved_window"
    requested,observed=frame.words.get(o.control_word),frame.words.get(o.feedback_word)
    if None in (requested,observed):
        return "missing_window"
    return "matched" if requested==observed==n else "different_window"


def _resolve(plan,config,spans):
    require(plan.series==3000,"数值输入确认信号只核对 GOT3000 的调用方样本")
    channels=(config.signal_2_1,config.signal_1_1,config.input_id_word)
    require(len(set(channels))==3,"系统信号和输入编号须为三个不同的字")
    for word in channels:
        code,n=_device(word,plan.plc)
        for entry in spans:
            prefix,start=_device(entry["start"],plan.plc)
            require(prefix!=code or not start<=n<start+entry["words"],
                    "系统信息字与清单声明的字区间重叠 "+word)
    ids={}
    positions=set()
    for t in config.targets:
        key=t.screen,t.item
        require(t.user_id not in ids and key not in positions,"用户 ID 或输入目标重复")
        pages=[p for p in plan.pages if p.screen==t.screen]
        require(len(pages)==1 and t.item<=len(pages[0].items),"用户 ID 的目标画面或序号不唯一或不存在")
        obj=pages[0].items[t.item-1]
        require(obj.kind=="数值输入" and obj.device==t.device and obj.number_spec is not None and
                not obj.number_spec.display_only,"用户 ID 须对应显式声明格式和地址的数值输入")
        ids[t.user_id]=t
        positions.add(key)
    return channels,ids


def review(plan,config,frames,engineering):
    """Require a complete ordered observation. Gaps never bridge two handshakes."""
    require(frames and len(frames)<=32 and engineering.get("samples",{}).get("frames")==len(frames),
            "数值输入确认核对须提供有效的 samples")
    channels,ids=_resolve(plan,config,engineering["address_spans"])
    events=[]
    cycles=[]
    phase="sync"
    current=None
    seen=set()

    def issue(status,reason):
        nonlocal phase,current
        events.append(dict(frame=j,status=status,reason=reason))
        current=None
        phase="sync"

    for j,f in enumerate(frames):
        signal,read,uid=(f.words.get(k) for k in channels)
        if None in (signal,read,uid):
            issue("unknown","missing_system_word")
            continue
        signal,read=bool(signal&16),bool(read&16)
        idle=not (signal or read or uid)
        if phase=="sync":
            if idle:
                phase="idle"
            else:
                issue("unknown","no_idle_baseline")
            continue
        if phase=="idle":
            if idle:
                continue
            if read:
                issue("unknown" if signal else "mismatch","simultaneous_read" if signal else "read_without_input")
                continue
            if not signal or not uid:
                issue("mismatch","signal_id_inconsistent")
                continue
            if uid not in ids:
                issue("unknown","unmapped_user_id")
                continue
            current=dict(**ids[uid].model_dump(),confirmed=j,base=f.base)
            phase="confirmed"
        if current is not None:
            context=active_page(plan,current["screen"],f)
            if context!="matched" or current["base"]!=f.base:
                if context=="matched":
                    context="different_base"
                issue("mismatch" if context.startswith("different_") else "unknown",context)
                continue
        if phase=="confirmed" and signal:
            if uid!=current["user_id"]:
                issue("mismatch","user_id_changed")
                continue
            if read:
                current["read_seen"]=j
                phase="reading"
            continue
        if phase in ("confirmed","reading"):
            if signal:
                if uid!=current["user_id"] or not read:
                    issue("mismatch","user_id_changed" if read else "early_read_reset")
                continue
            if uid or not read:
                issue("mismatch" if uid else "unknown","uncleared_id" if uid else "unobserved_clear")
                if idle:phase="idle"
                continue
            # 2-1 and the ID can clear together between two samples.
            current.setdefault("read_seen",j)
            current["cleared"]=j
            phase="release"
            continue
        if phase=="release":
            if signal or uid:
                issue("mismatch","input_before_read_reset")
            elif not read:
                current["read_reset"]=j
                seen.add(current["user_id"])
                cycles.append(current)
                current=None
                phase="idle"

    if current:
        issue("unknown","awaiting_read_reset" if phase=="release" else "incomplete_handshake")
    unseen=sorted(set(ids)-seen)
    counts=Counter(row["status"] for row in events)
    status="mismatch" if counts["mismatch"] else "unknown" if unseen or events else "matched"
    return dict(scope="caller_system_signal_samples",status=status,confirmed_cycles=len(cycles),
                cycles=cycles,unobserved_user_ids=unseen,issues=events,issue_counts=dict(counts),
                native_verified=False,user_id_binding_verified=False,plc_ack_verified=False,
                runtime_verified=False,dispatch=False,delivery_ready=False)
