using System.Text;
using System.Text.RegularExpressions;

sealed partial class Snapshot
{
    // Observed LABEL section 0x4a. No conversion of undocumented type/device codes.
    void LabelHints(byte[] data, string origin)
    {
        if (data.Length < 58 || !data.AsSpan().StartsWith("LABEL\0\0\0"u8) || BitConverter.ToUInt16(data, 16) != 0x4a) return;
        int section = BitConverter.ToInt32(data, 18), count = BitConverter.ToInt32(data, 22);
        if (count is <= 0 or > 20000 || section < 0 || section > data.Length - 58) return;
        var names = new List<(int Offset, string Name, int TypeCode)>();
        var utf16 = new UnicodeEncoding(false, false, true);
        int pos = 58;
        for (int n = 0; n < count; n++)
        {
            if (pos > 58 + section - 13) return;
            int size = BitConverter.ToInt32(data, pos);
            if (size < 15 || size > 58 + section - pos) return;
            int extra = data[pos + 10];
            if (extra > 1 || size < 15 + extra * 8) return;
            int field = pos + 11 + extra * 8;
            int bytes = BitConverter.ToUInt16(data, field);
            if (bytes is 0 or > 512 || bytes % 2 != 0 || field + 2 + bytes > pos + size) return;
            string name;
            try { name = utf16.GetString(data, field + 2, bytes); }
            catch (DecoderFallbackException) { return; }
            if (!Regex.IsMatch(name, @"^[\p{L}_][\w]*$")) return;
            names.Add((pos, name, BitConverter.ToInt32(data, pos + 4)));
            pos += size;
        }
        if (pos != 58 + section) return;
        foreach (var row in names) Add("label_hint", row.Name, "", "KPR_LABEL_HINT", new
        {
            file = origin,
            offset = row.Offset,
            typeCode = row.TypeCode,
            verified = false
        });
    }
}
