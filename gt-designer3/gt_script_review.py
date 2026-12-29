"""GOT3000 68.6 / 68.8 / 68.13. Compare text and observations, never run a script."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from typing import Annotated,Literal

from pydantic import Field

from gt_checks import require
from gt_contracts import ObjectExport,Spec

Screen=Annotated[str,Field(pattern=r"^[BW]-[1-9][0-9]{0,3}$")]
Order=Annotated[int,Field(ge=1,le=256)]
Word=Annotated[int,Field(ge=0,le=65535)]
CHANNELS={"basic":200,"superimpose_1":210,"superimpose_2":220,
          **{f"overlap_{i}":300+10*i for i in range(1,6)}}


class Binding(Spec):
    screen: Screen
    order: Order
    number: int = Field(ge=1,le=32767)
    trigger: str = Field(min_length=1,max_length=40)
    data_format: str = Field(min_length=1,max_length=40)
    source: ObjectExport = Field(description="同一批使用独立目录下的全部 TXT 文件。path 为绝对路径，sha256 按原始字节计算。")


class ScriptSample(Spec):
    """One explicit direct-screen expectation and one captured latest history record."""
    screen: Screen
    order: Order
    base: str = Field(pattern=r"^B-[1-9][0-9]{0,3}$")
    channel: Literal["basic","superimpose_1","superimpose_2","overlap_1","overlap_2",
                     "overlap_3","overlap_4","overlap_5"]
    gs396: Word
    gs398: Word
    gs399: Word
    gs158: int = Field(ge=-1,le=65535)
    gd_start: Word | None = None
    words: list[Word] | None = Field(None,min_length=8,max_length=8)


class ScriptReview(Spec):
    expected: list[Binding] = Field(min_length=1,max_length=256)
    before_save: list[Binding] | None = Field(None,max_length=256)
    cold_reopen: list[Binding] | None = Field(None,max_length=256)
    samples: list[ScriptSample] = Field(default_factory=list,max_length=128)


def _body(raw):
    encoding="utf-16" if raw.startswith((b"\xff\xfe",b"\xfe\xff")) else "utf-8-sig"
    text=raw.decode(encoding)
    require(text.strip() and "\x00" not in text,"脚本为空或编码不支持")
    return sha256(text.replace("\r\n","\n").encode("utf-8")).hexdigest()


def _files(bindings,used):
    """Import All can overwrite same-name scripts. Reject omitted siblings and stage reuse."""
    from gt_recheck import _file
    files={}
    names={}
    numbers={}
    entries={}
    directory=None
    size=0
    for b in bindings:
        key=(b.screen,b.order)
        require(key not in entries,"同一画面的脚本顺序重复")
        p=Path(b.source.path)
        require(p.suffix.lower()==".txt" and p.stem==p.stem.strip() and not p.stem.endswith("."),
                "每个脚本须有明确的 TXT 文件名")
        if p not in files:
            require(_file(p)==b.source.sha256,"脚本文件摘要不符")
            directory=directory or p.parent
            require(directory==p.parent,"同一批脚本须来自同一目录")
            stat=p.stat()
            size+=stat.st_size
            require(stat.st_size<=1024*1024 and size<=8*1024*1024,"单个脚本或一批正文超限")
            identity=(stat.st_dev,stat.st_ino)
            require(identity not in used,"脚本文件不能在不同阶段复用或另取文件名")
            used.add(identity)
            with p.open("rb") as f:
                raw=f.read(1024*1024+1)
            require(len(raw)==stat.st_size and sha256(raw).hexdigest()==b.source.sha256,"核对期间脚本文件变化")
            files[p]=dict(name=p.stem,sha256=b.source.sha256,body_sha256=_body(raw))
        doc=files[p]
        require(doc["sha256"]==b.source.sha256 and p.stem==doc["name"] and
                numbers.setdefault(b.number,p)==p and names.setdefault(p.stem.casefold(),b.number)==b.number,
                "脚本号、文件名或正文摘要互相冲突")
        entries[key]=dict(screen=b.screen,order=b.order,number=b.number,trigger=b.trigger,
                          data_format=b.data_format,**doc)
    if directory:
        found=set()
        for f in directory.iterdir():
            if f.suffix.lower()==".txt":
                require(f in files and f not in found,"目录包含未声明或同名的 TXT，不能整批导入")
                found.add(f)
        require(found==set(files) and all(_file(p)==doc["sha256"] for p,doc in files.items()),
                "脚本目录或文件在核对中变化")
    return entries


def _compare(expected,actual):
    if actual is None:
        return dict(status="absent")
    changes=[]
    recoded=[]
    for screen,order in sorted(expected.keys()|actual.keys()):
        k=screen,order
        a,b=expected.get(k),actual.get(k)
        if not a or not b:
            changes.append(dict(screen=screen,order=order,reason="missing" if a else "extra"))
            continue
        fields=[f for f in ("number","name","trigger","data_format","body_sha256") if a[f]!=b[f]]
        if fields:
            changes.append(dict(screen=screen,order=order,reason="changed",fields=fields))
        if a["sha256"]!=b["sha256"] and a["body_sha256"]==b["body_sha256"]:
            recoded.append(dict(screen=screen,order=order))
    return dict(status="mismatch" if changes else "matched",changes=changes,
                encoding_or_crlf_only=recoded,entries=list(actual.values()))


def latest(sample,expected,screens):
    """Decode the 8-word detail format. A called screen differs from its caller by +1/+2."""
    s=sample
    target=expected.get((s.screen,s.order))
    basic=s.screen.startswith("B-")
    require(target and s.base in screens and ((basic and s.channel=="basic" and s.base==s.screen)
                or (not basic and s.channel!="basic")),"采样没有对应的直接显示页、通道或执行顺序")
    require((s.gd_start is None)==(s.words is None),"最新记录的 GD 首号和八个字须同时提供")
    limit=min(5000,s.gs398,(65536-s.gs396)//8)
    index=-1 if s.gs158==65535 else s.gs158
    result=dict(screen=s.screen,order=s.order,base=s.base,channel=s.channel,capacity=limit,
                latest_index=index,stop_when_full=bool(s.gs399&2),status="unknown",freshness_verified=False)
    if not s.gs399&1 or s.gs399&512 or not limit or index<0:
        return dict(**result,reason="disabled" if not s.gs399&1 else "screen_filtered" if s.gs399&512
                    else "no_capacity" if not limit else "no_record")
    if index>=limit:
        result.update(status="mismatch",reason="invalid_latest_index")
        return result
    expected_start=s.gs396+8*index
    result["expected_gd_start"]=expected_start
    if s.words is None:
        return dict(**result,reason="missing_words")
    names=("script_type","screen_number","script_number","order","display_type","base_number","reserved6","reserved7")
    values=[2 if basic else 3,int(s.screen[2:]),target["number"],s.order,CHANNELS[s.channel],int(s.base[2:]),0,0]
    changed=[k for k,a,b in zip(names,values,s.words) if a!=b]
    if s.gd_start!=expected_start:
        changed.append("gd_start")
    display=s.words[4]
    called={display-c for c in CHANNELS.values()}&{1,2}
    result.update(status="mismatch" if changed else "matched",differences=changed,
                  called_page={1:"basic",2:"window"}.get(next(iter(called),None)),
                  observed=dict(zip(names,s.words)),expected=dict(zip(names,values)))
    return result


def review(plan,request):
    require(plan.series==3000,"画面脚本核对仅按 GOT3000 手册定义")
    screens={p.screen for p in plan.pages}
    require(len(screens)==len(plan.pages) and all(b.screen in screens and
            b.trigger in ("通常","关闭画面时") and b.data_format in ("有符号BIN16","无符号BIN16")
            for b in request.expected),"目标页、触发类型或脚本数据格式超出核对范围")
    used=set()
    expected=_files(request.expected,used)
    stages={name:_compare(expected,None if bindings is None else _files(bindings,used))
            for name,bindings in (("before_save",request.before_save),("cold_reopen",request.cold_reopen))}
    history=[latest(s,expected,screens) for s in request.samples]
    return dict(scope="caller_files_and_observations",expected=list(expected.values()),**stages,
                bindings_matched=all(d["status"]=="matched" for d in stages.values()),
                history=history,history_counts=dict(Counter(r["status"] for r in history)),
                dispatch=False,syntax_verified=False,native_verified=False,runtime_verified=False,
                feedback_verified=False,delivery_ready=False)
