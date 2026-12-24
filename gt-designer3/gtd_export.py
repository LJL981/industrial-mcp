from collections import Counter
import csv
import io
import re
from pathlib import Path


def load_export(path):
    file = Path(path)
    if file.suffix.lower() != '.csv' or file.stat().st_size > 48*1024**2:
        raise ValueError('需要 48 MiB 以内的 GT 数据浏览器 CSV')
    b=file.read_bytes()
    if b.startswith((b'\xff\xfe', b'\xfe\xff')):
        text=b.decode('utf16')
    else:
        try:
            text=b.decode('utf-8-sig')
        except UnicodeDecodeError:
            text=b.decode('gb18030')
    sep='\t' if '\t' in text.splitlines()[0] else ','
    return list(csv.reader(io.StringIO(text,newline=''),delimiter=sep))

token = re.compile(r'(?<![A-Z0-9_.])[A-Z]+\d[0-9A-F]*(?:\.B?\d+)?(?![A-Z0-9_.])',re.I)


def records(path):
    rows=load_export(path)
    start=next((i for i,row in enumerate(rows) if '画面' in row and '种类' in row),None)
    if start is None:
        raise ValueError('找不到中文数据浏览器表头')
    header=rows[start]
    required={'动作设置','对象ID','监视软元件','偏置软元件','X坐标','Y坐标','宽度','高度'}
    if not required.issubset(header) or len(set(header))!=len(header):
        raise ValueError('请在显示项目设置中选择全部字段，确保标题唯一')
    result=[]
    for n,row in enumerate(rows[start+1:],start+2):
        if not any(row):
            continue
        if len(row)!=len(header):
            raise ValueError(f'第 {n} 条记录列数异常')
        f={k:v for k,v in zip(header,row) if v}
        if f.get('画面'):
            item=dict(row=n,screen=f['画面'],id=f.get('对象ID',''),kind=f.get('种类','').split(' [')[0],
                      label=f.get('注释') or f.get('文本(中)') or f.get('名称',''),
                      xy=row[header.index('X坐标')]+', '+row[header.index('Y坐标')],
                      size=f.get('宽度','')+' × '+f.get('高度',''),action='',devices=[],refs=[],fields=f)
            result.append(item)
        elif result:
            item['fields'].setdefault('子记录',[]).append(dict(row=n,**f))
        else:
            raise ValueError('首条记录缺少画面')
        if f.get('动作设置'):
            item['action']=(item['action']+' / '+f['动作设置']).strip(' /')
        for key,value in f.items():
            if '软元件' not in key and key not in ('动作设置','运算式','写入运算式'):
                continue
            for device in dict.fromkeys(token.findall(value.upper())):
                item['refs'].append(dict(row=n,field=key,device=device,raw=value))
                if device not in item['devices']:
                    item['devices'].append(device)
    return result
