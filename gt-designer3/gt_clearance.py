"""Screen-local spacing and intersection checks for exported rectangles."""
from collections import Counter, defaultdict
from math import sqrt
import json

from gt_checks import RECT, rect, require
from gt_identity import fields


def _catalog(rows, screen, inputs):
    groups = defaultdict(list)
    skipped = Counter()
    seen = False
    for r in rows:
        if screen and r["screen"] != screen:
            continue
        seen = True
        if r["kind"] == "画面调用":
            skipped["calls"] += 1
            continue
        if inputs and r["kind"] not in inputs:
            skipped["non_input"] += 1
            continue
        try:
            box = rect(r["fields"])
        except (KeyError, ValueError, TypeError):
            skipped["invalid"] += 1
            continue
        if min(box[2:]) <= 0:
            skipped["invalid"] += 1
            continue
        ident = r["id"]
        signature = "" if ident else json.dumps(fields(r, RECT), sort_keys=True, ensure_ascii=False)
        key = (r["screen"],r["kind"],ident or "",signature)
        item = dict(screen=r["screen"],kind=r["kind"],id=ident or None,row=r["row"],rect=list(box))
        groups[key].append(item)
    require(not screen or seen, "指定画面没有可用记录")
    return groups,dict(skipped)


def _index(groups, other):
    pages, unique = defaultdict(list), {}
    for key,items in groups.items():
        # Repeated anonymous labels are paired only at an unchanged unique rectangle.
        repeated = len(items)>1 or len(other.get(key,()))>1
        boxes = Counter(tuple(i["rect"]) for i in items)
        for item in items:
            box = tuple(item["rect"])
            match = key
            if repeated:
                match = key+(box,) if not item["id"] and boxes[box]==1 else None
            if match is not None:
                unique[match] = item
            pages[item["screen"]].append((match,item))
    return pages,unique


def relation(left,right,threshold):
    x,y,w,h = left["rect"]
    a,b,u,v = right["rect"]
    dx = max(x,a)-min(x+w,a+u)
    dy = max(y,b)-min(y+h,b+v)
    if dx<0 and dy<0:
        area = dx*dy
        return dict(kind="overlap",intersection=[max(x,a),max(y,b),-dx,-dy],area=area,
                    left_fraction=area/(w*h),right_fraction=area/(u*v))
    squared = max(0,dx)**2 + max(0,dy)**2
    if squared < threshold**2:
        return dict(kind="gap",distance=sqrt(squared),dx=max(0,dx),dy=max(0,dy))
    return None


def _pairs(pages, threshold):
    for boxes in pages.values():
        boxes.sort(key=lambda t:(t[1]["rect"][0],t[1]["row"]))
        for i,(key,left) in enumerate(boxes):
            x,_,w,_ = left["rect"]
            for j in range(i+1,len(boxes)):
                other,right = boxes[j]
                if right["rect"][0] >= x+w+threshold:
                    break
                hit = relation(left,right,threshold)
                if hit:
                    yield key,left,other,right,hit


def check(rows,inputs,min_gap,screen="",baseline=None,offset=0,limit=20,changes_only=False):
    require(type(min_gap) is int and 0<=min_gap<=8192,"请明确传 min_gap 0 至 8192，0 仅查相交")
    require(offset>=0 and 1<=limit<=1000,"offset >= 0，limit 1 至 1000")
    require(not changes_only or baseline is not None,"changes_only 需要 baseline")
    screen = screen.upper()
    now, skipped = _catalog(rows,screen,inputs)
    old, skipped_old = _catalog(baseline,screen,inputs) if baseline is not None else ({},{})
    current, lookup = _index(now,old)
    previous, prior = _index(old,now)
    stats, types, per_screen = Counter(), Counter(), Counter()
    items = []
    total = 0

    def emit(left,right,hit,before,status):
        nonlocal total
        stats[status] += 1
        if hit:
            types[hit["kind"]] += 1
        if changes_only and status=="unchanged":
            return
        per_screen[left["screen"]] += 1
        if offset<=total<offset+limit:
            items.append(dict(left=left,right=right,current=hit,previous=before,status=status))
        total += 1

    for k,left,t,right,hit in _pairs(current,min_gap):
        before = None
        if baseline is None:
            status = "current"
        elif k not in prior or t not in prior:
            status = "unmatched"
        else:
            before = relation(prior[k],prior[t],min_gap)
            if not before or before["kind"]!=hit["kind"]:
                status = "new_"+hit["kind"]
            elif hit==before:
                status = "unchanged"
            else:
                status = "changed"
        emit(left,right,hit,before,status)
    for k,left,t,right,before in _pairs(previous,min_gap):
        if k not in lookup or t not in lookup:
            emit(left,right,None,before,"unmatched_before")
        elif relation(lookup[k],lookup[t],min_gap) is None:
            emit(lookup[k],lookup[t],None,before,"resolved")
    return dict(total=total,items=items,next_offset=offset+limit if offset+limit<total else None,
                current_counts=dict(types),status_counts=dict(stats),per_screen=dict(per_screen),
                skipped=skipped,baseline_skipped=skipped_old,min_gap=min_gap,screen=screen,
                scope="同画面半开矩形，欧氏净距严格小于阈值。相交面积和覆盖比例只提示可能遮挡。未展开画面调用、层级、透明度或运行状态。")
