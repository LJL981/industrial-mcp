using System.Text.Json;

namespace ProfaceGppro.McpServer;

internal sealed record McpToolDefinition(string Name, string Description, string InputSchemaJson);

internal static class ToolCatalog
{
    public static IReadOnlyList<McpToolDefinition> All { get; } = new List<McpToolDefinition>
    {
        new("gppro_doctor",
            "Check local Pro-face GP-Pro EX installation, headless zero-GUI kernel health, version, and live HMI/PLC catalog counts.",
            """{"type":"object","properties":{},"additionalProperties":false}"""),

        new("gppro_list_models",
            "Search live local Pro-face HMI model catalog (HmiInfo.xml, 230+ models: GP4000, SP5000, ST6000, STM6000, ET6000, LT4000M, WinGP, etc.).",
            """{"type":"object","properties":{"query":{"type":"string","description":"Substring filter on model/series, e.g. 'GP-4501', 'ST-6500', 'SP-5510'"},"series":{"type":"string","description":"Series filter, e.g. 'GP4000', 'ST6000', 'SP5000'"},"limit":{"type":"integer","default":50}}}"""),

        new("gppro_list_drivers",
            "Search live local PLC driver catalog (PlcInfo.xml, 130+ drivers: Mitsubishi SLMP/Q/FX, Siemens S7/TIA, Modbus TCP/RTU, Omron EtherNet/IP/FINS, Rockwell, Schneider, Inovance, etc.).",
            """{"type":"object","properties":{"query":{"type":"string","description":"Keyword search across maker, driver name, or dll_name"},"maker":{"type":"string","description":"Manufacturer filter, e.g. 'Mitsubishi', 'Siemens', 'Modbus', 'OMRON'"},"port":{"type":"string","description":"Port filter: TCP, UDP, SIO, USB, ETHERNET"},"limit":{"type":"integer","default":60}}}"""),

        new("gppro_list_part_types",
            "List all supported native Pro-face part types, action IDs, configurable properties, and PLC/internal address examples.",
            """{"type":"object","properties":{},"additionalProperties":false}"""),

        new("gppro_create_project",
            "Create a brand-new Pro-face GP-Pro EX project (.prx or .prxe) completely headlessly with chosen HMI model and 1..N PLC drivers.",
            """{"type":"object","required":["project_path"],"properties":{"project_path":{"type":"string","description":"Output .prx or .prxe absolute path"},"hmi_model":{"type":"string","default":"GP-4601T","description":"HMI model name from gppro_list_models (e.g. GP-4601T [800x600], GP-4501T [640x480], ST-6500T [800x480], SP-5510W [1280x800])"},"plc_driver":{"type":"string","default":"MOD_GRE","description":"PLC driver dll_name or alias (e.g. MIT_SLMP, SIES7TCP, MOD_GRE, MOD_TCPM, OMR_ETIP, SIT_MODT)"},"port":{"type":"string","description":"Connection port: TCP, UDP, COM1, COM2, USB (auto-selected if omitted)"},"plc_drivers":{"type":"array","description":"Optional array of {driver, port} for multi-PLC projects","items":{"type":"object","properties":{"driver":{"type":"string"},"port":{"type":"string"}}}},"initial_screen_title":{"type":"string","default":"Main_Overview"},"initial_screen_bg":{"type":"string","description":"Initial screen background color (#RRGGBB)"},"comment":{"type":"string"}}}"""),

        new("gppro_inspect_project",
            "Inspect an existing .prx or .prxe project: HMI model, PLC drivers, all screens (with titles & part counts), symbol variables, alarm blocks, sampling groups, text table, and optional native Error Check.",
            """{"type":"object","required":["project_path"],"properties":{"project_path":{"type":"string"},"include_error_check":{"type":"boolean","default":false},"load_screen_titles":{"type":"boolean","default":true}}}"""),

        new("gppro_convert_project",
            "Run official Designer.Frame.exe --convert headlessly to verify binary format integrity and round-trip compatibility.",
            """{"type":"object","required":["project_path"],"properties":{"project_path":{"type":"string"},"output_path":{"type":"string","description":"Optional output path; if omitted uses a temporary file for round-trip verification"}}}"""),

        new("gppro_configure_system",
            "Update global project metadata/comment and inspect system HMI/PLC device configuration.",
            """{"type":"object","required":["project_path"],"properties":{"project_path":{"type":"string"},"output_path":{"type":"string"},"comment":{"type":"string"}}}"""),

        new("gppro_upsert_screen",
            "Create or update a screen (Base, Window/Popup, Header, Footer, Keyboard) with title, background color, and optional window dimensions.",
            """{"type":"object","required":["project_path","screen_number"],"properties":{"project_path":{"type":"string"},"output_path":{"type":"string"},"screen_type":{"type":"string","default":"Base","enum":["Base","Window","Header","Footer","Keyboard"]},"screen_number":{"type":"integer","minimum":1},"title":{"type":"string"},"bg_color":{"type":"string","description":"Background color (#RRGGBB)"},"width":{"type":"integer"},"height":{"type":"integer"}}}"""),

        new("gppro_delete_screen",
            "Delete a screen by type and screen number from a .prx/.prxe project.",
            """{"type":"object","required":["project_path","screen_number"],"properties":{"project_path":{"type":"string"},"output_path":{"type":"string"},"screen_type":{"type":"string","default":"Base","enum":["Base","Window","Header","Footer","Keyboard"]},"screen_number":{"type":"integer","minimum":1}}}"""),

        new("gppro_inspect_screen",
            "Load and inspect every native part on a screen: index, PartsID, type, bounds (x/y/w/h), text/labels, bound PLC/internal addresses, and key settings.",
            """{"type":"object","required":["project_path","screen_number"],"properties":{"project_path":{"type":"string"},"screen_type":{"type":"string","default":"Base","enum":["Base","Window","Header","Footer","Keyboard"]},"screen_number":{"type":"integer","minimum":1}}}"""),

        new("gppro_add_parts",
            "Batch add and fully configure native Pro-face parts on a screen (rectangle, circle, line, text, bit_switch, word_switch, screen_switch, special_switch, bit_lamp, word_lamp, numeric_display, numeric_float, text_display, datetime_display, bar_graph, historical_trend, alarm_display, text_alarm, window_call) with native address parsing and Error Check.",
            """{"type":"object","required":["project_path","screen_number","parts"],"properties":{"project_path":{"type":"string"},"output_path":{"type":"string"},"screen_type":{"type":"string","default":"Base","enum":["Base","Window","Header","Footer","Keyboard"]},"screen_number":{"type":"integer","minimum":1},"create_screen_if_missing":{"type":"boolean","default":true},"parts":{"type":"array","items":{"type":"object","required":["type"],"properties":{"type":{"type":"string"},"x":{"type":"number"},"y":{"type":"number"},"width":{"type":"number"},"height":{"type":"number"},"address":{"type":"string"},"label":{"type":"string"},"text":{"type":"string"},"color":{"type":"string"}}}}}}"""),

        new("gppro_update_part",
            "Modify properties (bounds, text, address, colors, or raw_attributes) of an existing part on a screen by parts_id or index.",
            """{"type":"object","required":["project_path","screen_number","updates"],"properties":{"project_path":{"type":"string"},"output_path":{"type":"string"},"screen_type":{"type":"string","default":"Base"},"screen_number":{"type":"integer","minimum":1},"parts_id":{"type":"string"},"index":{"type":"integer"},"updates":{"type":"object"}}}"""),

        new("gppro_delete_parts",
            "Delete one or more parts from a screen by parts_ids, indices, or clear_all=true.",
            """{"type":"object","required":["project_path","screen_number"],"properties":{"project_path":{"type":"string"},"output_path":{"type":"string"},"screen_type":{"type":"string","default":"Base"},"screen_number":{"type":"integer","minimum":1},"parts_ids":{"type":"array","items":{"type":"string"}},"indices":{"type":"array","items":{"type":"integer"}},"clear_all":{"type":"boolean","default":false}}}"""),

        new("gppro_upsert_symbols",
            "Create or update Symbol Variables (bit, int16, int32, float32, string) mapped to PLC or internal HMI addresses.",
            """{"type":"object","required":["project_path","symbols"],"properties":{"project_path":{"type":"string"},"output_path":{"type":"string"},"symbols":{"type":"array","items":{"type":"object","required":["name","data_type"],"properties":{"name":{"type":"string"},"data_type":{"type":"string","enum":["bit","int16","int32","float32","string"]},"address":{"type":"string"},"retentive":{"type":"boolean","default":false},"comment":{"type":"string"}}}}}}"""),

        new("gppro_delete_symbols",
            "Delete symbol variables by name from a project.",
            """{"type":"object","required":["project_path","names"],"properties":{"project_path":{"type":"string"},"output_path":{"type":"string"},"names":{"type":"array","items":{"type":"string"}}}}"""),

        new("gppro_export_symbols_csv",
            "Export all symbol variables of a project to a UTF-8 CSV file.",
            """{"type":"object","required":["project_path","csv_path"],"properties":{"project_path":{"type":"string"},"csv_path":{"type":"string"}}}"""),

        new("gppro_upsert_alarms",
            "Configure native Alarm Settings Block (1..8) with Bit Alarms and/or Word Alarms, trigger conditions, alarm levels (0..7), optional text table / sub-display links, localized alarm messages, and History/Log recording.",
            """{"type":"object","required":["project_path"],"properties":{"project_path":{"type":"string"},"output_path":{"type":"string"},"block":{"type":"integer","default":1,"minimum":1,"maximum":8},"enable_history":{"type":"boolean","default":true},"enable_log":{"type":"boolean","default":true},"bit_alarms":{"type":"array","items":{"type":"object","required":["address","message"],"properties":{"row":{"type":"integer"},"address":{"type":"string"},"trigger":{"type":"string","enum":["on","off"],"default":"on"},"message":{"type":"string"},"level":{"type":"integer","default":1,"minimum":0,"maximum":7},"text_table":{"type":"integer","minimum":0,"maximum":6096},"sub_display":{"type":"integer","minimum":0,"maximum":9999}}}},"word_alarms":{"type":"array","items":{"type":"object","required":["address","message"],"properties":{"row":{"type":"integer"},"address":{"type":"string"},"low":{"type":"number"},"high":{"type":"number"},"message":{"type":"string"},"level":{"type":"integer","minimum":0,"maximum":7},"text_table":{"type":"integer","minimum":0,"maximum":6096},"sub_display":{"type":"integer","minimum":0,"maximum":9999}}}}}}"""),

        new("gppro_upsert_text_table",
            "Create or update multi-language Text Table entries (index 1..N) supporting up to 16 language tables (zh/en/table_1..table_16).",
            """{"type":"object","required":["project_path","entries"],"properties":{"project_path":{"type":"string"},"output_path":{"type":"string"},"entries":{"type":"array","items":{"type":"object","required":["index"],"properties":{"index":{"type":"integer","minimum":1},"text":{"type":"string"},"en":{"type":"string"},"comment":{"type":"string"},"texts":{"type":"object"}}}}}}"""),

        new("gppro_configure_sampling",
            "Create or configure a Data Sampling Group (1..64) with start word address, word count, optional mode, occurrences, blocks, cycle (cycle_seconds or cycle_ms), backup flag, and comment for Historical Trend Graphs and data logging.",
            """{"type":"object","required":["project_path","group","start_address"],"properties":{"project_path":{"type":"string"},"output_path":{"type":"string"},"group":{"type":"integer","minimum":1,"maximum":64},"start_address":{"type":"string"},"word_count":{"type":"integer","default":4,"minimum":1},"mode":{"type":"string","enum":["constant_cycle","designated_time","bit_on_cycle","bit_change","bit_on"],"description":"Sampling execution condition (auto-set to constant_cycle when cycle_seconds/cycle_ms is specified)"},"occurrences":{"type":"integer","minimum":1,"maximum":65535,"description":"Number of sampling occurrences stored per block"},"blocks":{"type":"integer","minimum":1,"maximum":2048,"description":"Number of sampling blocks"},"cycle_seconds":{"type":"integer","minimum":1,"maximum":43200,"description":"Constant sampling cycle in seconds"},"cycle_ms":{"type":"integer","minimum":100,"maximum":43200000,"description":"Constant sampling cycle in milliseconds (100..900 in 100ms steps, or >=1000 converted to seconds)"},"backup":{"type":"boolean","description":"Enable SRAM backup for sampled data"},"comment":{"type":"string","description":"Sampling group comment"}}}"""),

        new("gppro_error_check",
            "Run GP-Pro EX's native full Error Check engine (ao4) and return structured Errors & Warnings with exact error codes, locations, and messages.",
            """{"type":"object","required":["project_path"],"properties":{"project_path":{"type":"string"}}}"""),

        new("gppro_build_project",
            "Flagship one-shot declarative HMI project builder: pass a complete JSON blueprint (HMI model, PLC drivers, symbols, text_table, sampling_groups, alarm_blocks, screens & parts) to generate a verified .prx/.prxe project with native Error Check and optional Designer.Frame --convert round-trip verification.",
            """{"type":"object","required":["output_path","screens"],"properties":{"output_path":{"type":"string"},"hmi_model":{"type":"string","default":"GP-4501T"},"plc_driver":{"type":"string","default":"MIT_SLMP"},"port":{"type":"string"},"plc_drivers":{"type":"array","items":{"type":"object"}},"comment":{"type":"string"},"verify_convert":{"type":"boolean","default":true},"symbols":{"type":"array","items":{"type":"object"}},"text_table":{"type":"array","items":{"type":"object"}},"sampling_groups":{"type":"array","items":{"type":"object"}},"alarm_blocks":{"type":"array","items":{"type":"object"}},"screens":{"type":"array","items":{"type":"object"}}}}""")
    };

    public static object ToMcpToolObject(McpToolDefinition def)
    {
        using var schemaDoc = JsonDocument.Parse(def.InputSchemaJson);
        return new Dictionary<string, object>
        {
            ["name"] = def.Name,
            ["description"] = def.Description,
            ["inputSchema"] = schemaDoc.RootElement.Clone()
        };
    }
}
