using System.Text;
using System.Xml;
using System.Xml.Linq;
using System.Xml.Schema;
using KvStudioMcp.Models;
using KvStudioMcp.Services;

record Item(string Id, string Kind, string Name, string Scope, string Origin, string? DataType, object? Detail)
{
    public object Summary => new { Id, Kind, Name, Scope, Origin, DataType };
}

sealed partial class Snapshot
{
    void Add(string kind, string name, string scope, string origin, object? value, string? type = null)
    {
        if (Items.Count >= (origin.StartsWith("KV16:") ? 250000 : 50000)) throw new FormatException("超过 50000 个对象上限");
        Items.Add(new((Items.Count + 1).ToString(), kind, name.Trim(), scope, origin, type, value));
    }

    public record Mnm(int ModuleType, string[] Lines);
    public static Snapshot Draft(string path, byte[] data)
    {
        var result = new Snapshot { PathName = path };
        result.Standalone(data);
        if (result.Errors.Count > 0) throw new InvalidDataException(string.Join("；", result.Errors.Take(4)));
        return result;
    }
    void Standalone(byte[] data)
    {
        try
        {
            if (Ext == ".xml") Iec(data);
            else if (Ext == ".mnm")
            {
                if (!data.AsSpan().StartsWith(new byte[] { 255, 254 })) throw new FormatException("需要 UTF-16LE BOM 助记符");
                var lines = new UnicodeEncoding(false, true, true).GetString(data, 2, data.Length - 2).ReplaceLineEndings("\n").Split('\n');
                if (lines.Length < 3 || !System.Text.RegularExpressions.Regex.IsMatch(lines[0], @"^DEVICE:\d+$") ||
                    !lines[1].StartsWith(";MODULE:") || !lines[2].StartsWith(";MODULE_TYPE:") ||
                    !int.TryParse(lines[2][13..], out int kind) || kind < 0) throw new FormatException("助记符文件头无效");
                var name = lines[1][8..].Trim();
                if (!StringComparer.OrdinalIgnoreCase.Equals(name, Path.GetFileNameWithoutExtension(PathName)))
                    Warnings.Add("文件名与模块名不符，按文件头标识模块");
                Add("mnemonic", name, "", "MNM", new Mnm(kind, lines));
                Unread.Add("无原厂图形坐标，助记符不能用于证明梯形图布局");
            }
            else
            {
                var text = data.AsSpan().StartsWith(new byte[]{255,254}) ? new UnicodeEncoding(false,false,true).GetString(data,2,data.Length-2) :
                    data.AsSpan().StartsWith(new byte[]{254,255}) ? new UnicodeEncoding(true,false,true).GetString(data,2,data.Length-2) :
                    new UTF8Encoding(false,true).GetString(data).TrimStart('\uFEFF');
                if (text.Contains('\0')) throw new FormatException("文本含空字符，请确认编码");
                if (Ext == ".st") St(text);
                else Tsv(text);
            }
        }
        catch (Exception ex) when (ex is XmlException or FormatException or DecoderFallbackException or XmlSchemaException)
        {
            Errors.Add(ex.Message);
        }
        if (Items.Count == 0) Errors.Add("没有识别到支持的对象");
        foreach (var item in Items)
        {
            if (string.IsNullOrWhiteSpace(item.Name)) Errors.Add("对象 " + item.Id + " 名称为空");
            if (item.Kind == "variable" && string.IsNullOrWhiteSpace(item.DataType))
                Errors.Add("变量类型为空：" + item.Name);
        }
        foreach (var group in Items.GroupBy(i => (i.Kind == "variable" ? "var" : "decl") + "\0" + i.Scope + "\0" + i.Name,
            StringComparer.OrdinalIgnoreCase).Where(g => g.Count() > 1))
            Errors.Add("同作用域重复声明：" + group.First().Scope + "/" + group.First().Name);
        foreach (var g in Items.Where(i => i.Detail is IecVarDef v && !string.IsNullOrWhiteSpace(v.AssignedDevice))
                 .GroupBy(i => ((IecVarDef)i.Detail!).AssignedDevice!.Trim(), StringComparer.OrdinalIgnoreCase).Where(g => g.Count() > 1))
            Warnings.Add("地址重复，需核对别名：" + g.Key + " (" + string.Join(",", g.Select(i => i.Name)) + ")");
    }

    public IecProjectPayload? Payload;
    public bool UnsupportedUpdateSection, UnsupportedGenerationSection;
    void St(string text)
    {
        var tokens=StSourceParser.TokenizeCode(text);
        UnsupportedGenerationSection=tokens.Any(t=>t.IsWord && t.Text.ToUpperInvariant() is "VAR_TEMP" or "VAR_EXTERNAL" or "PERSISTENT");
        UnsupportedUpdateSection = tokens.Any(t => t.IsWord && t.Text.ToUpperInvariant() is
            "VAR_TEMP" or "VAR_EXTERNAL" or "VAR_INPUT" or "VAR_OUTPUT" or "VAR_IN_OUT" or "PERSISTENT" or "RETAIN" or "CONSTANT");
        var p = Payload = StSourceParser.Read(text, Warnings);
        if (Warnings.Count != 0) Unread.Add("存在未覆盖的声明，详见 warnings");
        void Vars(string scope, string section, List<IecVarDef>? vars)
        {
            foreach (var v in vars ?? []) Add("variable", v.Name, scope, section, v, v.DataType);
        }
        Vars("", "VAR_GLOBAL", p.GlobalVars);
        foreach (var o in p.Structs!)
        {
            Add("struct", o.Name, "", "ST", o); Vars(o.Name, "STRUCT", o.Members);
        }
        foreach (var o in p.FunctionBlocks!)
        {
            Add("function_block", o.Name, "", "ST", o);
            Vars(o.Name, "VAR_INPUT", o.InputVars); Vars(o.Name, "VAR_OUTPUT", o.OutputVars);
            Vars(o.Name, "VAR_IN_OUT", o.InoutVars); Vars(o.Name, "VAR/VAR_TEMP", o.LocalVars);
        }
        foreach (var o in p.Functions!)
        {
            Add("function", o.Name, "", "ST", o, o.ReturnType);
            Vars(o.Name, "VAR_INPUT", o.InputVars); Vars(o.Name, "VAR_OUTPUT", o.OutputVars);
            Vars(o.Name, "VAR_IN_OUT", o.InoutVars); Vars(o.Name, "VAR/VAR_TEMP", o.LocalVars);
        }
        foreach (var o in p.Programs!)
        {
            Add("program", o.Name, "", "ST", o); Vars(o.Name, "VAR/VAR_TEMP", o.LocalVars);
        }
        Unread.Add("ST 全量语法、语义和跨文件依赖未验证");
    }

    static readonly Lazy<XmlSchemaSet> Schema = new(() =>
    {
        var set = new XmlSchemaSet { XmlResolver = null };
        using var stream = typeof(Snapshot).Assembly.GetManifestResourceStream("iec.xsd")!;
        using var r = XmlReader.Create(stream, new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null });
        set.Add(null, r); set.Compile(); return set;
    });

    void Iec(byte[] data)
    {
        Xsd = "invalid";
        XNamespace ns = "www.iec.ch/public/TC65SC65BWG7TF10";
        var doc = Xml(data);
        if (doc.Root?.Name != ns + "Project") throw new FormatException("仅支持 IEC 61131-10 Ed.1 Project");
        doc.Validate(Schema.Value, (_, e) => { if (Errors.Count < 20) Errors.Add("XSD " + e.Message); });
        if (Errors.Count > 0) return;
        Xsd = "valid";
        foreach (var el in doc.Descendants().Where(x => x.Name.Namespace == ns))
        {
            string? kind = el.Name.LocalName switch
            {
                "FunctionBlock" => "function_block",
                "Function" => "function",
                "Program" => "program",
                "ProgramInstance" => "program_instance",
                "Task" => "task",
                "DataTypeDecl" => "type",
                "Variable" or "Member" => "variable",
                _ => null
            };
            if (kind == null) continue;
            string name = (string?)el.Attribute("name") ?? "";
            string scope = string.Join("/", el.Ancestors().Reverse()
                .Where(x => x.Name.LocalName != "ContentHeader").Select(x => (string?)x.Attribute("name")).Where(x => x != null));
            var body = el.Element(ns + "MainBody")?.Descendants(ns + "ST").FirstOrDefault()?.Value;
            if (body != null) StSourceParser.CheckBody(body);
            var type = el.Element(ns + "Type")?.Element(ns + "TypeName")?.Value;
            if (kind == "variable" && type == null && el.Element(ns + "Type") is { } spec) type = spec.ToString();
            if (kind is "function_block" or "function" or "program" && body == null)
                Unread.Add(scope + "/" + name + " 未提取 ST 正文");
            var addressNode = el.Element(ns + "Address");
            var address = (string?)addressNode?.Attribute("address");
            if (addressNode != null)
            {
                if ((string?)addressNode.Attribute("notYetFixed") is "true" or "1") address = null;
                else if (!string.IsNullOrEmpty(address) && !address.StartsWith('%') && addressNode.Attribute("location") is { } loc)
                    address = "%" + loc.Value + (string?)addressNode.Attribute("size") + address;
            }
            Add(kind, name, scope, el.Parent!.Name.LocalName, new
            {
                address,
                line = ((IXmlLineInfo)el).LineNumber,
                associatedTask = (string?)el.Attribute("associatedTaskName"),
                evaluationOrder = (ulong?)el.Attribute("evaluationOrder"),
                typeName = (string?)el.Attribute("typeName"),
                parameterOrder = (uint?)el.Attribute("orderWithinParamSet"),
                stCode = body,
                comment = el.Element(ns + "Documentation")?.Value,
                xml = el.ToString(SaveOptions.DisableFormatting)
            }, type);
        }
        Unread.Add("仅索引 IEC 类型、程序、函数、功能块和变量，未解析图形网络");
    }

    public List<string[]> KvRows { get; private set; } = [];
    void Tsv(string text)
    {
        var rows = text.ReplaceLineEndings("\n").Split('\n');
        if (rows[0].StartsWith("模块名\t变量名\t"))
        {
            if (rows[0] != "模块名\t变量名\t数据类型\t分配目标\t值\t保持\t常数\tOPC UA\t" + string.Join("\t", Enumerable.Range(1, 8).Select(n => "注释 " + n))) throw new FormatException("原厂变量表头不匹配");
            for (int n = 1; n < rows.Length; n++)
            {
                if (n == rows.Length - 1 && rows[n] == "") break;
                var f = rows[n].Split('\t');
                if (f.Length != 16 || string.IsNullOrWhiteSpace(f[0]) || f[5] is not ("TRUE" or "FALSE" or "") || f[6] is not ("TRUE" or "FALSE" or "")) throw new FormatException($"第 {n + 1} 行不是已验证的原厂变量格式");
                var v = new IecVarDef(f[1], f[2], f[4], f[8], f[5] == "TRUE", f[6] == "TRUE", f[3]);
                KvRows.Add(f);
                Add("variable", v.Name, f[0] == "全局" ? "" : f[0], "KV16:" + (n + 1), v, v.DataType);
            }
            return;
        }
        for (int i = 0; i < rows.Length; i++)
        {
            if (string.IsNullOrWhiteSpace(rows[i]) && !rows[i].Contains('\t')) continue;
            var f = rows[i].Split('\t');
            if (f.Length != 9) { Errors.Add($"第 {i + 1} 行应为 9 列，实际 {f.Length} 列"); continue; }
            if (i == 0 && f[0] is "变量名" or "变量名称" or "Name" && f[1] is "数据类型" or "DataType") continue;
            foreach (int col in new[] { 4, 5, 7 })
                if (f[col].Trim().ToUpperInvariant() is not ("" or "TRUE" or "FALSE"))
                    Errors.Add($"第 {i + 1} 行第 {col + 1} 列应为布尔值或空白");
            var v = new IecVarDef(f[0].Trim(), f[1].Trim(), f[3], f[8], f[4].Trim().Equals("TRUE", StringComparison.OrdinalIgnoreCase),
                f[5].Trim().Equals("TRUE", StringComparison.OrdinalIgnoreCase), f[2].Trim());
            Add("variable", v.Name, "", "TSV:" + (i + 1), v, v.DataType);
        }
    }
}
