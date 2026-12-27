namespace KvStudioMcp.Models;

public sealed record IecVarDef(
    string Name,
    string DataType,
    string? InitialValue = null,
    string? Comment = null,
    bool Retain = false,
    bool Constant = false,
    string? AssignedDevice = null)
{
    internal uint? ParameterOrder { get; set; }
}

public sealed record IecStructDef(
    string Name,
    List<IecVarDef> Members,
    string? Comment = null);

public sealed record IecFunctionBlockDef(
    string Name,
    string StCode,
    List<IecVarDef>? InputVars = null,
    List<IecVarDef>? OutputVars = null,
    List<IecVarDef>? InoutVars = null,
    List<IecVarDef>? LocalVars = null,
    string? Comment = null);

public sealed record IecFunctionDef(
    string Name,
    string ReturnType,
    string StCode,
    List<IecVarDef>? InputVars = null,
    List<IecVarDef>? OutputVars = null,
    List<IecVarDef>? InoutVars = null,
    List<IecVarDef>? LocalVars = null,
    string? Comment = null);

public sealed record IecProgramDef(
    string Name,
    string StCode,
    List<IecVarDef>? LocalVars = null,
    List<IecVarDef>? GlobalVars = null,
    string? Comment = null);

public sealed record IecProjectPayload(
    string ProjectName = "AiGenerated",
    List<IecStructDef>? Structs = null,
    List<IecFunctionBlockDef>? FunctionBlocks = null,
    List<IecFunctionDef>? Functions = null,
    List<IecProgramDef>? Programs = null,
    List<IecVarDef>? GlobalVars = null);

public sealed record BuildDiagnostic(
    string Module,
    int RungLine,
    int StLine,
    string Severity,
    string Code,
    string Message,
    [property: System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
    int? Column = null);

public sealed record BuildResult(
    bool Success,
    bool Passed,
    int ErrorCount,
    int WarningCount,
    List<BuildDiagnostic> Diagnostics,
    string RawOutput,
    string? Note = null);
