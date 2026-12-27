sealed partial class Analysis
{
    public static object Compare(Snapshot before, Snapshot after)
    {
        static Analysis Read(Snapshot s)
        {
            var a=new Analysis();
            a.AddSnapshot(s);
            a.Analyze(null);
            return a;
        }
        var a=Read(before);
        var b=Read(after);
        static object Stats(Analysis x) => new
        {
            networks=x.networks.Count,modules=x.units.Count,variables=x.symbols.Count, calls=x.calls.Count, references=x.refs.Count,
            unresolved=x.refs.Count(r=>r.Scope==null), unknown=x.refs.Count(r=>r.Access=="unknown"),
            issues=x.issues.Count, diagnostics=x.issues.Take(25),warnings=x.warnings.Distinct().Take(25)
        };
        var changedPorts=a.signatures.Values.SelectMany(s=>s.Ports.Values).Except(b.signatures.Values.SelectMany(s=>s.Ports.Values)).ToArray();
        var addedPorts=b.signatures.Values.SelectMany(s=>s.Ports.Values).Except(a.signatures.Values.SelectMany(s=>s.Ports.Values)).ToArray();
        var changed=a.declarations.Keys.Union(b.declarations.Keys,Ci)
            .Where(k=>a.declarations.GetValueOrDefault(k)!=b.declarations.GetValueOrDefault(k))
            .Select(k=>new { before=a.declarations.GetValueOrDefault(k),after=b.declarations.GetValueOrDefault(k) }).ToArray();
        var removed=a.units.Select(x=>x.Name).Except(b.units.Select(x=>x.Name),Ci).ToArray();
        var affected=b.calls.Where(c=>removed.Contains(c.Target,Ci)).ToArray();
        if (before.Ext==".mnm")
        {
            static IEnumerable<string> Markers(Analysis x) => x.code.Where(c=>c.Op is "END" or "ENDH").Select(c=>c.Op);
            if (!Markers(a).SequenceEqual(Markers(b))) throw new IOException("禁止更改 END/ENDH 数量和顺序");
            var counts=a.issues.GroupBy(x=>x.Reason).ToDictionary(x=>x.Key,x=>x.Count());
            foreach (var g in b.issues.GroupBy(x=>x.Reason))
                if (g.Count()>counts.GetValueOrDefault(g.Key)) throw new IOException("助记符新增诊断：" + g.Key);
        }
        var duplicateOrder=b.schedules.Where(x=>x.EvaluationOrder.HasValue)
            .GroupBy(x=>(x.Resource,x.Task,x.EvaluationOrder)).FirstOrDefault(g=>g.Count()>1);
        if(duplicateOrder!=null) throw new IOException("同一资源和任务中执行序号重复");
        var newIssues=b.issues.Select(i=>i.Reason).Except(a.issues.Select(i=>i.Reason)).Take(20).ToArray();
        return new {before=Stats(a),after=Stats(b),changedVariables=changed.Length,changes=changed.Take(100),
            removedPorts=changedPorts.Take(100),addedPorts=addedPorts.Take(100),removedModules=removed, danglingCalls=affected.Take(100), newIssues,
            scheduleBefore=a.schedules,scheduleAfter=b.schedules,orderBefore=a.units.Select(x=>x.Name),orderAfter=b.units.Select(x=>x.Name),
            warning="静态对比仅覆盖已解析项。检查未解析引用、声明和调用点后再决定是否导入。"};
    }
}
