using KvStudioMcp.Services;

sealed partial class Analysis
{
    static readonly HashSet<string> Keywords = new(
        "IF THEN ELSIF ELSE END_IF FOR TO BY DO END_FOR WHILE END_WHILE REPEAT UNTIL END_REPEAT CASE OF END_CASE EXIT RETURN CONTINUE TRUE FALSE AND OR XOR NOT MOD AND_THEN OR_ELSE".Split(' '), Ci);

    void Structured(string source, int start, string? bookmark)
    {
        var lines = Lines(source);
        var offsets = new int[lines.Length];
        for (int i = 0; i < lines.Length; i++)
        {
            if (i > 0) offsets[i] = offsets[i - 1] + lines[i - 1].Length + 1;
            if (lines[i].Length > 32768) throw new IOException("ST 单行过长");
            if (!string.IsNullOrWhiteSpace(lines[i])) code.Add(new(Module, start + i, "ST", "ST", lines[i], bookmark));
        }
        var tokens = StSourceParser.TokenizeCode(source);
        string At(int index) => index < 0 || index >= tokens.Count ? "" : tokens[index].Text;
        // Count names per invocation before assigning directions, including the first duplicate.
        var openings = new Stack<int>();
        var occurrences = new Dictionary<string, int>(Ci);
        for (int n = 0; n < tokens.Count; n++)
        {
            if (At(n) == "(") openings.Push(n);
            else if (At(n) == ")") openings.TryPop(out _);
            else if (tokens[n].IsWord && At(n - 1) is "(" or "," && At(n + 1) is ":=" or "=>" && openings.TryPeek(out var open))
            {
                var key = Key(open.ToString(), At(n));
                occurrences[key] = occurrences.GetValueOrDefault(key) + 1;
            }
        }
        var parens = new Stack<(string? Target, int Open, bool Fb)>();
        var bindings = new Dictionary<int, (string Name, string Mode, string? Evidence, Pin? Pin)>();
        int index = 0;
        for (int i = 0; i < tokens.Count; i++)
        {
            var token = tokens[i];
            while (index + 1 < offsets.Length && token.Start >= offsets[index + 1]) index++;
            int line = start + index;
            string text = token.Text;
            if (text == "(") { parens.Push((null, i, false)); continue; }
            if (text == ")") { if (!parens.TryPop(out _)) IssueAt(line, "多余右括号"); continue; }
            if (!token.IsWord || Keywords.Contains(text)) continue;
            if (At(i + 1) == "#" || At(i - 1) == "#" ||
               (token.Start > 0 && char.IsDigit(source[token.Start - 1]))) continue;
            if (At(i - 1) == "." || At(i + 1) == ":") continue;
            int end = i;
            var indices = new List<string>();
            bool bad = false;
            while (end + 1 < tokens.Count)
            {
                if (At(end + 1) == "." && end + 2 < tokens.Count && tokens[end + 2].IsWord) { end += 2; continue; }
                if (At(end + 1) != "[") break;
                int depth = 1;
                end += 2;
                for (; end < tokens.Count; end++)
                {
                    if (At(end) == "[") depth++;
                    if (At(end) == "]" && --depth == 0) break;
                    if (tokens[end].IsWord && !Keywords.Contains(At(end)) && At(end - 1) != "#" && At(end - 1) != ".")
                    {
                        int last = end;
                        while (At(last + 1) == "." && last + 2 < tokens.Count && tokens[last + 2].IsWord) last += 2;
                        indices.Add(source[tokens[end].Start..tokens[last].End]); end = last;
                    }
                }
                if (end == tokens.Count) { bad = true; break; }
            }
            if (bad) { IssueAt(line, "下标未闭合"); break; }
            bool direct = At(i - 1) == "%" && tokens[i - 1].End == token.Start;
            if (direct && At(end + 1) == "." && At(end + 2).Length == 1 && char.IsDigit(At(end + 2)[0]))
            {
                end++;
                while (At(end + 1).Length == 1 && char.IsDigit(At(end + 1)[0]) && tokens[end].End == tokens[end + 1].Start) end++;
            }
            var value = source[tokens[direct ? i - 1 : i].Start..tokens[end].End];
            int first = direct ? i - 1 : i;
            var prev = At(first - 1);
            i = end;
            string next = At(i + 1);
            if (parens.TryPeek(out var parent) && parent.Target is string callee && prev is "(" or "," && next is ":=" or "=>")
            {
                var signature = signatures.GetValueOrDefault(callee);
                var pin = signature?.Ports.GetValueOrDefault(value);
                var direction = pin?.Access ?? (parent.Fb ? null : Direction(declarations.GetValueOrDefault(Key(callee, value))?.Origin));
                string? problem = occurrences.GetValueOrDefault(Key(parent.Open.ToString(), value)) > 1 ? "命名参数重复" :
                    signature != null && pin == null ? "未声明的形参" :
                    direction != null && (direction == "write") != (next == "=>") ? "命名参数方向与声明冲突" : null;
                if (problem != null) IssueAt(line, problem + "：" + callee + "." + value);
                bindings[i + 2] = (value, problem != null ? "unknown" : direction ?? (parent.Fb ? "unknown" : next == "=>" ? "write" : "read"),
                    problem != null ? "conflict" : direction != null ? "named_declaration" : null, pin);
                continue;
            }
            foreach (var idx in indices) Ref(line, idx, "read", "index");
            if (next == "(")
            {
                var owner = Find(value);
                var type = owner != null && Ci.Equals(owner.Name, Canonical(value)) ? owner.Type : null;
                string target = type ?? value;
                AddCall(line, target, type == null ? null : value, type == null ? "ST_call" : "FB", []);
                parens.Push((target, i + 1, type != null)); i++;
                continue;
            }
            var mode = next == ":=" || prev == "=>" ? "write" : "read";
            var op = prev == "=>" ? "=>" : next == ":=" ? ":=" : "ST";
            if (bindings.TryGetValue(first, out var binding))
                Ref(line, value, binding.Mode, op, binding.Name, binding.Evidence, binding.Pin);
            else if (parent.Fb && prev is "(" or "," && next is "," or ")")
                Ref(line, value, "unknown", op, evidence: "positional_unverified");
            else Ref(line, value, mode, op);
        }
        if (parens.Count != 0) IssueAt(start + lines.Length - 1, "调用或表达式括号未闭合");
    }
}
