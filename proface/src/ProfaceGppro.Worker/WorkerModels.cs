using System;
using System.Collections;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Web.Script.Serialization;

namespace ProfaceGppro.Worker
{
    internal static class JsonUtil
    {
        private static JavaScriptSerializer CreateSerializer()
        {
            return new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
        }

        public static string Serialize(object obj) => CreateSerializer().Serialize(obj);

        public static Dictionary<string, object> DeserializeDict(string json)
        {
            if (string.IsNullOrWhiteSpace(json)) return new Dictionary<string, object>(StringComparer.OrdinalIgnoreCase);
            var raw = CreateSerializer().DeserializeObject(json) as Dictionary<string, object>;
            return WrapCaseInsensitive(raw);
        }

        public static Dictionary<string, object> WrapCaseInsensitive(Dictionary<string, object> src)
        {
            var dst = new Dictionary<string, object>(StringComparer.OrdinalIgnoreCase);
            if (src == null) return dst;
            foreach (var kv in src)
            {
                dst[kv.Key] = NormalizeValue(kv.Value);
            }
            return dst;
        }

        private static object NormalizeValue(object val)
        {
            if (val is Dictionary<string, object> d) return WrapCaseInsensitive(d);
            if (val is object[] arr) return arr.Select(NormalizeValue).ToArray();
            if (val is ArrayList al) return al.Cast<object>().Select(NormalizeValue).ToArray();
            return val;
        }

        public static string GetString(Dictionary<string, object> d, string key, string def = null)
        {
            if (d == null || !d.TryGetValue(key, out var v) || v == null) return def;
            return Convert.ToString(v, CultureInfo.InvariantCulture);
        }

        public static int GetInt(Dictionary<string, object> d, string key, int def = 0)
        {
            if (d == null || !d.TryGetValue(key, out var v) || v == null) return def;
            if (v is int i) return i;
            if (v is long l) return (int)l;
            if (v is double dbl) return (int)Math.Round(dbl);
            if (int.TryParse(Convert.ToString(v, CultureInfo.InvariantCulture), NumberStyles.Any, CultureInfo.InvariantCulture, out int parsed)) return parsed;
            return def;
        }

        public static int? GetNullableInt(Dictionary<string, object> d, string key)
        {
            if (d == null || !d.TryGetValue(key, out var v) || v == null) return null;
            return GetInt(d, key);
        }

        public static long GetLong(Dictionary<string, object> d, string key, long def = 0)
        {
            if (d == null || !d.TryGetValue(key, out var v) || v == null) return def;
            if (v is long l) return l;
            if (v is int i) return i;
            if (long.TryParse(Convert.ToString(v, CultureInfo.InvariantCulture), NumberStyles.Any, CultureInfo.InvariantCulture, out long parsed)) return parsed;
            return def;
        }

        public static double GetDouble(Dictionary<string, object> d, string key, double def = 0)
        {
            if (d == null || !d.TryGetValue(key, out var v) || v == null) return def;
            if (v is double dbl) return dbl;
            if (v is float fl) return fl;
            if (v is int i) return i;
            if (v is long l) return l;
            if (double.TryParse(Convert.ToString(v, CultureInfo.InvariantCulture), NumberStyles.Any, CultureInfo.InvariantCulture, out double parsed)) return parsed;
            return def;
        }

        public static double? GetNullableDouble(Dictionary<string, object> d, string key)
        {
            if (d == null || !d.TryGetValue(key, out var v) || v == null) return null;
            return GetDouble(d, key);
        }

        public static float GetFloat(Dictionary<string, object> d, string key, float def = 0f)
        {
            return (float)GetDouble(d, key, def);
        }

        public static float? GetNullableFloat(Dictionary<string, object> d, string key)
        {
            if (d == null || !d.TryGetValue(key, out var v) || v == null) return null;
            return GetFloat(d, key);
        }

        public static bool GetBool(Dictionary<string, object> d, string key, bool def = false)
        {
            if (d == null || !d.TryGetValue(key, out var v) || v == null) return def;
            if (v is bool b) return b;
            string s = Convert.ToString(v, CultureInfo.InvariantCulture)?.Trim();
            if (bool.TryParse(s, out bool parsed)) return parsed;
            if (s == "1") return true;
            if (s == "0") return false;
            return def;
        }

        public static bool? GetNullableBool(Dictionary<string, object> d, string key)
        {
            if (d == null || !d.TryGetValue(key, out var v) || v == null) return null;
            return GetBool(d, key);
        }

        public static Dictionary<string, object> GetDict(Dictionary<string, object> d, string key)
        {
            if (d == null || !d.TryGetValue(key, out var v) || v == null) return null;
            return v as Dictionary<string, object>;
        }

        public static List<Dictionary<string, object>> GetDictList(Dictionary<string, object> d, string key)
        {
            var result = new List<Dictionary<string, object>>();
            if (d == null || !d.TryGetValue(key, out var v) || v == null) return result;
            if (v is IEnumerable seq && !(v is string))
            {
                foreach (var item in seq)
                {
                    if (item is Dictionary<string, object> dict) result.Add(dict);
                }
            }
            return result;
        }

        public static List<string> GetStringList(Dictionary<string, object> d, string key)
        {
            var result = new List<string>();
            if (d == null || !d.TryGetValue(key, out var v) || v == null) return result;
            if (v is IEnumerable seq && !(v is string))
            {
                foreach (var item in seq)
                {
                    if (item != null) result.Add(Convert.ToString(item, CultureInfo.InvariantCulture));
                }
            }
            return result;
        }

        public static int[] GetIntArray(Dictionary<string, object> d, string key)
        {
            var result = new List<int>();
            if (d == null || !d.TryGetValue(key, out var v) || v == null) return result.ToArray();
            if (v is IEnumerable seq && !(v is string))
            {
                foreach (var item in seq)
                {
                    if (item != null && int.TryParse(Convert.ToString(item, CultureInfo.InvariantCulture), out int n))
                        result.Add(n);
                }
            }
            return result.ToArray();
        }

        public static Color? ParseColor(string spec)
        {
            if (string.IsNullOrWhiteSpace(spec)) return null;
            string s = spec.Trim();
            if (s.Equals("transparent", StringComparison.OrdinalIgnoreCase) || s.Equals("none", StringComparison.OrdinalIgnoreCase))
                return Color.Transparent;

            if (s.StartsWith("#"))
            {
                string hex = s.Substring(1);
                if (hex.Length == 6 && int.TryParse(hex, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out int rgb))
                {
                    return Color.FromArgb(255, (rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF);
                }
                if (hex.Length == 8 && uint.TryParse(hex, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out uint argb))
                {
                    return Color.FromArgb((int)((argb >> 24) & 0xFF), (int)((argb >> 16) & 0xFF), (int)((argb >> 8) & 0xFF), (int)(argb & 0xFF));
                }
            }

            if (s.Contains(","))
            {
                var parts = s.Split(',').Select(p => p.Trim()).ToArray();
                if (parts.Length == 3 && int.TryParse(parts[0], out int r) && int.TryParse(parts[1], out int g) && int.TryParse(parts[2], out int b))
                    return Color.FromArgb(255, ClampByte(r), ClampByte(g), ClampByte(b));
            }

            Color named = Color.FromName(s);
            if (named.IsKnownColor) return named;
            return null;
        }

        public static string FormatColor(Color c)
        {
            if (c.IsEmpty || c.A == 0) return "transparent";
            return $"#{c.R:X2}{c.G:X2}{c.B:X2}";
        }

        private static int ClampByte(int v) => v < 0 ? 0 : (v > 255 ? 255 : v);

        public static int ResolvePortCode(string portSpec, bool hasTcp, bool hasUdp, bool hasSio, bool hasUsb)
        {
            if (!string.IsNullOrWhiteSpace(portSpec))
            {
                string p = portSpec.Trim().ToUpperInvariant();
                if (int.TryParse(p, out int numeric)) return numeric;
                switch (p)
                {
                    case "COM1": case "SIO1": case "RS232C": case "RS422": case "RS485": case "SERIAL": case "SIO": return 1;
                    case "COM2": case "SIO2": return 2;
                    case "COM3": return 3;
                    case "COM4": return 4;
                    case "ETHERNET": case "ETH": return 11;
                    case "UDP": case "LAN(UDP)": case "ETHERNET_UDP": return 12;
                    case "TCP": case "LAN(TCP)": case "ETHERNET_TCP": case "LAN": return 13;
                    case "USB": return 21;
                    case "USB/PIO": return 22;
                    case "EXTEND": return 31;
                    case "USB/SIO": case "USB_RS232C": return 50;
                    case "USB_RS422": case "USB_RS485": return 75;
                }
            }
            if (hasTcp) return 13; // LAN(TCP)
            if (hasUdp) return 12; // LAN(UDP)
            if (hasSio) return 1;  // COM1
            if (hasUsb) return 21; // USB
            return 1;
        }

        public static string FormatPortName(int code)
        {
            switch (code)
            {
                case 1: return "COM1";
                case 2: return "COM2";
                case 3: return "COM3";
                case 4: return "COM4";
                case 11: return "Ethernet";
                case 12: return "Ethernet (UDP/IP)";
                case 13: return "Ethernet (TCP/IP)";
                case 21: return "USB";
                case 22: return "USB/PIO";
                case 31: return "EXTEND";
                case 50: return "USB/SIO (RS232C)";
                case 75: return "USB/SIO (RS422/485)";
                default: return $"Port({code})";
            }
        }
    }
}
