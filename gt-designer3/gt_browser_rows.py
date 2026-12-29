"""Offline object identity and bounded GTY 1.411 report snapshots. No UI writes."""
from collections import Counter,defaultdict
import re
from gt_checks import require

# The visible columns and MSAA row fields are ordered differently. Only the
# captured prefix is mapped. Do not zip all CSV columns with report children.
HEADER=tuple(("种类 对象ID 名称 X坐标 Y坐标 宽度 高度 画面 监视软元件 数据格式 指示灯功能 "
              "指示灯功能软元件 常数 间接软元件 切换画面种类 切换目标指定 画面编号 切换目标指定数据格式 "
              "切换目标指定软元件 动作设置 网络号 PLC站号").split())
ROW=(*HEADER[1:7],HEADER[0],*HEADER[7:])


def _key(fields):
    return tuple(fields.get(k,"") for k in ("画面","对象ID","种类","X坐标","Y坐标","宽度","高度"))


def identity(rows):
    """Object ID is local to its page. Static text may have no object ID."""
    problems=Counter()
    details=[]
    ids=defaultdict(list)
    positions=defaultdict(list)
    text=children=0
    def problem(kind,indices):
        problems[kind]+=1
        if len(details)<64:
            details.append(dict(reason=kind,csv_rows=indices[:16],count=len(indices)))
    for row in rows:
        f=row["fields"]
        n=row["row"]
        screen,number,kind,x,y,w,h=_key(f)
        children+=len(f.get("子记录",[]))
        if not (re.fullmatch(r"[BW]-[1-9][0-9]{0,3}",screen) and kind and screen==row["screen"]
                and row["kind"]==kind.split(" [")[0] and row["id"]==number):
            problem("identity", [n])
        if not all(re.fullmatch(r"0|[1-9][0-9]{0,4}",v) for v in (x,y,w,h)) or w=="0" or h=="0":
            problem("bounds",[n])
        positions[screen,x,y].append(n)
        if number:
            if not re.fullmatch(r"[1-9][0-9]*",number):
                problem("invalid_id",[n])
            ids[screen,number].append(n)
        elif row["kind"]=="文本":
            text+=1
        else:
            problem("missing_id",[n])
        if any(any(child.get(k) for k in ("画面","对象ID","X坐标","Y坐标","宽度","高度"))
               for child in f.get("子记录",[])):
            problem("state_identity",[n])
    for lookup,reason in ((ids,"duplicate_page_id"),(positions,"duplicate_origin")):
        for members in lookup.values():
            if len(members)>1:problem(reason,members)
    return dict(scope="export_identity",masters=len(rows),child_records=children,
                unique_page_ids=len(ids),unkeyed_text=text,unique=bool(rows) and not problems,
                issues=dict(problems),details=details,truncated=problems.total()>len(details),
                editable_verified=False,dispatch=False)


def _line(snapshot,header=False):
    """Validate accessibility shape before interpreting even the first column."""
    require(isinstance(snapshot,(list,tuple)) and len(snapshot)==2,"无法读取数据浏览器表行")
    meta,values=snapshot
    require(isinstance(meta,(list,tuple)) and len(meta)==5 and meta[0]==129 and
            (meta[1],meta[3])==(("Report Header","25") if header else ("Report Row","28")),
            "原厂数据浏览器版本、角色或列数不符")
    require(isinstance(values,(list,tuple)) and len(values)==len(HEADER) and
            all(isinstance(v,str) and not v.startswith("HRESULT ") for v in values),"数据浏览器字段不全")
    return values


def match_report(rows,header,lines):
    """Correlate one collapsed snapshot with an independent export, irrespective of sort order."""
    require(tuple(_line(header,True))==HEADER,"原厂报表表头顺序不符")
    require(0<len(rows)==len(lines)<=1200 and identity(rows)["unique"],"主记录数或对象标识不唯一")
    pending={_key(row["fields"]):row for row in rows}
    matches=[]
    for index,line in enumerate(lines,2):
        fields=dict(zip(ROW,_line(line)))
        row=pending.pop(_key(fields),None)
        require(row is not None,"无法唯一核对原厂行的画面、ID、种类及矩形")
        different=[k for k,v in fields.items() if row["fields"].get(k,"")!=v]
        require(not different,"原厂报表与导出表不一致，字段 "+"/".join(different))
        matches.append(dict(report_child=index,csv_row=row["row"],screen=row["screen"],id=row["id"]))
    require(not pending,"未覆盖所有原厂主记录")
    return dict(scope="msaa_prefix_only",matched=len(matches),fields_per_row=len(HEADER),rows=matches,
                editable_verified=False,dispatch=False)
