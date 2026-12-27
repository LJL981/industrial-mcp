"""Reference text measurement over saved object rows and version-bound comment tables."""
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
import math
import re
import unicodedata

from gt_checks import rect, require

FONTS = ("msyh.ttc","simsun.ttc","simhei.ttf")
COLUMN = re.compile(r"T[1-9][0-9]?")


def dimensions(main, state, override):
    if override:
        return "reference", override, override
    face = state.get("字体") or main.get("字体","")
    def number(axis):
        k = "文本/数值尺寸("+axis+")"
        return int(state.get(k) or main.get(k) or 0)
    dot = re.fullmatch(r"([0-9]{1,3})点阵标准",face)
    if dot:
        base = int(dot[1])
        return "bitmap",base*number("宽"),base*number("高")
    if face=="轮廓":
        return "outline",number("高"),number("高")
    raise ValueError("unsupported font")


def validate(font,size,language):
    require(font in ("",*FONTS) and 0<=size<=256,"参考字体限 msyh.ttc、simsun.ttc、simhei.ttf，pixel_size 0 自动或 1 至 256")
    require(language in ("all","direct") or COLUMN.fullmatch(language),"language 传 all、direct 或 T1/T2 等实际列名")


def references(rows, screen):
    for row in rows:
        if screen and row["screen"]!=screen.upper():
            continue
        main = row["fields"]
        for n,state in enumerate([main]+main.get("子记录",[])):
            g = state.get("组号") or main.get("组号","")
            num = state.get("注释号","")
            ref = (int(g),int(num)) if g.isdecimal() and num.isdecimal() else None
            yield row,n,state,ref


def measure(rows,screen,font,size,language,comments):
    import win32api
    from PIL import ImageFont
    validate(font,size,language)
    require(not screen or any(r["screen"]==screen.upper() for r in rows),"指定画面无对象记录")
    table = {(r["group"],r["number"]):r for r in comments}
    require(len(table)==len(comments),"共享注释键重复")
    @lru_cache(maxsize=16)
    def face(px):
        return ImageFont.truetype(str(Path(win32api.GetWindowsDirectory())/"Fonts"/(font or "msyh.ttc")),px)

    @lru_cache(maxsize=4096)
    def width(line,method,px):
        if method=="bitmap" and not font:
            units=sum(0 if unicodedata.combining(ch) else 2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in line)
            return math.ceil(units*px/2)
        f=face(px)
        left,_,right,_=f.getbbox(line)
        return math.ceil(max(f.getlength(line),right)-min(left,0))

    out=[]
    skipped=Counter()
    for row,n,state,ref in references(rows,screen):
        main=row["fields"]
        texts={}
        if language in ("direct","all") and state.get("文本(中)"):
            texts["direct"]=state["文本(中)"]
        if language!="direct" and ref:
            if ref not in table:
                skipped["missing_reference"]+=1
            else:
                shared=table[ref]
                if language!="all" and language not in shared:
                    skipped["missing_column"]+=1
                texts.update({k:v for k,v in shared.items() if COLUMN.fullmatch(k) and language in ("all",k)})
        elif language!="direct" and (state.get("注释号") or state.get("注释")):
            skipped["unresolved_reference"]+=1
        if not texts:
            continue
        try:
            box=rect(main)
            method,w,h=dimensions(main,state,size)
            if min(box[2:])<=0 or not (1<=w<=256 and 1<=h<=256):
                raise ValueError
        except (KeyError,TypeError,ValueError):
            skipped["unknown_size_or_font"]+=len(texts)
            continue
        for column,text in texts.items():
            if not text or len(text)>8192 or "\t" in text:
                skipped["empty_or_unsupported_text"]+=1
                continue
            lines=text.replace("\r\n","\n").replace("\r","\n").split("\n")
            need=max(width(line,method,w) for line in lines)
            item=dict(screen=row["screen"],id=row["id"] or None,kind=row["kind"],row=row["row"],
                      state_index=n,state=state.get("种类",""),language=column,text=text,
                      group=ref[0] if ref and column!="direct" else None,
                      number=ref[1] if ref and column!="direct" else None,
                      font=state.get("字体") or main.get("字体",""),method=method,
                      pixel_size=h,cell_width=w,width=box[2],height=box[3],reference_width=need,
                      margin=box[2]-need,height_margin=box[3]-len(lines)*h)
            out.append(item)
    return out,dict(skipped)


def report(current,previous=None,offset=0,limit=20,changes_only=False,issues_only=False):
    from gt_analysis import page
    def key(i):
        return (i["screen"],i["kind"],i["id"],i["state_index"],i["state"],i["language"])
    items,skipped=current
    old,prior_skipped=previous if previous is not None else ([],{})
    prior=defaultdict(list)
    for i in old:
        prior[key(i)].append(i)
    counts=Counter(map(key,items))
    result=[]
    stats=Counter()
    totals=Counter()
    risks=Counter()
    transitions=Counter()
    for i in items:
        k=key(i)
        lang=i["language"]
        totals[lang]+=1
        risk=min(i["margin"],i["height_margin"])<0
        if risk:
            risks[lang]+=1
        status="current"
        extra={}
        if previous is not None:
            status="unmatched"
            if i["id"] and counts[k]==1 and len(prior[k])==1:
                before=prior[k][0]
                dx=i["margin"]-before["margin"]
                dy=i["height_margin"]-before["height_margin"]
                extra=dict(previous_margin=before["margin"],margin_delta=dx,
                           previous_height_margin=before["height_margin"],height_delta=dy,
                           text_changed=before["text"]!=i["text"])
                was_negative=min(before["margin"],before["height_margin"])<0
                transition=("new_negative" if risk and not was_negative else
                            "cleared" if was_negative and not risk else
                            "still_negative" if risk else "nonnegative")
                transitions[transition]+=1
                extra["transition"]=transition
                status=("mixed" if min(dx,dy)<0<max(dx,dy) else "reduced" if min(dx,dy)<0
                        else "increased" if max(dx,dy)>0 else "unchanged")
        stats[status]+=1
        if (issues_only and not risk) or (changes_only and status=="unchanged"):
            continue
        result.append(dict(i,**extra,status=status))
    return dict(**page(result,offset,limit),measured=dict(totals),negative_margin=dict(risks),
                status_counts=dict(stats),transitions=dict(transitions),skipped=skipped,baseline_skipped=prior_skipped,
                unmatched_before=sum(not i["id"] or counts.get(key(i))!=1 or len(prior[key(i)])!=1 for i in old),
                scope="按控件状态和语言列计次。宽度为参考字宽，高度按显式行数和字号估算。未模拟换行、留白、字体替换及原厂缩放，负余量需截图复核。")
