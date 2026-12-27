using System.Text;
using System.Text.RegularExpressions;
using System.Xml;
using System.Xml.Linq;
using System.Xml.Schema;
using KvStudioMcp.Models;

namespace KvStudioMcp.Services;

public static partial class IecXmlGenerator
{
    public static readonly XNamespace PpxNs = "www.iec.ch/public/TC65SC65BWG7TF10";
    public static readonly XNamespace XsiNs = "http://www.w3.org/2001/XMLSchema-instance";

    [GeneratedRegex(@"^ARRAY\s*\[\s*(?<dims>[^\]]+)\s*\]\s*OF\s+(?<base>.+)$", RegexOptions.IgnoreCase | RegexOptions.Compiled)]
    private static partial Regex ArrayTypeRegex();

    public static XDocument BuildDocument(IecProjectPayload payload)
    {
        var globalNs = new XElement(PpxNs + "GlobalNamespace");

        // 1. Structs / User-defined DataTypes
        if (payload.Structs is not null)
        {
            foreach (var st in payload.Structs)
            {
                var structSpec = new XElement(PpxNs + "UserDefinedTypeSpec",
                    new XAttribute(XsiNs + "type", "StructTypeSpec"));

                foreach (var m in st.Members)
                {
                    structSpec.Add(BuildVariableElement("Member", m));
                }

                var dtDecl = new XElement(PpxNs + "DataTypeDecl",
                    new XAttribute("name", st.Name));
                AddDocumentation(dtDecl, st.Comment);
                dtDecl.Add(structSpec);
                globalNs.Add(dtDecl);
            }
        }

        // 2. Functions
        if (payload.Functions is not null)
        {
            foreach (var fn in payload.Functions)
            {
                var fnElem = new XElement(PpxNs + "Function",
                    new XAttribute("name", fn.Name));
                AddDocumentation(fnElem, fn.Comment);
                fnElem.Add(new XElement(PpxNs + "ResultType", BuildTypeContent(fn.ReturnType)));

                var paramSet = BuildParameterSet(fn.InputVars, fn.OutputVars, fn.InoutVars, injectEnEno: true);
                if (paramSet is not null) fnElem.Add(paramSet);

                if (fn.LocalVars is { Count: > 0 })
                {
                    var tempVars = new XElement(PpxNs + "TempVars");
                    foreach (var v in fn.LocalVars) tempVars.Add(BuildVariableElement("Variable", v));
                    fnElem.Add(tempVars);
                }

                fnElem.Add(BuildStMainBody(fn.StCode));
                globalNs.Add(fnElem);
            }
        }

        // 3. FunctionBlocks (KV-X reserves orderWithinParamSet 0=EN, 1=ENO!)
        if (payload.FunctionBlocks is not null)
        {
            foreach (var fb in payload.FunctionBlocks)
            {
                var fbElem = new XElement(PpxNs + "FunctionBlock",
                    new XAttribute("name", fb.Name));
                AddDocumentation(fbElem, fb.Comment);

                var paramSet = BuildParameterSet(fb.InputVars, fb.OutputVars, fb.InoutVars, injectEnEno: true);
                if (paramSet is not null) fbElem.Add(paramSet);

                if (fb.LocalVars is { Count: > 0 })
                {
                    foreach (var varsElem in BuildGroupedPrivateVars(fb.LocalVars))
                        fbElem.Add(varsElem);
                }

                fbElem.Add(BuildStMainBody(fb.StCode));
                globalNs.Add(fbElem);
            }
        }

        // 4. Programs
        if (payload.Programs is not null)
        {
            foreach (var prg in payload.Programs)
            {
                var prgElem = new XElement(PpxNs + "Program",
                    new XAttribute("name", prg.Name));
                AddDocumentation(prgElem, prg.Comment);

                if (prg.GlobalVars is { Count: > 0 })
                {
                    prgElem.Add(BuildVarList("GlobalVars", prg.GlobalVars));
                }

                if (prg.LocalVars is { Count: > 0 })
                {
                    foreach (var varsElem in BuildGroupedPrivateVars(prg.LocalVars))
                        prgElem.Add(varsElem);
                }

                prgElem.Add(BuildStMainBody(prg.StCode));
                globalNs.Add(prgElem);
            }
        }

        // 5. Instances / Configuration / GlobalVars
        var instances = new XElement(PpxNs + "Instances");
        if (payload.GlobalVars is { Count: > 0 })
        {
            var config = new XElement(PpxNs + "Configuration",
                new XAttribute("name", "Config0"),
                BuildVarList("GlobalVars", payload.GlobalVars));
            instances.Add(config);
        }

        var root = new XElement(PpxNs + "Project",
            new XAttribute("xmlns", PpxNs.NamespaceName),
            new XAttribute(XNamespace.Xmlns + "xsi", XsiNs.NamespaceName),
            new XAttribute("schemaVersion", "1.0"),
            new XElement(PpxNs + "FileHeader",
                new XAttribute("companyName", "KvStudioMcp"),
                new XAttribute("productName", "kvstudio-mcp"),
                new XAttribute("productVersion", "1.0.0")),
            new XElement(PpxNs + "ContentHeader",
                new XAttribute("name", string.IsNullOrWhiteSpace(payload.ProjectName) ? "AiGenerated" : payload.ProjectName),
                new XAttribute("version", "1.0"),
                new XAttribute("creationDateTime", DateTime.Now.ToString("yyyy-MM-ddTHH:mm:ss"))),
            new XElement(PpxNs + "Types", globalNs),
            instances);

        return new XDocument(new XDeclaration("1.0", "utf-8", null), root);
    }

    private static XElement? BuildParameterSet(
        List<IecVarDef>? inputs,
        List<IecVarDef>? outputs,
        List<IecVarDef>? inouts,
        bool injectEnEno)
    {
        var inList = inputs?.ToList() ?? new List<IecVarDef>();
        var outList = outputs?.ToList() ?? new List<IecVarDef>();
        var inoutList = inouts?.ToList() ?? new List<IecVarDef>();

        // KV STUDIO KV-X maps parameter slot 0 -> EN and slot 1 -> ENO.
        // Always ensure EN (0) and ENO (1) exist so user variables never get overwritten to EN/ENO!
        if (injectEnEno)
        {
            if (!inList.Any(v => string.Equals(v.Name, "EN", StringComparison.OrdinalIgnoreCase)))
            {
                inList.Insert(0, new IecVarDef("EN", "BOOL"));
            }
            if (!outList.Any(v => string.Equals(v.Name, "ENO", StringComparison.OrdinalIgnoreCase)))
            {
                outList.Insert(0, new IecVarDef("ENO", "BOOL"));
            }
        }

        if (inList.Count == 0 && outList.Count == 0 && inoutList.Count == 0)
            return null;

        var paramSet = new XElement(PpxNs + "Parameters");
        uint nextOrder = 2;

        if (inList.Count > 0)
        {
            var inputVars = new XElement(PpxNs + "InputVars");
            foreach (var v in inList)
            {
                uint order = string.Equals(v.Name, "EN", StringComparison.OrdinalIgnoreCase) ? 0u : nextOrder++;
                inputVars.Add(BuildVariableElement("Variable", v, order));
            }
            paramSet.Add(inputVars);
        }

        if (outList.Count > 0)
        {
            var outputVars = new XElement(PpxNs + "OutputVars");
            foreach (var v in outList)
            {
                uint order = string.Equals(v.Name, "ENO", StringComparison.OrdinalIgnoreCase) ? 1u : nextOrder++;
                outputVars.Add(BuildVariableElement("Variable", v, order));
            }
            paramSet.Add(outputVars);
        }

        if (inoutList.Count > 0)
        {
            var inoutVars = new XElement(PpxNs + "InoutVars");
            foreach (var v in inoutList)
            {
                inoutVars.Add(BuildVariableElement("Variable", v, nextOrder++));
            }
            paramSet.Add(inoutVars);
        }

        return paramSet;
    }

    private static readonly HashSet<string> ElementaryScalarTypes = new(StringComparer.OrdinalIgnoreCase)
    {
        "BOOL", "BYTE", "WORD", "DWORD", "LWORD",
        "SINT", "INT", "DINT", "LINT",
        "USINT", "UINT", "UDINT", "ULINT",
        "REAL", "LREAL", "TIME", "DATE", "TOD", "DT", "TIME_OF_DAY", "DATE_AND_TIME",
        "STRING", "WSTRING"
    };

    private static bool IsScalarType(string? dataType)
    {
        if (string.IsNullOrWhiteSpace(dataType)) return false;
        var t = dataType.Trim();
        var bracket = t.IndexOf('[');
        if (bracket > 0 && t.StartsWith("STRING", StringComparison.OrdinalIgnoreCase))
            return true;
        return ElementaryScalarTypes.Contains(t);
    }

    private static List<XElement> BuildGroupedPrivateVars(List<IecVarDef> vars)
    {
        var result = new List<XElement>();
        foreach (var grp in vars.GroupBy(v => (v.Constant, v.Retain)))
        {
            var varsElem = new XElement(PpxNs + "Vars",
                new XAttribute("accessSpecifier", "private"));
            if (grp.Key.Constant)
                varsElem.Add(new XAttribute("constant", "true"));
            if (grp.Key.Retain)
                varsElem.Add(new XAttribute("retain", "true"));

            foreach (var v in grp)
                varsElem.Add(BuildVariableElement("Variable", v));

            result.Add(varsElem);
        }
        return result;
    }

    private static XElement BuildVarList(string elementName, List<IecVarDef> vars)
    {
        var list = new XElement(PpxNs + elementName);
        foreach (var v in vars)
        {
            list.Add(BuildVariableElement("Variable", v));
        }
        return list;
    }

    private static XElement BuildVariableElement(string elementName, IecVarDef v, uint? orderWithinParamSet = null)
    {
        var elem = new XElement(PpxNs + elementName,
            new XAttribute("name", v.Name));

        if (orderWithinParamSet.HasValue)
        {
            elem.Add(new XAttribute("orderWithinParamSet", orderWithinParamSet.Value));
        }

        AddDocumentation(elem, v.Comment);
        elem.Add(new XElement(PpxNs + "Type", BuildTypeContent(v.DataType)));

        if (!string.IsNullOrWhiteSpace(v.InitialValue))
        {
            elem.Add(new XElement(PpxNs + "InitialValue",
                new XElement(PpxNs + "SimpleValue",
                    new XAttribute("value", v.InitialValue))));
        }

        return elem;
    }

    private static XElement BuildTypeContent(string rawType)
    {
        var trimmed = rawType.Trim();
        var arrayMatch = ArrayTypeRegex().Match(trimmed);
        if (arrayMatch.Success)
        {
            var baseType = arrayMatch.Groups["base"].Value.Trim();
            var dimsRaw = arrayMatch.Groups["dims"].Value.Split(',', StringSplitOptions.RemoveEmptyEntries);
            var arrSpec = new XElement(PpxNs + "InstantlyDefinedType",
                new XAttribute(XsiNs + "type", "ArrayTypeSpec"),
                new XElement(PpxNs + "BaseType", BuildTypeContent(baseType)));

            uint dimNum = 1;
            foreach (var d in dimsRaw)
            {
                var parts = d.Split("..", StringSplitOptions.TrimEntries);
                if (parts.Length == 2)
                {
                    arrSpec.Add(new XElement(PpxNs + "DimensionSpec",
                        new XAttribute("dimensionNumber", dimNum++),
                        new XElement(PpxNs + "IndexRange",
                            new XAttribute("lower", parts[0]),
                            new XAttribute("upper", parts[1]))));
                }
            }
            return arrSpec;
        }

        return new XElement(PpxNs + "TypeName", trimmed);
    }

    private static XElement BuildStMainBody(string stCode)
    {
        var normalized = (stCode ?? string.Empty).Replace("\r\n", "\n").Trim('\r', '\n');
        var bodyText = "\n" + normalized + "\n";
        return new XElement(PpxNs + "MainBody",
            new XElement(PpxNs + "BodyContent",
                new XAttribute(XsiNs + "type", "ST"),
                new XElement(PpxNs + "ST", new XCData(bodyText))));
    }

    private static void AddDocumentation(XElement parent, string? comment)
    {
        if (!string.IsNullOrWhiteSpace(comment))
        {
            parent.Add(new XElement(PpxNs + "Documentation",
                new XAttribute(XsiNs + "type", "SimpleText"),
                comment));
        }
    }
}
