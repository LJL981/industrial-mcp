using System.Text.RegularExpressions;

sealed partial class Analysis
{
    static readonly Regex Operand = new(@"^[\p{L}_][\w]*(?:\[[^\]]+\]|\.[\w]+)*$", RegexOptions.CultureInvariant);
    void OperandRef(int line, string arg, string mode, string op, string? parameter = null, string? evidence = null, Pin? pin = null)
    {
        if (arg == "???") { IssueAt(line, "参数占位符 ???，未核实"); return; }
        if (!Operand.IsMatch(arg) || arg.ToUpperInvariant() is "TRUE" or "FALSE") return;
        Ref(line, arg, mode, op, parameter, evidence, pin);
        foreach (Match m in Regex.Matches(arg, @"\[([^\]]+)\]"))
            foreach (Match idx in Regex.Matches(m.Groups[1].Value, @"(?<![\w#])[\p{L}_][\w.]*"))
                Ref(line, idx.Value, "read", "index");
    }

    void Ladder()
    {
        var lines = current.Lines;
        var starts = new List<int>();
        int firstLogic = logic.Count, firstIssue = issues.Count, firstCall = calls.Count;
        void StartNetwork(int row)
        {
            if (starts.Count==0 || starts[^1]!=row) starts.Add(row);
        }
        var blocks = new Stack<string?>();
        var branches = new Stack<(string? Value, int Depth)>();
        string? acc = null, bookmark = null;
        bool output = false;
        int line = 0, initialCount = code.Count;
        void Clear()
        {
            blocks.Clear(); branches.Clear(); acc = null; output = false;
        }
        void Load(string? term)
        {
            if (output && branches.Count == 0) StartNetwork(line);
            if (output) { blocks.Clear(); acc = null; }
            if (acc != null) blocks.Push(acc);
            acc = term;
            output = false;
        }
        string? Join(string? a, string op, string? b)
        {
            if (a == null || b == null) { IssueAt(line, "缺少逻辑条件"); return null; }
            if (a.Length + b.Length > 4096) { IssueAt(line, "逻辑表达式超长"); return null; }
            return $"({a} {op} {b})";
        }
        void Emit(string op, string target)
        {
            if (acc == null || blocks.Count != 0) IssueAt(line, "输出条件不完整：" + target);
            logic.Add(new(Module, line, op, target, blocks.Count == 0 ? acc : null, bookmark));
            output = true;
        }
        for (int i = 3; i < lines.Length; i++)
        {
            line = i + 1;
            var text = lines[i].Trim();
            if (text.Length == 0 || text.StartsWith(';')) continue;
            if (text.Length > 32768) throw new IOException("助记符单行过长");
            var parts = text.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries);
            string op = parts[0].ToUpperInvariant();
            var args = parts[1..];
            string x = args.FirstOrDefault() ?? "";
            if (starts.Count==0 || op=="AREA_ST") StartNetwork(line);
            if (op == "BOOKMARK") bookmark = i + 1 < lines.Length && lines[i + 1].StartsWith(';') ? lines[i + 1][1..] : null;
            code.Add(new(Module, line, "MNM", op, lines[i], bookmark));
            if (op is "BOOKMARK" or "RUNG_COMMENT") continue;
            if (op is "BOX_ST" or "AREA_ST")
            {
                int start = i + 1;
                while (i + 1 < lines.Length && lines[i + 1].StartsWith(';')) i++;
                var body = string.Join("\n", lines[start..(i + 1)].Select(s => s[1..]));
                if (!string.IsNullOrWhiteSpace(body))
                {
                    language = "ST";
                    Structured(body, start + 1, bookmark);
                    language = "MNM";
                    if (op == "BOX_ST") Emit(op, "ST");
                }
                else IssueAt(line, "ST 区无正文");
                continue;
            }
            if (op is "MPS" or "MRD" or "MPP")
            {
                if (op == "MPS") branches.Push((acc, blocks.Count));
                else if (branches.TryPeek(out var saved))
                {
                    if (op == "MPP") branches.Pop();
                    if (blocks.Count != saved.Depth) { IssueAt(line, "分支深度不一致"); Clear(); continue; }
                    acc = saved.Value;
                }
                else { IssueAt(line, "分支栈为空"); Clear(); }
                output = false;
                continue;
            }
            if (op is "ANL" or "ORL")
            {
                if (blocks.TryPop(out var left)) acc = Join(left, op == "ANL" ? "AND" : "OR", acc);
                else { IssueAt(line, "没有可合并的逻辑块"); Clear(); }
                output = false;
                continue;
            }
            if (op is "END" or "ENDH")
            {
                if (acc!=null && !output) IssueAt(line,"未完成的逻辑条件");
                if (branches.Count > 0 || blocks.Count > 0) IssueAt(line, "逻辑栈未闭合");
                Clear(); continue;
            }
            if (op is "LD" or "LDB" or "LDP" or "LDF" or "AND" or "ANB" or "OR" or "ORB")
            {
                if (args.Length != 1) { IssueAt(line, "触点操作数数量不符"); Clear(); continue; }
                OperandRef(line, x, "read", op);
                var term = op switch
                {
                    "LDB" or "ANB" or "ORB" => "NOT " + x,
                    "LDP" => "RISE(" + x + ")",
                    "LDF" => "FALL(" + x + ")",
                    _ => x
                };
                if (op.StartsWith("LD")) Load(term);
                else { acc = Join(acc, op.StartsWith("OR") ? "OR" : "AND", term); output = false; }
                continue;
            }
            if (op is "OUT" or "SET" or "RES" or "RST")
            {
                if (args.Length != 1) { IssueAt(line, "输出操作数数量不符"); Clear(); continue; }
                OperandRef(line, x, "write", op); Emit(op, x); continue;
            }
            bool fb = op is "FBEXEC" or "FBEAND" or "FBELD" or "FBEOR";
            if (fb || op is "FUN" or "FUNAND" or "FUNLD" or "FUNOR" or "CALL")
            {
                if (args.Length < (fb ? 2 : 1)) { IssueAt(line, "调用目标缺失"); Clear(); continue; }
                var parameters = args[(fb ? 2 : 1)..];
                var instance = fb ? args[1] : null;
                var pins = fb ? Pins(x, parameters.Length, line) : null;
                if (pins != null && instance != null && Find(instance) is { Type: string declared } symbol &&
                    Ci.Equals(Canonical(instance), symbol.Name) && !Ci.Equals(declared, x))
                {
                    IssueAt(line, $"实例类型与 FB 不符：{instance} ({declared}) / {x}");
                    pins = null;
                }
                if (op.StartsWith("FUN") && !types.Contains(x) && !signatures.ContainsKey(x))
                    pins=FunctionPins(x,parameters.Length,line);
                AddCall(line, x, instance, fb ? "FB" : op == "CALL" ? "CALL" : "function", parameters, pins);
                string fn = x.ToUpperInvariant();
                bool builtin = op.StartsWith("FUN") && !types.Contains(x);
                bool comparison = builtin && parameters.Length == 2 && fn is "LT" or "LE" or "GT" or "GE" or "EQ" or "NE";
                bool move = builtin && fn == "MOVE" && parameters.Length == 2;
                // Observed KV-X exported functions with the return operand first. Keep the inference visible.
                bool resultFirst = builtin && ((fn is "ADD" or "SUB" or "GETARYCOUNT" && parameters.Length == 3)
                    || (fn == "LEN" && parameters.Length == 2) || (fn == "CONCAT" && parameters.Length >= 3));
                for (int j = 0; j < parameters.Length; j++)
                {
                    var mode = pins?[j].Access ?? (comparison ? "read" : move ? (j == 0 ? "read" : "write") : resultFirst ? (j == 0 ? "write" : "read") : "unknown");
                    OperandRef(line, parameters[j], mode, op + " " + x, pins?[j].Name,
                        pins?[j].Source == "kv12_function" ? "manual_result_first" : pins?[j].Source == ManualSource ? "manual_ld" : pins != null ? "explicit_order_declaration" : resultFirst ? "inferred_result_first" : mode == "unknown" ? null : "instruction", pins?[j]);
                }
                var term = $"{instance ?? x}({string.Join(", ", parameters)})";
                if (op.EndsWith("LD")) Load(term);
                else if (op.EndsWith("AND") || op.EndsWith("OR"))
                {
                    if (move) logic.Add(new(Module, line, op, parameters[1], acc, bookmark));
                    acc = Join(acc, op.EndsWith("AND") ? "AND" : "OR", term);
                    output = false;
                }
                else Emit(op, move ? parameters[1] : instance ?? x);
                continue;
            }
            IssueAt(line, "未支持指令 " + op + "，后续条件重新建立");
            foreach (var a in args) OperandRef(line, a, "unknown", op);
            Clear();
        }
        if (branches.Count > 0 || blocks.Count > 0) IssueAt(line, "逻辑栈未闭合");
        if (code.Count == initialCount) IssueAt(1, "仅有文件头或注释");
        if (acc != null && !output && blocks.Count == 0) IssueAt(line, "未完成的逻辑条件");
        IndexNetworks(starts, initialCount, firstLogic, firstIssue, firstCall);
    }
}
