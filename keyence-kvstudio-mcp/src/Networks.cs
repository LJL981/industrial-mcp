sealed partial class Analysis
{
    record Network(string Module,int Number,int StartLine,int EndLine,string? Bookmark,
        Code[] Instructions,Logic[] Outputs,Call[] Calls,Issue[] Diagnostics);
    readonly List<Network> networks=[];
    void IndexNetworks(List<int> starts,int firstCode,int firstLogic,int firstIssue,int firstCall)
    {
        if (starts.Count==0) return;
        int Group(int n)
        {
            var index=starts.BinarySearch(n);
            return index>=0 ? index : Math.Max(0,~index-1);
        }
        var instructions=code.Skip(firstCode).ToLookup(c=>Group(c.Line));
        var outputs=logic.Skip(firstLogic).ToLookup(c=>Group(c.Line));
        var faults=issues.Skip(firstIssue).ToLookup(c=>Group(c.Line));
        var invocations=calls.Skip(firstCall).ToLookup(c=>Group(c.Line));
        for(int i=0;i<starts.Count;i++)
        {
            var steps=instructions[i].ToArray();
            networks.Add(new(Module,i+1,starts[i],i+1<starts.Count?starts[i+1]-1:current.Lines.Length,
                steps.FirstOrDefault()?.Bookmark,steps,outputs[i].ToArray(),invocations[i].ToArray(),faults[i].ToArray()));
        }
    }
}
