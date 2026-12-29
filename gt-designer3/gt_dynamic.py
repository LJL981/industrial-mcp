"""Protocol and display estimates from the caller's declarations and raw words."""
from collections import Counter, defaultdict
import unicodedata

from pydantic import Field
from gt_contracts import Spec


class DisplayMeasure(Spec):
    screen: str = Field(pattern=r"^[BW]-[1-9][0-9]{0,3}$")
    item: int = Field(ge=1,le=128)
    full_cell_px: int = Field(ge=1,le=512)
    line_height_px: int = Field(ge=1,le=512)
    padding_x: int = Field(0,ge=0,le=512)
    padding_y: int = Field(0,ge=0,le=512)
    max_half_cells: int | None = Field(None,ge=1,le=4096)


def string_layout(s):
    reserved=s.reserved_words if s.reserved_words is not None else s.offset_words+s.words
    stride=s.stride_words if s.stride_words is not None else reserved
    terminator=None
    if s.termination=="fixed":
        terminator=0
    elif s.termination=="nul" and s.encoding:
        terminator=2 if s.encoding=="utf-16-le" else 1
    usable=2*s.words-terminator if terminator is not None else None
    return dict(offset_words=s.offset_words,data_words=s.words,reserved_words=reserved,
                stride_words=stride,span_words=stride*(s.count-1)+reserved,
                index_base=s.index_base,encoding=s.encoding,termination=s.termination,
                usable_bytes=usable,utf16_units=usable//2 if usable is not None and s.encoding=="utf-16-le" else None)


def validate_layout(s):
    info=string_layout(s)
    if s.offset_words+s.words>info["reserved_words"]:
        raise ValueError("数据起始偏移和字数超出单项预留")
    if info["stride_words"]<info["reserved_words"]:
        raise ValueError("索引步长小于单项预留")
    if s.mapping!="indexed" and (s.index_base or s.stride_words is not None or s.count!=1 or s.index_word):
        raise ValueError("索引起点、步长、数组长度和索引字只适用于索引映射")
    if s.mapping=="indexed" and (not s.index_word or s.count<2 or s.index_base+s.count>65536):
        raise ValueError("索引映射需要索引字和至少两项，索引不得超出原始字")
    return info


def direct_unicode(i):
    """Configuration matches a caller's flat, zero-offset Unicode data area only."""
    s=i.string_spec
    return bool(i.kind=="字符串显示" and i.character_code=="Unicode" and i.display_digits and
                s and not i.number_spec and s.words==i.display_digits and s.mapping=="direct"
                and s.encoding=="utf-16-le" and s.termination in ("nul","fixed")
                and not s.offset_words and s.count==1 and not s.index_base
                and s.index_word is None and s.stride_words is None
                and (s.reserved_words is None or s.reserved_words>=s.words))


def string_evidence(item):
    if not direct_unicode(item):
        return {}
    return dict(byte_order="low_first",character_set="中文(简体)",offset_enabled=False,
                caller_layout=string_layout(item.string_spec),termination_verified=False)


def _estimate(text, m):
    if any(ord(c)<32 and c not in "\r\n" for c in text):
        return dict(status="unknown")
    lines=text.replace("\r\n","\n").replace("\r","\n").split("\n")
    units=max(sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1
                  for c in line) for line in lines)
    return _size(units,len(lines),m)


def _size(units,lines,m):
    return dict(half_cells=units,width_px=(units*m.full_cell_px+1)//2+2*m.padding_x,
                height_px=lines*m.line_height_px+2*m.padding_y)


def unicode_capacity(item,observations):
    """SH-082600CHN-B 30.3/30.5. Address usage and displayed positions are distinct."""
    digits=item.display_digits
    terminator=int(item.string_spec.termination=="nul")
    rows=[]
    for row in observations:
        result=dict(frame=row["frame"],sample_status=row["status"],status="unknown")
        rows.append(result)
        if row["status"]!="decoded":
            continue
        text=row["text"]
        units=len(text.encode("utf-16-le"))//2
        words=units+terminator
        result.update(utf16_units=units,words_including_terminator=words,word_margin=digits-words)
        # A platform-dependent glyph, surrogate pair or control needs an actual display check.
        if any(ord(c)>65535 or unicodedata.category(c)[0] in "CM" or
               unicodedata.east_asian_width(c)=="A" for c in text):
            result["reason"]="width_unconfirmed"
            continue
        cells=sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)
        result.update(half_cells=cells,display_margin=digits-cells,
                      status="overflow" if max(cells,words)>digits else "fits_estimate")
    return dict(basis="unicode_16bit",monitored_words=digits,usable_units=digits-terminator,
                display_half_cells=digits,counts=dict(Counter(r["status"] for r in rows)),
                rows=rows,render_verified=False)


def describe(plan, review, measures=()):
    """Report planned data, potential touch intersections, and observed values separately."""
    from gt_formats import supported
    from gt_fresh import supports
    metrics={(m.screen,m.item):m for m in measures}
    if len(metrics)!=len(measures):
        raise ValueError("同一显示对象的测量参数重复")
    samples=defaultdict(list)
    for r in review.get("samples",{}).get("rows",[]):
        if "item" in r:
            samples[(r["screen"],r["item"])].append(r)
    boxes=defaultdict(list)
    for b in review["geometry"]["boxes"]:
        boxes[b["screen"]].append(b)
    rows=[]
    counts=Counter()
    for page in plan.pages:
        base=page.screen
        for idx,i in enumerate(page.items,1):
            s,n=i.string_spec,i.number_spec
            if not (s or n or i.character_code):
                continue
            key=base,idx
            b=boxes[base][idx-1]
            typed=s.encoding if s else n.format if n else i.character_code
            counts[i.kind+"/"+(typed or "unknown")]+=1
            m=metrics.pop(key,None)
            observations=samples[key]
            r=dict(screen=base,item=idx,device=i.device,kind=i.kind,format=typed,
                   native_writer=supports(plan,page,i),runtime_verified=False,format_verified=False,
                   samples=dict(Counter(x["status"] for x in observations)))
            if s:
                r["layout"]=string_layout(s)
                if direct_unicode(i):
                    r.update(protocol_scope="caller_declared",termination_verified=False,
                             unicode_capacity=unicode_capacity(i,observations),
                             expected_byte_order="low_first")
            if i.character_code:
                r.update(display_digits=i.display_digits or 6,monitored_words=i.display_digits or 6,
                         protocol_verified=False)
            if n:
                if observations and "sample_word_order" in observations[0]:
                    r["sample_word_order"]=observations[0]["sample_word_order"]
                r.update(format_only=n.display_only,decimals=n.decimals,format_supported=supported(i),
                         word_order=n.word_order,word_order_verified=False)
            if n and i.kind=="数值输入":
                r["input"]=dict(staging_word=i.device,words=2 if n.format=="REAL" else 1,
                    range=[n.minimum,n.maximum],completion_source=n.completion_source,timeout_ms=n.timeout_ms,
                    enabled_bit=n.enabled_bit,complete_bit=n.complete_bit,cancel_bit=n.cancel_bit,ack_bit=n.ack_bit,
                    native_event_verified=False,interlock_verified=False)
            touches=[]
            unknown=[]
            for other in boxes[base]:
                if idx==other["item"] or not other["kind"].endswith(("开关","输入")):
                    continue
                if not all(x["width"] and x["height"] for x in (b,other)):
                    unknown.append(other["item"])
                elif all(b[axis]<other[axis]+other[extent] and other[axis]<b[axis]+b[extent]
                         for axis,extent in (("x","width"),("y","height"))):
                    touches.append(other["item"])
            r.update(touch_intersections=touches,unknown_touch_bounds=unknown)
            sizes=[]
            if m:
                if m.max_half_cells:
                    sizes.append(dict(basis="caller_capacity",**_size(m.max_half_cells,1,m)))
                for row in observations:
                    if row["status"]=="decoded":
                        text=row.get("text",row.get("display",str(row.get("value",""))))
                        sizes.append(dict(basis="decoded_sample",frame=row["frame"],**_estimate(text,m)))
                for size in sizes:
                    if not b["width"] or not b["height"] or "width_px" not in size:
                        size["status"]="unknown"
                    else:
                        size["status"]="overflow" if (size["width_px"]>b["width"] or
                                                       size["height_px"]>b["height"]) else "fits_estimate"
            r["size_estimates"]=sizes
            rows.append(r)
    if metrics:
        raise ValueError("测量目标不存在或没有数据声明")
    return dict(counts=dict(counts),items=rows,measurement="caller_cell_estimate",render_verified=False)
