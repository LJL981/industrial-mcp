using System;
using System.Collections;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Reflection;

namespace ProfaceGppro.Worker
{
    internal sealed class GpProPartAuthoring
    {
        private readonly GpProContext _ctx;
        private readonly GpProSession _session;

        private static readonly Dictionary<string, int> PartActionMap = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase)
        {
            ["text"] = 4222,
            ["dot"] = 4223,
            ["line"] = 4224,
            ["polyline"] = 4225,
            ["rectangle"] = 4226,
            ["rect"] = 4226,
            ["polygon"] = 4227,
            ["circle"] = 4228,
            ["ellipse"] = 4228,
            ["arc"] = 4229,
            ["scale"] = 4230,
            ["image"] = 4231,
            ["screen_call"] = 4232,
            ["table"] = 4233,
            ["switch"] = 4246,
            ["bit_switch"] = 4247,
            ["word_switch"] = 4248,
            ["screen_switch"] = 4249,
            ["special_switch"] = 4250,
            ["selector_switch"] = 4251,
            ["lamp"] = 4252,
            ["bit_lamp"] = 4252,
            ["word_lamp"] = 4252,
            ["data_display"] = 4254,
            ["numeric_display"] = 4255,
            ["numeric_float"] = 4256,
            ["text_display"] = 4257,
            ["string_display"] = 4257,
            ["datetime_display"] = 4258,
            ["clock"] = 4258,
            ["statistics_display"] = 4259,
            ["alarm_limit_display"] = 4260,
            ["keypad_key"] = 4262,
            ["bar_graph"] = 4263,
            ["meter_graph"] = 4263,
            ["graph"] = 4263,
            ["historical_trend"] = 4264,
            ["trend_graph"] = 4264,
            ["data_graph"] = 4265,
            ["alarm_display"] = 4266,
            ["text_alarm"] = 4267,
            ["alarm_banner"] = 4267,
            ["message_display"] = 4268,
            ["window_call"] = 4269,
            ["sampling_display"] = 4274,
            ["selector_list"] = 4284,
            ["lamp_alarm"] = 4285,
            ["inputting_display"] = 4386
        };

        public GpProPartAuthoring(GpProContext ctx, GpProSession session)
        {
            _ctx = ctx;
            _session = session;
        }

        public static List<Dictionary<string, object>> GetSupportedPartTypesCatalog()
        {
            return new List<Dictionary<string, object>>
            {
                new Dictionary<string, object> { ["type"] = "rectangle", ["action_id"] = 4226, ["category"] = "Drawing", ["props"] = "x,y,width,height,fill_color,border_color,border_width,fill_use,border_use,corner_type,corner_length" },
                new Dictionary<string, object> { ["type"] = "circle", ["action_id"] = 4228, ["category"] = "Drawing", ["props"] = "x,y,width,height,fill_color,border_color,border_width" },
                new Dictionary<string, object> { ["type"] = "line", ["action_id"] = 4224, ["category"] = "Drawing", ["props"] = "x,y,width,height,color,line_width,arrow_type" },
                new Dictionary<string, object> { ["type"] = "text", ["action_id"] = 4222, ["category"] = "Drawing", ["props"] = "x,y,width,height,text,fore_color,back_color,font_size,alignment" },
                new Dictionary<string, object> { ["type"] = "bit_switch", ["action_id"] = 4247, ["category"] = "Switch/Lamp", ["props"] = "x,y,width,height,address,action(momentary|set|reset|reverse),lamp_enabled,lamp_address,label,label_off,label_on,color_off,color_on,frame_color,security_level,interlock_address" },
                new Dictionary<string, object> { ["type"] = "word_switch", ["action_id"] = 4248, ["category"] = "Switch/Lamp", ["props"] = "x,y,width,height,address,action(write|add|subtract),value,data_format(dec|bcd|hex),bit_length(16|32),label,color,frame_color" },
                new Dictionary<string, object> { ["type"] = "screen_switch", ["action_id"] = 4249, ["category"] = "Switch/Lamp", ["props"] = "x,y,width,height,target_screen,action(change|previous),label,color,frame_color" },
                new Dictionary<string, object> { ["type"] = "special_switch", ["action_id"] = 4250, ["category"] = "Switch/Lamp", ["props"] = "x,y,width,height,special_action(window|alarm|alarm_block|trend|sampling|offline|reset),window_number,alarm_action,label,color" },
                new Dictionary<string, object> { ["type"] = "bit_lamp", ["action_id"] = 4252, ["category"] = "Switch/Lamp", ["props"] = "x,y,width,height,address,label_off,label_on,color_off,color_on,frame_color" },
                new Dictionary<string, object> { ["type"] = "word_lamp", ["action_id"] = 4252, ["category"] = "Switch/Lamp", ["props"] = "x,y,width,height,address,labels[],colors[]" },
                new Dictionary<string, object> { ["type"] = "numeric_display", ["action_id"] = 4255, ["category"] = "DataDisplay", ["props"] = "x,y,width,height,address,data_type(dec16|dec32|float32|hex16|bcd16),digits,decimal_places,zero_suppress,allow_input,popup_keyboard,input_min,input_max,security_level,text_color,bg_color,frame_color" },
                new Dictionary<string, object> { ["type"] = "numeric_float", ["action_id"] = 4256, ["category"] = "DataDisplay", ["props"] = "x,y,width,height,address,digits,decimal_places,allow_input,popup_keyboard,input_min,input_max,text_color,bg_color" },
                new Dictionary<string, object> { ["type"] = "text_display", ["action_id"] = 4257, ["category"] = "DataDisplay", ["props"] = "x,y,width,height,address,char_count,allow_input,popup_keyboard,text_color,bg_color,frame_color" },
                new Dictionary<string, object> { ["type"] = "datetime_display", ["action_id"] = 4258, ["category"] = "DataDisplay", ["props"] = "x,y,width,height,show_date,show_time,date_format,time_format,text_color,bg_color" },
                new Dictionary<string, object> { ["type"] = "bar_graph", ["action_id"] = 4263, ["category"] = "Graph", ["props"] = "x,y,width,height,address,min,max,bit_length(16|32),direction,bg_color,frame_color" },
                new Dictionary<string, object> { ["type"] = "historical_trend", ["action_id"] = 4264, ["category"] = "Graph", ["props"] = "x,y,width,height,sampling_group,channel_count,min,max" },
                new Dictionary<string, object> { ["type"] = "alarm_display", ["action_id"] = 4266, ["category"] = "Alarm", ["props"] = "x,y,width,height,mode(active|history|log),block(1..8),display_lines,bg_color" },
                new Dictionary<string, object> { ["type"] = "text_alarm", ["action_id"] = 4267, ["category"] = "Alarm", ["props"] = "x,y,width,height,block(1..8)" },
                new Dictionary<string, object> { ["type"] = "window_call", ["action_id"] = 4269, ["category"] = "Window", ["props"] = "x,y,width,height,window_mode(bit|word|switch),window_number,address,label,color" }
            };
        }

        public List<Dictionary<string, object>> AddParts(object gu, object qr, List<Dictionary<string, object>> partSpecs)
        {
            var All = GpProContext.All;
            object partsMgr = _session.GetManager(gu, _ctx.BckType);
            object children = qr.GetType().GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType == _ctx.N1Type).Invoke(qr, null);

            var added = new List<Dictionary<string, object>>();
            foreach (var spec in partSpecs)
            {
                string typeName = (JsonUtil.GetString(spec, "type") ?? "").Trim();
                int actionId = JsonUtil.GetInt(spec, "action_id", 0);
                if (actionId <= 0)
                {
                    if (!PartActionMap.TryGetValue(typeName, out actionId))
                        throw new ArgumentException($"Unknown part type '{typeName}'. Call gppro_list_part_types to inspect supported types.");
                }

                object[] createArgs = new object[] { actionId, _ctx.IdZero };
                object part = _ctx.CreatePartM.Invoke(partsMgr, createArgs);
                if (part == null)
                    throw new InvalidOperationException($"Native parts factory returned null for type='{typeName}' (action_id={actionId}).");

                _ctx.AddChildM.Invoke(children, new object[] { part, _ctx.IdZero });

                var applied = ConfigurePart(part, typeName, actionId, spec);
                added.Add(applied);
            }
            return added;
        }

        public Dictionary<string, object> ConfigurePart(object part, string typeName, int actionId, Dictionary<string, object> spec)
        {
            var notes = new List<string>();
            var resolvedAddresses = new Dictionary<string, string>();

            // 1. Common bounds & metadata (beo.e: X=2, Y=3, W=4, H=5, PartsComment=8)
            // IMPORTANT: For static Text (a05), setting Width/Height stretches character aspect ratio!
            // Set text/font first and only apply X/Y unless stretch=true is explicitly requested.
            string cls = part.GetType().Name;
            bool isTextPart = cls == "a05";
            bool stretchText = JsonUtil.GetBool(spec, "stretch", false);

            float? x = JsonUtil.GetNullableFloat(spec, "x");
            float? y = JsonUtil.GetNullableFloat(spec, "y");
            float? w = JsonUtil.GetNullableFloat(spec, "width") ?? JsonUtil.GetNullableFloat(spec, "w");
            float? h = JsonUtil.GetNullableFloat(spec, "height") ?? JsonUtil.GetNullableFloat(spec, "h");

            if (!isTextPart)
            {
                if (x.HasValue) _ctx.SetProp(part, 2, new[] { 2 }, x.Value);
                if (y.HasValue) _ctx.SetProp(part, 2, new[] { 3 }, y.Value);
                if (w.HasValue && w.Value > 0) _ctx.SetProp(part, 2, new[] { 4 }, w.Value);
                if (h.HasValue && h.Value > 0) _ctx.SetProp(part, 2, new[] { 5 }, h.Value);
            }

            string comment = JsonUtil.GetString(spec, "comment");
            if (comment != null) _ctx.SetProp(part, 2, new[] { 8 }, comment);

            // 2. Dispatch specialized native configuration by runtime class name
            switch (cls)
            {
                case "a4o": // Rectangle
                    ConfigureRectangle(part, spec);
                    break;
                case "bj2": // Circle / Ellipse
                    ConfigureCircle(part, spec);
                    break;
                case "ajm": // Line / PolyLine
                    ConfigureLine(part, spec);
                    break;
                case "a05": // Text
                    ConfigureText(part, spec);
                    if (x.HasValue) _ctx.SetProp(part, 2, new[] { 2 }, x.Value);
                    if (y.HasValue) _ctx.SetProp(part, 2, new[] { 3 }, y.Value);
                    if (stretchText)
                    {
                        if (w.HasValue && w.Value > 0) _ctx.SetProp(part, 2, new[] { 4 }, w.Value);
                        if (h.HasValue && h.Value > 0) _ctx.SetProp(part, 2, new[] { 5 }, h.Value);
                    }
                    break;
                case "bf2": // Switch / Lamp
                    ConfigureSwitchOrLamp(part, typeName, actionId, spec, resolvedAddresses, notes);
                    break;
                case "ok": // Numeric / Text / DateTime Data Display
                    ConfigureDataDisplay(part, typeName, actionId, spec, resolvedAddresses, notes);
                    break;
                case "aoo": // Graph (Bar/Meter/Pie)
                    ConfigureGraph(part, spec, resolvedAddresses, notes);
                    break;
                case "bon": // Historical Trend Graph
                    ConfigureHistoricalTrend(part, spec, notes);
                    break;
                case "a9i": // Alarm Display
                    ConfigureAlarmDisplay(part, spec, notes);
                    break;
                case "ge": // Text Alarm Banner
                    ConfigureTextAlarm(part, spec);
                    break;
                case "ax1": // Window Call
                    ConfigureWindowCall(part, spec, resolvedAddresses, notes);
                    break;
            }

            // 3. Advanced escape hatch: raw_attributes = [{ section: 2, path: [39, 0], value: ..., type: "int|float|double|bool|string|color|address" }]
            foreach (var raw in JsonUtil.GetDictList(spec, "raw_attributes"))
            {
                int sec = JsonUtil.GetInt(raw, "section", 2);
                int[] path = JsonUtil.GetIntArray(raw, "path");
                if (path.Length == 0) continue;
                string vtype = (JsonUtil.GetString(raw, "type") ?? "auto").Trim().ToLowerInvariant();
                if (vtype == "address")
                {
                    string addr = JsonUtil.GetString(raw, "value");
                    if (!string.IsNullOrWhiteSpace(addr))
                    {
                        string canon = _ctx.SetAddressProp(part, sec, path, addr);
                        resolvedAddresses[$"raw[{string.Join(",", path)}]"] = canon;
                    }
                }
                else if (vtype == "color")
                {
                    var c = JsonUtil.ParseColor(JsonUtil.GetString(raw, "value"));
                    if (c.HasValue) _ctx.SetProp(part, sec, path, c.Value);
                }
                else if (vtype == "int") _ctx.SetProp(part, sec, path, JsonUtil.GetInt(raw, "value"));
                else if (vtype == "float") _ctx.SetProp(part, sec, path, JsonUtil.GetFloat(raw, "value"));
                else if (vtype == "double") _ctx.SetProp(part, sec, path, JsonUtil.GetDouble(raw, "value"));
                else if (vtype == "bool") _ctx.SetProp(part, sec, path, JsonUtil.GetBool(raw, "value"));
                else if (vtype == "string") _ctx.SetProp(part, sec, path, JsonUtil.GetString(raw, "value") ?? "");
                else if (raw.TryGetValue("value", out var autoVal) && autoVal != null)
                {
                    if (autoVal is bool b) _ctx.SetProp(part, sec, path, b);
                    else if (autoVal is int i) _ctx.SetProp(part, sec, path, i);
                    else if (autoVal is long l) _ctx.SetProp(part, sec, path, (int)l);
                    else if (autoVal is double d) _ctx.SetProp(part, sec, path, (float)d);
                    else _ctx.SetProp(part, sec, path, autoVal.ToString());
                }
            }

            // Return summary of configured part
            string partsIdStr = ReadPartsId(part);
            var res = new Dictionary<string, object>
            {
                ["parts_id"] = partsIdStr,
                ["type"] = string.IsNullOrWhiteSpace(typeName) ? MapClassToFriendlyType(part) : typeName,
                ["native_class"] = cls,
                ["x"] = _ctx.ReadFloatProp(part, 2, 2) ?? (x ?? 0),
                ["y"] = _ctx.ReadFloatProp(part, 2, 3) ?? (y ?? 0),
                ["width"] = _ctx.ReadFloatProp(part, 2, 4) ?? (w ?? 0),
                ["height"] = _ctx.ReadFloatProp(part, 2, 5) ?? (h ?? 0)
            };
            if (resolvedAddresses.Count > 0) res["addresses"] = resolvedAddresses;
            if (notes.Count > 0) res["notes"] = notes;
            return res;
        }

        private void ConfigureRectangle(object part, Dictionary<string, object> spec)
        {
            // a4o.b: LineUse=32, LineWidth=33, LineForeColor=34, LineBackColor=35, LineType=36,
            //        FillUse=38, FillForeColor=39, FillBackColor=40, FillBrush=41, CornerType=43, CornerLength=44
            var fillUse = JsonUtil.GetNullableBool(spec, "fill_use");
            var fillCol = JsonUtil.ParseColor(JsonUtil.GetString(spec, "fill_color") ?? JsonUtil.GetString(spec, "bg_color") ?? JsonUtil.GetString(spec, "color"));
            if (fillUse.HasValue) _ctx.SetProp(part, 2, new[] { 38 }, fillUse.Value);
            else if (fillCol.HasValue) _ctx.SetProp(part, 2, new[] { 38 }, fillCol.Value != Color.Transparent);
            if (fillCol.HasValue) _ctx.SetProp(part, 2, new[] { 39, 0 }, fillCol.Value);

            var lineUse = JsonUtil.GetNullableBool(spec, "border_use") ?? JsonUtil.GetNullableBool(spec, "line_use");
            var lineCol = JsonUtil.ParseColor(JsonUtil.GetString(spec, "border_color") ?? JsonUtil.GetString(spec, "line_color"));
            if (lineUse.HasValue) _ctx.SetProp(part, 2, new[] { 32 }, lineUse.Value);
            else if (lineCol.HasValue) _ctx.SetProp(part, 2, new[] { 32 }, lineCol.Value != Color.Transparent);
            if (lineCol.HasValue) _ctx.SetProp(part, 2, new[] { 34, 0 }, lineCol.Value);

            var lw = JsonUtil.GetNullableInt(spec, "border_width") ?? JsonUtil.GetNullableInt(spec, "line_width");
            if (lw.HasValue && lw.Value > 0) _ctx.SetProp(part, 2, new[] { 33 }, lw.Value);

            var cornerLen = JsonUtil.GetNullableInt(spec, "corner_length") ?? JsonUtil.GetNullableInt(spec, "radius");
            if (cornerLen.HasValue && cornerLen.Value > 0)
            {
                _ctx.SetProp(part, 2, new[] { 43 }, 1); // Rounded corner
                _ctx.SetProp(part, 2, new[] { 44 }, cornerLen.Value);
            }
        }

        private void ConfigureCircle(object part, Dictionary<string, object> spec)
        {
            // bj2.a: Line=31, LineWidth=32, LineForeColor=33, Fill=41, FillForeColor=42
            var fillCol = JsonUtil.ParseColor(JsonUtil.GetString(spec, "fill_color") ?? JsonUtil.GetString(spec, "bg_color") ?? JsonUtil.GetString(spec, "color"));
            if (fillCol.HasValue)
            {
                _ctx.SetProp(part, 2, new[] { 41 }, fillCol.Value != Color.Transparent);
                _ctx.SetProp(part, 2, new[] { 42, 0 }, fillCol.Value);
            }
            var lineCol = JsonUtil.ParseColor(JsonUtil.GetString(spec, "border_color") ?? JsonUtil.GetString(spec, "line_color"));
            if (lineCol.HasValue)
            {
                _ctx.SetProp(part, 2, new[] { 31 }, lineCol.Value != Color.Transparent);
                _ctx.SetProp(part, 2, new[] { 33, 0 }, lineCol.Value);
            }
            var lw = JsonUtil.GetNullableInt(spec, "border_width") ?? JsonUtil.GetNullableInt(spec, "line_width");
            if (lw.HasValue && lw.Value > 0) _ctx.SetProp(part, 2, new[] { 32 }, lw.Value);
        }

        private void ConfigureLine(object part, Dictionary<string, object> spec)
        {
            // ajm.b: LineWidth=31, LineForeColor=32, LineBackColor=33, LineType=34, ArrowType=35
            var lw = JsonUtil.GetNullableInt(spec, "line_width") ?? JsonUtil.GetNullableInt(spec, "width_px");
            if (lw.HasValue && lw.Value > 0) _ctx.SetProp(part, 2, new[] { 31 }, lw.Value);
            var col = JsonUtil.ParseColor(JsonUtil.GetString(spec, "color") ?? JsonUtil.GetString(spec, "line_color"));
            if (col.HasValue) _ctx.SetProp(part, 2, new[] { 32, 0 }, col.Value);
            var arrow = JsonUtil.GetNullableInt(spec, "arrow_type");
            if (arrow.HasValue) _ctx.SetProp(part, 2, new[] { 35 }, arrow.Value);
        }

        private void ConfigureText(object part, Dictionary<string, object> spec)
        {
            // a05.a: Text=32 (ahe: DirectText=1), Font=33 (uj), ForeColor=36 (az5), BackColor=37 (az5)
            string text = JsonUtil.GetString(spec, "text") ?? JsonUtil.GetString(spec, "label");
            if (text != null) _ctx.SetProp(part, 2, new[] { 32, 1 }, text);

            var fg = JsonUtil.ParseColor(JsonUtil.GetString(spec, "fore_color") ?? JsonUtil.GetString(spec, "text_color") ?? JsonUtil.GetString(spec, "color"));
            if (fg.HasValue) _ctx.SetProp(part, 2, new[] { 36, 0 }, fg.Value);

            var bg = JsonUtil.ParseColor(JsonUtil.GetString(spec, "back_color") ?? JsonUtil.GetString(spec, "bg_color"));
            if (bg.HasValue) _ctx.SetProp(part, 2, new[] { 37, 0 }, bg.Value);

            ApplyFontSettings(part, 33, spec);
        }

        private void ApplyFontSettings(object part, int fontAttrId, Dictionary<string, object> spec)
        {
            // uj.a: FontType=0, Language=1, StdFontSize=3, AGFASize=5, Centering=21, Alignment=24
            var fontSize = JsonUtil.GetNullableInt(spec, "font_size");
            if (fontSize.HasValue && fontSize.Value > 0)
            {
                try
                {
                    // Switch to Stroke/AGFA font if arbitrary pixel size is specified, or set AGFASize
                    _ctx.SetProp(part, 2, new[] { fontAttrId, 0 }, 1); // Stroke font (supports smooth sizing)
                    _ctx.SetProp(part, 2, new[] { fontAttrId, 5 }, fontSize.Value); // AGFASize
                }
                catch { }
            }
            string align = JsonUtil.GetString(spec, "alignment");
            if (!string.IsNullOrWhiteSpace(align))
            {
                int alignVal = align.Equals("center", StringComparison.OrdinalIgnoreCase) ? 1 :
                               align.Equals("right", StringComparison.OrdinalIgnoreCase) ? 2 : 0;
                try { _ctx.SetProp(part, 2, new[] { fontAttrId, 24 }, alignVal); } catch { }
            }
        }

        private void ConfigureSwitchOrLamp(object part, string typeName, int actionId, Dictionary<string, object> spec, Dictionary<string, string> resolvedAddresses, List<string> notes)
        {
            var All = GpProContext.All;
            bool isWordLamp = typeName.Equals("word_lamp", StringComparison.OrdinalIgnoreCase);
            bool isBitLamp = typeName.Equals("bit_lamp", StringComparison.OrdinalIgnoreCase) || typeName.Equals("lamp", StringComparison.OrdinalIgnoreCase) || actionId == 4252;

            // Configure extended Switch sub-functions via tp.tq()
            if (!isBitLamp && !isWordLamp)
            {
                object tp = _ctx.BeoType.GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType.Name == "tp").Invoke(part, null);
                object a85 = tp.GetType().GetMethod("tq", All).Invoke(tp, null);
                MethodInfo bjkM = a85.GetType().GetMethod("bjk", All) ?? a85.GetType().GetInterfaces().Select(i => i.GetMethod("bjk", All)).FirstOrDefault(m => m != null);
                MethodInfo ttM = tp.GetType().GetMethods(All).First(m => m.Name == "tt" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == typeof(int));
                MethodInfo a3eB = _ctx.A3eType.GetMethods(All).First(m => !m.IsStatic && m.Name == "b" && m.GetParameters().Length == 0 && m.ReturnType == typeof(int));

                var enumer = (IEnumerator)a85;
                while (enumer.MoveNext())
                {
                    object aix = bjkM != null ? bjkM.Invoke(a85, null) : enumer.Current;
                    object a3eK = aix.GetType().GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType == _ctx.A3eType).Invoke(aix, null);
                    int baseKey = (int)a3eB.Invoke(a3eK, null);
                    int cat = (int)ttM.Invoke(tp, new object[] { baseKey });

                    if (cat == 2) // bf2.ab.BitCategory
                    {
                        string act = (JsonUtil.GetString(spec, "action") ?? "momentary").Trim().ToLowerInvariant();
                        int actCode = act == "set" ? 0 : act == "reset" ? 1 : act == "reverse" || act == "toggle" ? 3 : act == "compare" ? 4 : 2; // Momentary=2
                        _ctx.SetProp(part, 2, new[] { baseKey + 1 }, actCode); // BitAction
                        string addr = JsonUtil.GetString(spec, "address") ?? JsonUtil.GetString(spec, "bit_address");
                        if (!string.IsNullOrWhiteSpace(addr))
                            resolvedAddresses["bit_address"] = _ctx.SetAddressProp(part, 2, new[] { baseKey + 2 }, addr);
                    }
                    else if (cat == 14) // bf2.ab.WordCategory
                    {
                        string act = (JsonUtil.GetString(spec, "action") ?? "write").Trim().ToLowerInvariant();
                        int actCode = act == "add" ? 1 : act == "subtract" || act == "sub" ? 2 : 0; // DataWrite=0
                        _ctx.SetProp(part, 2, new[] { baseKey + 1 }, actCode); // WordAction
                        string addr = JsonUtil.GetString(spec, "address") ?? JsonUtil.GetString(spec, "word_address");
                        if (!string.IsNullOrWhiteSpace(addr))
                            resolvedAddresses["word_address"] = _ctx.SetAddressProp(part, 2, new[] { baseKey + 2 }, addr);
                        if (spec.ContainsKey("value") || spec.ContainsKey("constant"))
                        {
                            long val = JsonUtil.GetLong(spec, "value", JsonUtil.GetLong(spec, "constant", 0));
                            _ctx.SetProp(part, 2, new[] { baseKey + 3 }, val); // WordConstant
                        }
                        string fmt = (JsonUtil.GetString(spec, "data_format") ?? "dec").Trim().ToLowerInvariant();
                        int fmtCode = fmt == "bcd" ? 1 : fmt == "hex" ? 2 : 0;
                        _ctx.SetProp(part, 2, new[] { baseKey + 4 }, fmtCode);
                        int bitLen = JsonUtil.GetInt(spec, "bit_length", 16);
                        _ctx.SetProp(part, 2, new[] { baseKey + 5 }, bitLen == 32 ? 1 : 0);
                    }
                    else if (cat == 28) // bf2.ab.GamenChgCategory
                    {
                        string act = (JsonUtil.GetString(spec, "action") ?? "change").Trim().ToLowerInvariant();
                        int actCode = act == "previous" || act == "back" || act == "return" ? 1 : 0; // GamenChg=0, RtnPrev=1
                        _ctx.SetProp(part, 2, new[] { baseKey + 1 }, actCode);
                        int targetScr = JsonUtil.GetInt(spec, "target_screen", JsonUtil.GetInt(spec, "screen_number", 1));
                        if (actCode == 0) _ctx.SetProp(part, 2, new[] { baseKey + 2 }, targetScr);
                    }
                    else if (cat == 35) // bf2.ab.SpecialCategory
                    {
                        string spAct = (JsonUtil.GetString(spec, "special_action") ?? "window").Trim().ToLowerInvariant();
                        int spCode = 0; // WindowDisp=0
                        switch (spAct)
                        {
                            case "window": case "popup": spCode = 0; break;
                            case "alarm": spCode = 1; break;
                            case "alarm_block": spCode = 24; break;
                            case "text_alarm": spCode = 2; break;
                            case "trend": case "historical_trend": spCode = 3; break;
                            case "sampling": spCode = 4; break;
                            case "reset": spCode = 16; break;
                            case "offline": spCode = 17; break;
                            case "security": spCode = 19; break;
                        }
                        _ctx.SetProp(part, 2, new[] { baseKey + 1 }, spCode);
                        if (spCode == 0)
                        {
                            int winNo = JsonUtil.GetInt(spec, "window_number", 1);
                            _ctx.SetProp(part, 2, new[] { baseKey + 2 }, winNo); // WindowDispNum
                        }
                        else if (spCode == 1)
                        {
                            int almAct = JsonUtil.GetInt(spec, "alarm_action", 4); // Clear=4, Confirm=2
                            _ctx.SetProp(part, 2, new[] { baseKey + 3 }, almAct);
                        }
                    }
                }
            }

            // Lamp feature (either standalone Lamp part OR BitSwitch with Lamp feedback)
            bool? lampEnabled = JsonUtil.GetNullableBool(spec, "lamp_enabled");
            string lampAddr = JsonUtil.GetString(spec, "lamp_address");
            if (isBitLamp || isWordLamp)
            {
                lampEnabled = true;
                if (string.IsNullOrWhiteSpace(lampAddr))
                    lampAddr = JsonUtil.GetString(spec, "address");
            }
            if (lampEnabled == true || !string.IsNullOrWhiteSpace(lampAddr))
            {
                _ctx.SetProp(part, 2, new[] { 312 }, true); // bf2.l.LampFunc = 312
                if (isWordLamp)
                {
                    _ctx.SetProp(part, 2, new[] { 313 }, 1); // WordAddress = 1
                    if (!string.IsNullOrWhiteSpace(lampAddr))
                        resolvedAddresses["lamp_word_address"] = _ctx.SetAddressProp(part, 2, new[] { 322 }, lampAddr);
                }
                else
                {
                    _ctx.SetProp(part, 2, new[] { 313 }, 0); // BitAddress = 0
                    if (!string.IsNullOrWhiteSpace(lampAddr))
                        resolvedAddresses["lamp_bit_address"] = _ctx.SetAddressProp(part, 2, new[] { 316 }, lampAddr);
                }
            }

            // Interlock & Security on Switch/Lamp
            string interlock = JsonUtil.GetString(spec, "interlock_address");
            if (!string.IsNullOrWhiteSpace(interlock))
            {
                _ctx.SetProp(part, 2, new[] { 285 }, true); // InterLockAddrChk
                resolvedAddresses["interlock_address"] = _ctx.SetAddressProp(part, 2, new[] { 286 }, interlock);
            }
            var secLvl = JsonUtil.GetNullableInt(spec, "security_level");
            if (secLvl.HasValue && secLvl.Value > 0)
            {
                _ctx.SetProp(part, 2, new[] { 289 }, true); // SecurityFuncUse
                _ctx.SetProp(part, 2, new[] { 290 }, secLvl.Value);
            }

            // Status Nameplates (State 0, State 1, ... via bf2.b() returning f[])
            var labels = JsonUtil.GetStringList(spec, "labels");
            string lblCommon = JsonUtil.GetString(spec, "label") ?? JsonUtil.GetString(spec, "text");
            string lblOff = JsonUtil.GetString(spec, "label_off") ?? (labels.Count > 0 ? labels[0] : lblCommon);
            string lblOn = JsonUtil.GetString(spec, "label_on") ?? (labels.Count > 1 ? labels[1] : lblOff);

            var bArrM = part.GetType().GetMethods(All).FirstOrDefault(m => !m.IsStatic && m.Name == "b" && m.GetParameters().Length == 0 && m.ReturnType.IsArray && m.ReturnType.GetElementType().Name == "f");
            if (bArrM != null && (lblOff != null || lblOn != null || labels.Count > 0))
            {
                Array fArr = (Array)bArrM.Invoke(part, null);
                for (int i = 0; i < fArr.Length; i++)
                {
                    var fItem = fArr.GetValue(i);
                    int gId = (int)fItem.GetType().GetMethod("g", All).Invoke(fItem, null);
                    int jState = (int)fItem.GetType().GetMethod("j", All).Invoke(fItem, null);
                    string txt = jState < labels.Count ? labels[jState] : (jState == 0 ? lblOff : (jState == 1 ? lblOn : lblCommon));
                    if (txt != null)
                        _ctx.SetProp(part, 2, new[] { gId, 0, 1 }, txt); // bfe -> ahe.DirectText
                }
            }

            // Status Colors (StatusColor00 = 842, stride = 8; PartsDispColor=+1, PartsDispBgColor=+3, PartsDispFrameColor=+4)
            var colorList = JsonUtil.GetStringList(spec, "colors");
            var cCommon = JsonUtil.ParseColor(JsonUtil.GetString(spec, "color") ?? JsonUtil.GetString(spec, "bg_color"));
            var cOff = JsonUtil.ParseColor(JsonUtil.GetString(spec, "color_off") ?? (colorList.Count > 0 ? colorList[0] : null)) ?? cCommon;
            var cOn = JsonUtil.ParseColor(JsonUtil.GetString(spec, "color_on") ?? (colorList.Count > 1 ? colorList[1] : null)) ?? cOff;
            var cFrame = JsonUtil.ParseColor(JsonUtil.GetString(spec, "frame_color") ?? JsonUtil.GetString(spec, "border_color"));

            int stateCount = Math.Max(2, colorList.Count);
            for (int st = 0; st < stateCount; st++)
            {
                Color? sc = st < colorList.Count ? JsonUtil.ParseColor(colorList[st]) : (st == 0 ? cOff : (st == 1 ? cOn : null));
                int baseColorId = 842 + st * 8;
                if (sc.HasValue)
                {
                    try { _ctx.SetProp(part, 2, new[] { baseColorId + 1, 0 }, sc.Value); } catch { }
                }
                if (cFrame.HasValue)
                {
                    try { _ctx.SetProp(part, 2, new[] { baseColorId + 4, 0 }, cFrame.Value); } catch { }
                }
            }
        }

        private void ConfigureDataDisplay(object part, string typeName, int actionId, Dictionary<string, object> spec, Dictionary<string, string> resolvedAddresses, List<string> notes)
        {
            bool isChar = actionId == 4257 || typeName.Equals("text_display", StringComparison.OrdinalIgnoreCase) || typeName.Equals("string_display", StringComparison.OrdinalIgnoreCase);
            bool isDate = actionId == 4258 || typeName.Equals("datetime_display", StringComparison.OrdinalIgnoreCase) || typeName.Equals("clock", StringComparison.OrdinalIgnoreCase);

            if (isChar)
            {
                string addr = JsonUtil.GetString(spec, "address") ?? JsonUtil.GetString(spec, "word_address");
                if (!string.IsNullOrWhiteSpace(addr))
                    resolvedAddresses["word_address"] = _ctx.SetAddressProp(part, 2, new[] { 58 }, addr); // BasicCharWordAddress_Addr=58
                var charCnt = JsonUtil.GetNullableInt(spec, "char_count") ?? JsonUtil.GetNullableInt(spec, "length");
                if (charCnt.HasValue && charCnt.Value > 0) _ctx.SetProp(part, 2, new[] { 151 }, charCnt.Value);

                bool allowInput = JsonUtil.GetBool(spec, "allow_input", false);
                if (allowInput)
                {
                    _ctx.SetProp(part, 2, new[] { 24 }, true);
                    _ctx.SetProp(part, 2, new[] { 219 }, JsonUtil.GetBool(spec, "popup_keyboard", true));
                }

                var fg = JsonUtil.ParseColor(JsonUtil.GetString(spec, "text_color") ?? JsonUtil.GetString(spec, "fore_color"));
                if (fg.HasValue) _ctx.SetProp(part, 2, new[] { 193, 0 }, fg.Value);
                var bg = JsonUtil.ParseColor(JsonUtil.GetString(spec, "bg_color") ?? JsonUtil.GetString(spec, "back_color"));
                if (bg.HasValue) _ctx.SetProp(part, 2, new[] { 195, 0 }, bg.Value);
                var fr = JsonUtil.ParseColor(JsonUtil.GetString(spec, "frame_color") ?? JsonUtil.GetString(spec, "border_color"));
                if (fr.HasValue) _ctx.SetProp(part, 2, new[] { 198, 0 }, fr.Value);
                return;
            }

            if (isDate)
            {
                var showDate = JsonUtil.GetNullableBool(spec, "show_date");
                var showTime = JsonUtil.GetNullableBool(spec, "show_time");
                if (showDate.HasValue) _ctx.SetProp(part, 2, new[] { 77 }, showDate.Value);
                if (showTime.HasValue) _ctx.SetProp(part, 2, new[] { 80 }, showTime.Value);
                var df = JsonUtil.GetNullableInt(spec, "date_format");
                if (df.HasValue) _ctx.SetProp(part, 2, new[] { 78 }, df.Value);
                var tf = JsonUtil.GetNullableInt(spec, "time_format");
                if (tf.HasValue) _ctx.SetProp(part, 2, new[] { 81 }, tf.Value);
                var fg = JsonUtil.ParseColor(JsonUtil.GetString(spec, "text_color") ?? JsonUtil.GetString(spec, "fore_color"));
                if (fg.HasValue) _ctx.SetProp(part, 2, new[] { 206, 0 }, fg.Value);
                var bg = JsonUtil.ParseColor(JsonUtil.GetString(spec, "bg_color") ?? JsonUtil.GetString(spec, "back_color"));
                if (bg.HasValue) _ctx.SetProp(part, 2, new[] { 208, 0 }, bg.Value);
                var fr = JsonUtil.ParseColor(JsonUtil.GetString(spec, "frame_color"));
                if (fr.HasValue) _ctx.SetProp(part, 2, new[] { 211, 0 }, fr.Value);
                return;
            }

            // Numeric Display / Input (4255 / 4256)
            string dtype = (JsonUtil.GetString(spec, "data_type") ?? "").Trim().ToLowerInvariant();
            if (!string.IsNullOrEmpty(dtype))
            {
                // ok.aa: Dec16=5, Hex16=6, Oct16=7, BCD16=8, Bin16=9, Dec32=10, Hex32=11, Bin32=12, BCD32=13, Float32=14
                int aaVal = 5;
                switch (dtype)
                {
                    case "dec16": case "int16": case "uint16": case "word": aaVal = 5; break;
                    case "hex16": aaVal = 6; break;
                    case "bcd16": aaVal = 8; break;
                    case "bin16": aaVal = 9; break;
                    case "dec32": case "int32": case "uint32": case "dword": case "dint": aaVal = 10; break;
                    case "hex32": aaVal = 11; break;
                    case "bcd32": aaVal = 13; break;
                    case "float": case "float32": case "real": aaVal = 14; break;
                }
                try { _ctx.SetProp(part, 2, new[] { 50 }, aaVal); } catch { }
            }

            string numAddr = JsonUtil.GetString(spec, "address") ?? JsonUtil.GetString(spec, "word_address");
            if (!string.IsNullOrWhiteSpace(numAddr))
                resolvedAddresses["word_address"] = _ctx.SetAddressProp(part, 2, new[] { 25 }, numAddr); // BasicNumMonitorWordAddress_Addr=25

            var digits = JsonUtil.GetNullableInt(spec, "digits");
            if (digits.HasValue && digits.Value > 0) _ctx.SetProp(part, 2, new[] { 131 }, digits.Value);

            var decs = JsonUtil.GetNullableInt(spec, "decimal_places") ?? JsonUtil.GetNullableInt(spec, "decimals");
            if (decs.HasValue && decs.Value >= 0) _ctx.SetProp(part, 2, new[] { 133 }, decs.Value);

            var zeroSup = JsonUtil.GetNullableBool(spec, "zero_suppress");
            if (zeroSup.HasValue) _ctx.SetProp(part, 2, new[] { 137 }, zeroSup.Value);

            bool allowNumInput = JsonUtil.GetBool(spec, "allow_input", false);
            if (allowNumInput)
            {
                _ctx.SetProp(part, 2, new[] { 24 }, true); // BasicInputPermission2State_Chk
                _ctx.SetProp(part, 2, new[] { 219 }, JsonUtil.GetBool(spec, "popup_keyboard", true)); // InputPopUpKeyboard2State_Chk
                _ctx.SetProp(part, 2, new[] { 222 }, true); // InputValueDisp
                _ctx.SetProp(part, 2, new[] { 223 }, true); // InputRangeDisp
            }

            var minV = JsonUtil.GetNullableDouble(spec, "input_min") ?? JsonUtil.GetNullableDouble(spec, "min");
            var maxV = JsonUtil.GetNullableDouble(spec, "input_max") ?? JsonUtil.GetNullableDouble(spec, "max");
            if (minV.HasValue || maxV.HasValue)
            {
                try
                {
                    _ctx.SetProp(part, 2, new[] { 34 }, true); // BasicNumInputRange2State_Chk
                    if (minV.HasValue) _ctx.SetProp(part, 2, new[] { 44 }, minV.Value);
                    if (maxV.HasValue) _ctx.SetProp(part, 2, new[] { 46 }, maxV.Value);
                }
                catch { }
            }

            var secLvl = JsonUtil.GetNullableInt(spec, "security_level");
            if (secLvl.HasValue && secLvl.Value > 0)
            {
                _ctx.SetProp(part, 2, new[] { 237 }, true); // InputSecurityFuncUse_Chk
                _ctx.SetProp(part, 2, new[] { 238 }, secLvl.Value);
            }

            // Colors for Numeric Display (RangeNo00 = 252; Frame = 172)
            var frameC = JsonUtil.ParseColor(JsonUtil.GetString(spec, "frame_color") ?? JsonUtil.GetString(spec, "border_color"));
            if (frameC.HasValue) { try { _ctx.SetProp(part, 2, new[] { 172, 0 }, frameC.Value); } catch { } }
            // RangeNo00 sub-items: NumColor=+2, PlateColor=+4
            var textC = JsonUtil.ParseColor(JsonUtil.GetString(spec, "text_color") ?? JsonUtil.GetString(spec, "fore_color"));
            if (textC.HasValue) { try { _ctx.SetProp(part, 2, new[] { 254, 0 }, textC.Value); } catch { } }
            var bgC = JsonUtil.ParseColor(JsonUtil.GetString(spec, "bg_color") ?? JsonUtil.GetString(spec, "back_color"));
            if (bgC.HasValue) { try { _ctx.SetProp(part, 2, new[] { 256, 0 }, bgC.Value); } catch { } }
        }

        private void ConfigureGraph(object part, Dictionary<string, object> spec, Dictionary<string, string> resolvedAddresses, List<string> notes)
        {
            // aoo.w: Moniter_Addr=39, BitLength_NumS=41, InputMin_NumS=44, InputMax_NumS=45, PrvMin_NumS=49, PrvMax_NumS=50, StDispDrt_Cmb=52, Frame_Color=375, Bg_Color=377
            string addr = JsonUtil.GetString(spec, "address") ?? JsonUtil.GetString(spec, "word_address");
            if (!string.IsNullOrWhiteSpace(addr))
                resolvedAddresses["monitor_address"] = _ctx.SetAddressProp(part, 2, new[] { 39 }, addr);

            var minV = JsonUtil.GetNullableDouble(spec, "min");
            var maxV = JsonUtil.GetNullableDouble(spec, "max");
            if (minV.HasValue)
            {
                try { _ctx.SetProp(part, 2, new[] { 44 }, minV.Value); _ctx.SetProp(part, 2, new[] { 49 }, minV.Value); } catch { }
            }
            if (maxV.HasValue)
            {
                try { _ctx.SetProp(part, 2, new[] { 45 }, maxV.Value); _ctx.SetProp(part, 2, new[] { 50 }, maxV.Value); } catch { }
            }

            var frameC = JsonUtil.ParseColor(JsonUtil.GetString(spec, "frame_color") ?? JsonUtil.GetString(spec, "border_color"));
            if (frameC.HasValue) { try { _ctx.SetProp(part, 2, new[] { 375, 0 }, frameC.Value); } catch { } }
            var bgC = JsonUtil.ParseColor(JsonUtil.GetString(spec, "bg_color") ?? JsonUtil.GetString(spec, "back_color"));
            if (bgC.HasValue) { try { _ctx.SetProp(part, 2, new[] { 377, 0 }, bgC.Value); } catch { } }
        }

        private void ConfigureHistoricalTrend(object part, Dictionary<string, object> spec, List<string> notes)
        {
            // bon.n: SamplingGNo_Cmb=59, ChannelCnt_NumS=60, LLimitVal_NumS=324, ULimitVal_NumS=328
            var grp = JsonUtil.GetNullableInt(spec, "sampling_group");
            if (grp.HasValue && grp.Value >= 1)
            {
                try { _ctx.SetProp(part, 2, new[] { 59 }, grp.Value); } catch { }
            }
            var chs = JsonUtil.GetNullableInt(spec, "channel_count");
            if (chs.HasValue && chs.Value >= 1)
            {
                try { _ctx.SetProp(part, 2, new[] { 60 }, chs.Value); } catch { }
            }
            var minV = JsonUtil.GetNullableDouble(spec, "min");
            var maxV = JsonUtil.GetNullableDouble(spec, "max");
            if (minV.HasValue) { try { _ctx.SetProp(part, 2, new[] { 324 }, minV.Value); } catch { } }
            if (maxV.HasValue) { try { _ctx.SetProp(part, 2, new[] { 328 }, maxV.Value); } catch { } }
        }

        private void ConfigureAlarmDisplay(object part, Dictionary<string, object> spec, List<string> notes)
        {
            // a9i.s: ActionMode_Cmb=67 (0=Active, 1=History, 2=Log), DisplayBlock_Cmb=69 (0..7 = Block1..8), DisplayMessageLines=72
            string mode = (JsonUtil.GetString(spec, "mode") ?? "active").Trim().ToLowerInvariant();
            int modeVal = mode == "history" ? 1 : mode == "log" ? 2 : 0;
            try { _ctx.SetProp(part, 2, new[] { 67 }, modeVal); } catch { }

            int block = JsonUtil.GetInt(spec, "block", 1);
            if (block >= 1 && block <= 8)
            {
                try { _ctx.SetProp(part, 2, new[] { 69 }, block - 1); } catch { }
            }
            var lines = JsonUtil.GetNullableInt(spec, "display_lines") ?? JsonUtil.GetNullableInt(spec, "lines");
            if (lines.HasValue && lines.Value > 0)
            {
                try { _ctx.SetProp(part, 2, new[] { 72 }, lines.Value); } catch { }
            }
        }

        private void ConfigureTextAlarm(object part, Dictionary<string, object> spec)
        {
            // ge.b: TextNo_Cmb=66 (0=Constant, 1=Address), TextScNo_NumS=67 (Text Screen 1..8999)
            var textScreen = JsonUtil.GetNullableInt(spec, "text_screen");
            if (textScreen.HasValue && textScreen.Value >= 1)
            {
                try
                {
                    _ctx.SetProp(part, 2, new[] { 66 }, 0);
                    _ctx.SetProp(part, 2, new[] { 67 }, textScreen.Value);
                }
                catch { }
            }
        }

        private void ConfigureWindowCall(object part, Dictionary<string, object> spec, Dictionary<string, string> resolvedAddresses, List<string> notes)
        {
            // ax1.i: BasicWndType_Cmb=21 (0=Bit, 1=Word, 2=Switch), BasicWndNo_NumS=22, BasicWordWndAddress_Addr=23, BasicBitWndAddress_Addr=26
            string wmode = (JsonUtil.GetString(spec, "window_mode") ?? "bit").Trim().ToLowerInvariant();
            int modeVal = wmode == "word" ? 1 : wmode == "switch" ? 2 : 0;
            try { _ctx.SetProp(part, 2, new[] { 21 }, modeVal); } catch { }
            int winNo = JsonUtil.GetInt(spec, "window_number", 1);
            try { _ctx.SetProp(part, 2, new[] { 22 }, winNo); } catch { }
            string addr = JsonUtil.GetString(spec, "address");
            if (!string.IsNullOrWhiteSpace(addr))
            {
                int addrAttr = modeVal == 1 ? 23 : 26;
                resolvedAddresses["window_address"] = _ctx.SetAddressProp(part, 2, new[] { addrAttr }, addr);
            }
        }

        public List<object> EnumerateScreenParts(object qr)
        {
            var All = GpProContext.All;
            object children = qr.GetType().GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType == _ctx.N1Type).Invoke(qr, null);
            var ba6M = children.GetType().GetMethod("ba6", All) ?? children.GetType().GetInterfaces().Select(i => i.GetMethod("ba6", All)).First(m => m != null);
            object sdEnum = ba6M.Invoke(children, null);
            MethodInfo sdCur = sdEnum.GetType().GetMethod("a21", All) ?? sdEnum.GetType().GetInterfaces().Select(i => i.GetMethod("a21", All)).FirstOrDefault(m => m != null);
            var list = new List<object>();
            var ienum = (IEnumerator)sdEnum;
            while (ienum.MoveNext())
            {
                list.Add(sdCur != null ? sdCur.Invoke(sdEnum, null) : ienum.Current);
            }
            return list;
        }

        public List<Dictionary<string, object>> InspectScreenParts(object gu, object qr)
        {
            var All = GpProContext.All;
            object b0 = _session.GetManager(gu, _ctx.A9dType);
            var parts = EnumerateScreenParts(qr);
            var result = new List<Dictionary<string, object>>();

            for (int i = 0; i < parts.Count; i++)
            {
                object p = parts[i];
                string cls = p.GetType().Name;
                var item = new Dictionary<string, object>
                {
                    ["index"] = i,
                    ["parts_id"] = ReadPartsId(p),
                    ["type"] = MapClassToFriendlyType(p),
                    ["native_class"] = cls,
                    ["x"] = _ctx.ReadFloatProp(p, 2, 2) ?? 0f,
                    ["y"] = _ctx.ReadFloatProp(p, 2, 3) ?? 0f,
                    ["width"] = _ctx.ReadFloatProp(p, 2, 4) ?? 0f,
                    ["height"] = _ctx.ReadFloatProp(p, 2, 5) ?? 0f,
                    ["comment"] = _ctx.ReadStringProp(p, 2, 8) ?? ""
                };

                var addrs = new Dictionary<string, string>();
                if (cls == "a05")
                {
                    item["text"] = _ctx.ReadStringProp(p, 2, 32, 1) ?? "";
                }
                else if (cls == "bf2")
                {
                    // Inspect switch sub-functions & lamp addresses & labels
                    try
                    {
                        object tp = _ctx.BeoType.GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType.Name == "tp").Invoke(p, null);
                        object a85 = tp.GetType().GetMethod("tq", All).Invoke(tp, null);
                        MethodInfo bjkM = a85.GetType().GetMethod("bjk", All) ?? a85.GetType().GetInterfaces().Select(x => x.GetMethod("bjk", All)).FirstOrDefault(m => m != null);
                        MethodInfo ttM = tp.GetType().GetMethods(All).First(m => m.Name == "tt" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == typeof(int));
                        MethodInfo a3eB = _ctx.A3eType.GetMethods(All).First(m => !m.IsStatic && m.Name == "b" && m.GetParameters().Length == 0 && m.ReturnType == typeof(int));
                        var en = (IEnumerator)a85;
                        while (en.MoveNext())
                        {
                            object aix = bjkM != null ? bjkM.Invoke(a85, null) : en.Current;
                            object a3eK = aix.GetType().GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType == _ctx.A3eType).Invoke(aix, null);
                            int baseKey = (int)a3eB.Invoke(a3eK, null);
                            int cat = (int)ttM.Invoke(tp, new object[] { baseKey });
                            if (cat == 2) TryAddAddr(addrs, "bit_address", b0, _ctx.GetProp(p, 2, baseKey + 2));
                            else if (cat == 14) TryAddAddr(addrs, "word_address", b0, _ctx.GetProp(p, 2, baseKey + 2));
                            else if (cat == 28) item["target_screen"] = _ctx.ReadIntProp(p, 2, baseKey + 2) ?? 1;
                        }
                        if (_ctx.ReadBoolProp(p, 2, 312) == true)
                        {
                            TryAddAddr(addrs, "lamp_bit_address", b0, _ctx.GetProp(p, 2, 316));
                            TryAddAddr(addrs, "lamp_word_address", b0, _ctx.GetProp(p, 2, 322));
                        }
                        var bArrM = p.GetType().GetMethods(All).FirstOrDefault(m => !m.IsStatic && m.Name == "b" && m.GetParameters().Length == 0 && m.ReturnType.IsArray && m.ReturnType.GetElementType().Name == "f");
                        if (bArrM != null)
                        {
                            Array fArr = (Array)bArrM.Invoke(p, null);
                            var lbls = new List<string>();
                            for (int k = 0; k < fArr.Length; k++)
                            {
                                int gId = (int)fArr.GetValue(k).GetType().GetMethod("g", All).Invoke(fArr.GetValue(k), null);
                                lbls.Add(_ctx.ReadStringProp(p, 2, gId, 0, 1) ?? "");
                            }
                            item["labels"] = lbls;
                        }
                    }
                    catch { }
                }
                else if (cls == "ok")
                {
                    TryAddAddr(addrs, "word_address", b0, _ctx.GetProp(p, 2, 25));
                    TryAddAddr(addrs, "char_address", b0, _ctx.GetProp(p, 2, 58));
                    item["allow_input"] = _ctx.ReadBoolProp(p, 2, 24) ?? false;
                    item["digits"] = _ctx.ReadIntProp(p, 2, 131) ?? 0;
                    item["decimal_places"] = _ctx.ReadIntProp(p, 2, 133) ?? 0;
                }
                else if (cls == "aoo")
                {
                    TryAddAddr(addrs, "monitor_address", b0, _ctx.GetProp(p, 2, 39));
                }
                else if (cls == "a9i")
                {
                    item["alarm_block"] = (_ctx.ReadIntProp(p, 2, 69) ?? 0) + 1;
                    item["alarm_mode"] = _ctx.ReadIntProp(p, 2, 67) ?? 0;
                }
                else if (cls == "bon")
                {
                    item["sampling_group"] = _ctx.ReadIntProp(p, 2, 59) ?? 1;
                }
                else if (cls == "ax1")
                {
                    item["window_number"] = _ctx.ReadIntProp(p, 2, 22) ?? 1;
                    TryAddAddr(addrs, "window_bit_address", b0, _ctx.GetProp(p, 2, 26));
                }

                if (addrs.Count > 0) item["addresses"] = addrs;
                result.Add(item);
            }
            return result;
        }

        public int DeleteParts(object qr, List<string> partsIds, List<int> indices, bool clearAll)
        {
            var All = GpProContext.All;
            object children = qr.GetType().GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType == _ctx.N1Type).Invoke(qr, null);
            var parts = EnumerateScreenParts(qr);
            var toRemove = new List<object>();

            if (clearAll)
            {
                toRemove.AddRange(parts);
            }
            else
            {
                var idSet = new HashSet<string>(partsIds ?? new List<string>(), StringComparer.OrdinalIgnoreCase);
                var idxSet = new HashSet<int>(indices ?? new List<int>());
                for (int i = 0; i < parts.Count; i++)
                {
                    if (idxSet.Contains(i) || idSet.Contains(ReadPartsId(parts[i])))
                        toRemove.Add(parts[i]);
                }
            }

            MethodInfo removeM = children.GetType().GetMethods(All)
                .FirstOrDefault(m => m.GetParameters().Length == 2 && m.GetParameters()[0].ParameterType.IsAssignableFrom(_ctx.BeoType) && m.GetParameters()[1].ParameterType.IsByRef && m.Name != "ae6");
            int removed = 0;
            foreach (var p in toRemove)
            {
                if (removeM != null)
                {
                    removeM.Invoke(children, new object[] { p, _ctx.IdZero });
                    removed++;
                }
            }
            return removed;
        }

        public string ReadPartsId(object part)
        {
            try
            {
                object px = _ctx.GetPxM.Invoke(part, null);
                return px?.ToString() ?? "";
            }
            catch { return ""; }
        }

        private void TryAddAddr(Dictionary<string, string> addrs, string key, object b0, object aleObj)
        {
            if (aleObj == null || !_ctx.AleType.IsInstanceOfType(aleObj)) return;
            string s = _ctx.FormatAle(b0, aleObj);
            if (!string.IsNullOrWhiteSpace(s)) addrs[key] = s;
        }

        private static string MapClassToFriendlyType(object part)
        {
            switch (part.GetType().Name)
            {
                case "a05": return "text";
                case "a4o": return "rectangle";
                case "bj2": return "circle";
                case "ajm": return "line";
                case "bf2": return "switch_lamp";
                case "ok": return "data_display";
                case "aoo": return "bar_graph";
                case "bon": return "historical_trend";
                case "a9i": return "alarm_display";
                case "ge": return "text_alarm";
                case "cn": return "message_display";
                case "ax1": return "window_call";
                case "ail": return "group";
                default: return part.GetType().Name;
            }
        }
    }
}
