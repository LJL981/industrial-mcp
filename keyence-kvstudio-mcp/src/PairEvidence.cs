using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

static class PairEvidence
{
    // Read only the fixed sibling path. Never trust paths supplied by an archive.
    public static string Check(JsonObject tree, string folder, bool creating = false)
    {
        if (!creating && !tree.ContainsKey("conversionSha256"))
        {
            if (tree["diagnostics"]?["origin"]?.ToString()=="private_native_text")
                throw new IOException("缺少原厂文本归档的转换报告摘要");
            return "unverified";
        }
        var file = Snapshot.Conversion(folder);
        var build = JsonNode.Parse(file.Manifest!)!.AsObject();
        string hash = file.Files[0].Sha256;
        if (!creating && tree["conversionSha256"]?.GetValue<string>() != hash)
            throw new IOException("转换报告摘要不一致");
        foreach (var r in new[] { tree, build })
        {
            if (r["origin"]?.ToString() != "ProjectTreeView" || r["closed"]?.GetValue<bool>() != true ||
                r["isolation"]?.ToString() != "private_station" || r["uiRestrictions"]?.GetValue<int>() != 70 ||
                r["clipboardReadRestricted"]?.GetValue<bool>() != true || r["clipboardWriteRestricted"]?.GetValue<bool>() != true ||
                r["pid"]?.GetValue<int>() is not > 0 || string.IsNullOrWhiteSpace(r["version"]?.GetValue<string>()) ||
                !Regex.IsMatch(r["desktop"]?.GetValue<string>() ?? "", @"\AKVA_[0-9a-f]{32}\\Work\z") ||
                r["nodes"] is not JsonArray nodes || nodes.Count == 0 || r["nodeCount"]?.GetValue<int>() != nodes.Count)
                throw new IOException("独立站记录不完整");
        }
        if (tree["artifacts"]?.ToString() != "validate" || build["artifacts"]?.ToString() != "build" ||
            tree["mnemonicExport"]?.ToString() != "confirmed" ||
            tree["desktop"]!.ToString() == build["desktop"]!.ToString() ||
            !JsonNode.DeepEquals(tree["conversionDesktop"],build["desktop"]) ||
            !JsonNode.DeepEquals(tree["conversionPid"],build["pid"]))
            throw new IOException("无法确认两次独立窗口站记录");
        foreach (string key in new[]{"nodes","version","nativeBuild","diagnostics","dialogText"})
            if (!JsonNode.DeepEquals(tree[key],build[key])) throw new IOException("转换与导出记录不一致 " + key);
        var lines = build["dialogText"]!.AsArray().Select(x => x!.GetValue<string>()).ToArray();
        bool ok = lines.Contains("转换成功。"), failed = lines.Contains("转换失败。");
        if (ok == failed || (ok && !lines.Any(x => x.StartsWith("总步数",StringComparison.Ordinal))) ||
            build["nativeBuild"]?.ToString() != (ok ? "passed" : "failed") ||
            build["diagnostics"]?["origin"]?.ToString() is not ("private_dialog_only" or "private_native_text"))
            throw new IOException("转换弹窗与结论不一致");
        if (creating) tree["conversionSha256"] = hash;
        if (build["diagnostics"]?["origin"]?.ToString() == "private_native_text")
        {
            TextEvidence.Verify(build, Path.Combine(folder, "conversion"));
            return "consistent_private_text";
        }
        return "consistent_private_dialog";
    }
}
