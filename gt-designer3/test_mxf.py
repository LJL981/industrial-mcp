import asyncio
import csv
import json
import sys
import tempfile
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from gtd_export import records,load_export

base=Path(__file__).resolve().parent
out=base/'outputs'
path=str(out/'MXF-data.csv')


async def verify():
    params=StdioServerParameters(command=sys.executable,args=['-X','utf8',str(base/'server.py')])
    async with stdio_client(params) as (r,w), ClientSession(r,w) as session:
        await session.initialize()
        print(len((await session.list_tools()).tools),'tools')
        async def call(tool,fail=False,**params):
            result=await session.call_tool(tool,dict(path=path,**params))
            assert result.isError==fail,str(result.content)[:300]
            if not fail:
                return result.structuredContent or json.loads(result.content[0].text)
        inv=await call('gt_inventory')
        assert inv['objects']==1553 and len(inv['screens'])==37
        assert (await call('gt_inspect',screen='B-1000',limit=1))['total']==51
        matches=await call('gt_xref',device='m100')
        print('M100',matches['total'])
        servo=await call('gt_xref',device='m100',screen='B-1000')
        assert servo['total']==12 and all(i['fields']['偏置软元件']=='W000900' for i in servo['items'])
        assert (await call('gt_xref',device='M100',screen='B-15'))['items'][0]['fields']['偏置功能']=='无'
        assert not (await call('gt_xref',device='M10',screen='B-1000'))['total']
        edits=[dict(screen='B-1000',object_id=i,field='注释',old=v,new='测试'+v) for i,v in [('10033','正转'),('10039','反转')]]
        with tempfile.TemporaryDirectory() as folder:
            dest=str(Path(folder)/'draft.csv')
            await call('gt_batch_draft',changes=edits)
            assert not Path(dest).exists()
            await call('gt_batch_draft',True,changes=[dict(edits[0],old='错误')],output=dest)
            await call('gt_batch_draft',True,changes=[dict(edits[0],field='动作设置',old='点动 M100',new='点动 M101')],output=dest)
            assert not Path(dest).exists()
            await call('gt_batch_draft',changes=edits,output=dest)
            await call('gt_batch_draft',True,changes=edits,output=dest)
            old,new=load_export(path),load_export(dest)
            assert len(old)==len(new) and sum(a!=b for ra,rb in zip(old,new) for a,b in zip(ra,rb))==2
            assert {i['label'] for i in records(dest) if i['screen']=='B-1000' and i['id'] in ['10033','10039']}=={'测试正转','测试反转'}
        print('OK',inv['addresses'])


def report():
    data=records(path)
    html=(base/'viewer.html').read_text('utf8').replace('__DATA__',json.dumps(data,ensure_ascii=False).replace('<',r'\u003c'))
    (out/'MXF-画面查询.html').write_text(html,'utf8')
    with (out/'MXF-地址交叉引用.csv').open('w',encoding='utf-8-sig',newline='') as file:
        writer=csv.writer(file)
        writer.writerow(['软元件','画面','对象ID','种类','文字或注释','引用字段','字段原文','偏置功能','偏置软元件','X,Y','原表记录号'])
        refs=sorted([(d['device'],r,d) for r in data for d in r['refs']],key=lambda v:v[0])
        for device,r,d in refs:
            fields=r['fields']
            writer.writerow([device,r['screen'],r['id'],r['kind'],r['label'],d['field'],d['raw'],fields.get('偏置功能',''),fields.get('偏置软元件',''),r['xy'],d['row']])
        print(len(refs),'references')


if __name__=='__main__':
    asyncio.run(verify())
    report()
