"""Offline GT Designer3 identity audit and strict verification of in-place edits."""
from collections import Counter, defaultdict
import json
import re

from gt_checks import RECT, rect, require
from gtd_export import load_export, records

# Only descriptive matching ignores presentation. The publication gate below
# compares every exported field, including colors, subrows and object order.
PRESENTATION = {*RECT, '文本颜色', '边框色', '图形颜色', '背景色',
                '字体', '文本/数值尺寸(宽)', '文本/数值尺寸(高)'}


def fields(item, omit=()):
    result = {k:v for k,v in item['fields'].items() if k not in omit}
    if '子记录' in result:
        result['子记录'] = [{k:v for k,v in row.items() if k != 'row' and k not in omit}
                            for row in result['子记录']]
    return result


def index(items):
    require(bool(items), '空对象表，无法核对编号')
    result = {}
    for item in items:
        if not item['id']:
            continue
        page, ident = item['screen'], item['id']
        require(re.fullmatch(r'[1-9][0-9]*',ident), f'{page} 对象编号格式异常 {ident}')
        key = page, ident
        require(key not in result, f'{page} 对象编号重复 {ident}')
        result[key] = item
    require(result, '导出中没有带编号的对象')
    return result


def signature(item):
    return json.dumps(fields(item, PRESENTATION | {'对象ID'}), ensure_ascii=False, sort_keys=True)


def matches(before, after):
    """Match by page and exported function, disambiguate only by exact geometry."""
    left, right = index(before), index(after)
    def grouped(table):
        groups = defaultdict(list)
        for item in table.values():
            groups[signature(item)].append(item)
        return groups
    old, new = grouped(left), grouped(right)
    pairs, issues = [], []
    for sig in dict.fromkeys((*old,*new)):
        a, b = old[sig], new[sig]
        if len(a)==len(b)==1:
            pairs.append((a[0],b[0]))
            continue
        if a and b and len(a)==len(b):
            aa = {rect(i['fields']):i for i in a}
            bb = {rect(i['fields']):i for i in b}
            if len(aa)==len(a) and len(bb)==len(b) and aa.keys()==bb.keys():
                pairs.extend((i,bb[r]) for r,i in aa.items())
                continue
        issues.append(dict(screen=(a or b)[0]['screen'],before=[i['id'] for i in a],
                           after=[i['id'] for i in b], reason='匹配不唯一' if a and b else '功能记录缺失或新增'))
    return pairs, issues


def review(before, after, offset=0, limit=40):
    require(offset>=0 and 1<=limit<=300, '需要 offset >= 0 且 limit 在 1 到 300 之间')
    pairs, issues = matches(before,after)
    left, right = index(before), index(after)
    changes = []
    reused = [dict(screen=p,id=i) for p,i in left.keys() & right.keys()
              if signature(left[p,i])!=signature(right[p,i])]
    reused.sort(key=lambda row:(row['screen'],row['id']))
    pages = defaultdict(Counter)
    for a,b in pairs:
        row = pages[a['screen']]
        row['matched'] += 1
        moved = rect(a['fields']) != rect(b['fields'])
        row['moved'] += moved
        row['renumbered'] += a['id']!=b['id']
        if moved or a['id']!=b['id']:
            changes.append(dict(screen=a['screen'],kind=a['kind'],old_id=a['id'],new_id=b['id'],
                                before=rect(a['fields']),after=rect(b['fields'])))
    changed = sum(i['renumbered'] for i in pages.values())
    return dict(same_ids=not (changed or issues or reused), before=len(left), after=len(right),
                matched=len(pairs), renumbered=changed, moved=sum(i['moved'] for i in pages.values()),
                reused=len(reused), conflicts=len(issues), pages=dict(pages), offset=offset,
                total_changes=len(changes), changes=changes[offset:offset+limit],
                reuse_details=reused[offset:offset+limit], conflict_details=issues[offset:offset+limit],
                note='按导出的功能字段和画面匹配。重复功能仅接受唯一且一致的矩形。仅核对带编号控件，不含图形、外部脚本或现场验证。')


def review_csv(source, candidate, offset=0, limit=40):
    first, second = load_export(source), load_export(candidate)
    require(all(len(table)>5 and table[2]==['搜索范围:全部画面'] and
                len(table[4]) in (106,109) and '对象ID' in table[4] for table in (first,second)),
            '请提供原厂全部画面、全字段的两份对象表')
    require(first[1:5]==second[1:5], '导出范围或表头不一致')
    return review(records(source),records(candidate),offset,limit)


def verify_layout(before, after, targets, *, drawings_only=False):
    """Keep row order, IDs, bindings, drawings and states. Only allow declared moves."""
    if drawings_only and not targets and not any(r["id"] for r in (*before,*after)):
        require(before and len(before)==len(after) and
                all((a["screen"],a["kind"],fields(a))==(b["screen"],b["kind"],fields(b))
                    for a,b in zip(before,after,strict=True)),"无编号图元顺序或字段变化")
        return dict(objects=len(after),controls=0,moved=0,review_sizes=[],renumbered=0,unexpected_fields=0)
    old, new = index(before), index(after)
    require(old.keys()==new.keys(), '对象编号集合变化，停止发布')
    require(targets.keys()<=old.keys(), '移动清单含未知对象')
    require(len(before)==len(after), '对象总数发生变化')
    sizes = []
    for a,b in zip(before,after,strict=True):
        page, ident = a['screen'], a['id']
        src, dst = fields(a), fields(b)
        if (page,ident) in targets:
            src.update(zip(RECT,map(str,targets[page,ident]),strict=True))
        if src==dst:
            continue
        if a['kind']=='画面调用' and src.get('画面种类')=='窗口画面':
            x, y = rect(src)[2:], rect(dst)[2:]
            if (1,1) in (x,y) and dict(src,宽度=dst['宽度'],高度=dst['高度'])==dst:
                sizes.append(dict(screen=page,window='W-'+src['画面编号'],before=x,after=y))
                continue
        changed = sorted(k for k in src.keys()|dst.keys() if src.get(k)!=dst.get(k))
        raise ValueError(f'{page} {ident or a["kind"]} 非计划变化 {changed[:8]}')
    return dict(objects=len(after), controls=len(new), moved=len(targets), review_sizes=sizes,
                renumbered=0, unexpected_fields=0)
