namespace ProfaceGppro.McpServer;

internal sealed record McpResourceDef(string Uri, string Name, string Description, string MimeType, string Content);
internal sealed record McpPromptDef(string Name, string Description, IReadOnlyList<McpPromptArg> Arguments, Func<Dictionary<string, string>, string> BuildText);
internal sealed record McpPromptArg(string Name, string Description, bool Required);

internal static class KnowledgeBase
{
    public static IReadOnlyList<McpResourceDef> Resources { get; } = new List<McpResourceDef>
    {
        new(
            "proface://guide/architecture-and-addresses",
            "Pro-face GP-Pro EX Architecture & Address Reference",
            "Core architecture, HMI series resolutions, popular PLC driver dll_names, and exact device address syntax for GP-Pro EX.",
            "text/markdown",
            """
            # Pro-face GP-Pro EX Headless Engineering Guide

            ## 1. Popular HMI Models & Resolutions
            - `GP-4601T` (GP4000 12.1" SVGA): **800 x 600**
            - `GP-4501T` / `GP-4401T` (GP4000 10.4"/7.5" VGA): **640 x 480**
            - `ST-6500T` (ST6000 10.4" WVGA): **800 x 480**
            - `SP-5510W` / `SP-5600T` (SP5000 10.1"/12.1"): **1280 x 800** / **800 x 600**
            Always call `gppro_list_models` to query exact resolutions of all 231 models installed locally.

            ## 2. Popular PLC Drivers (`dll_name` + Port)
            | Vendor | Protocol | `dll_name` | Default Port | Word Addr Example | Bit Addr Example |
            | --- | --- | --- | --- | --- | --- |
            | Mitsubishi | iQ-R/F SLMP Ethernet | `MIT_SLMP` | `TCP` (13) | `[PLC1]D00100` | `[PLC1]M00000` |
            | Mitsubishi | Q Series Ethernet | `MIT_QETH` | `TCP` (13) | `[PLC1]D00100` | `[PLC1]M00000` |
            | Mitsubishi | FX Ethernet | `MITFXETH` | `TCP` (13) | `[PLC1]D00100` | `[PLC1]M00000` |
            | Siemens | SIMATIC S7 Ethernet | `SIES7TCP` | `TCP` (13) | `[PLC1]DB1.DBW0` | `[PLC1]M0.0` |
            | Modbus-IDA | General MODBUS TCP | `MOD_GRE` | `TCP` (13) | `[PLC1]400001` | `[PLC1]000001` |
            | Schneider | MODBUS TCP Master | `MOD_TCPM` | `TCP` (13) | `[PLC1]400001` | `[PLC1]000001` |
            | OMRON | CS/CJ/NJ EtherNet/IP | `OMR_ETIP` | `TCP` (13) | `[PLC1]D00100` | `[PLC1]W00000` |
            | Inovance | Modbus TCP | `SIT_MODT` | `TCP` (13) | `[PLC1]400001` | `[PLC1]000001` |
            | HMI Internal | Internal LS / USR Area | (built-in) | - | `[#INTERNAL]LS0100` | `[#INTERNAL]LS010000` |

            ## 3. File Formats
            - `.prx`: Standard GP-Pro EX project file (recommended for broad compatibility).
            - `.prxe`: Extended GP-Pro EX 4.09+ container format.
            Both formats are automatically chosen based on the output filename extension.
            """),

        new(
            "proface://guide/parts-reference",
            "Pro-face Native Parts Property Reference",
            "Detailed schema for all 19 native GP-Pro EX part types supported by gppro_add_parts and gppro_build_project.",
            "text/markdown",
            """
            # Pro-face Native Parts Reference

            All parts support `x`, `y`, `width`, `height`, `comment`, and `raw_attributes`.
            Colors accept `#RRGGBB`, `#AARRGGBB`, `R,G,B`, named colors, or `transparent`.

            ## Drawing Parts
            - `rectangle`: `fill_color`, `border_color`, `border_width`, `fill_use`, `border_use`, `corner_length`
            - `circle`: `fill_color`, `border_color`, `border_width`
            - `line`: `color`, `line_width`, `arrow_type`
            - `text`: `text`, `fore_color`, `back_color`, `font_size`, `alignment` (`left|center|right`)

            ## Switch / Lamp Parts (`bf2`)
            - `bit_switch`: `address`, `action` (`momentary|set|reset|reverse`), `lamp_enabled`, `lamp_address`, `label_off`, `label_on`, `color_off`, `color_on`, `frame_color`, `security_level`, `interlock_address`
            - `word_switch`: `address`, `action` (`write|add|subtract`), `value`, `data_format` (`dec|bcd|hex`), `bit_length` (`16|32`), `label`, `color`
            - `screen_switch`: `target_screen`, `action` (`change|previous`), `label`, `color`, `frame_color`
            - `special_switch`: `special_action` (`window|alarm|alarm_block|trend|sampling|offline|reset`), `window_number`, `alarm_action`, `label`, `color`
            - `bit_lamp`: `address`, `label_off`, `label_on`, `color_off`, `color_on`, `frame_color`
            - `word_lamp`: `address`, `labels[]`, `colors[]`

            ## Data Display Parts (`ok`)
            - `numeric_display` / `numeric_float`: `address`, `data_type` (`dec16|dec32|float32|hex16|bcd16`), `digits`, `decimal_places`, `zero_suppress`, `allow_input`, `popup_keyboard`, `input_min`, `input_max`, `security_level`, `text_color`, `bg_color`, `frame_color`
            - `text_display`: `address`, `char_count`, `allow_input`, `popup_keyboard`, `text_color`, `bg_color`, `frame_color`
            - `datetime_display`: `show_date`, `show_time`, `date_format`, `time_format`, `text_color`, `bg_color`

            ## Charts, Alarms & Windows
            - `bar_graph`: `address`, `min`, `max`, `bg_color`, `frame_color`
            - `historical_trend`: `sampling_group` (1..64), `channel_count`, `min`, `max`
            - `alarm_display`: `mode` (`active|history|log`), `block` (1..8), `display_lines`
            - `text_alarm`: `block` (1..8)
            - `window_call`: `window_mode` (`bit|word|switch`), `window_number`, `address`
            """),

        new(
            "proface://guide/declarative-build-schema",
            "Declarative gppro_build_project Blueprint Schema",
            "Complete JSON blueprint template for generating multi-screen industrial HMI projects in one call.",
            "application/json",
            """
            {
              "output_path": "examples/demo_hmi.prx",
              "hmi_model": "GP-4601T",
              "plc_driver": "MIT_SLMP",
              "port": "TCP",
              "comment": "Industrial HMI Project",
              "verify_convert": true,
              "symbols": [
                { "name": "SysRun", "data_type": "bit", "address": "[PLC1]M00000", "comment": "System Running" },
                { "name": "PressurePV", "data_type": "int16", "address": "[PLC1]D00100", "comment": "Outlet Pressure x0.01 MPa" }
              ],
              "sampling_groups": [
                {
                  "group": 1,
                  "start_address": "[PLC1]D00100",
                  "word_count": 4,
                  "mode": "constant_cycle",
                  "occurrences": 120,
                  "blocks": 1,
                  "cycle_seconds": 1,
                  "backup": true,
                  "comment": "Process Trend Sampling"
                }
              ],
              "alarm_blocks": [
                {
                  "block": 1,
                  "enable_history": true,
                  "enable_log": true,
                  "bit_alarms": [
                    { "row": 1, "address": "[PLC1]M00100", "trigger": "on", "message": "Over-Pressure Fault", "level": 1, "sub_display": 0 }
                  ]
                }
              ],
              "screens": [
                {
                  "screen_type": "Base",
                  "screen_number": 1,
                  "title": "Overview",
                  "bg_color": "#0F172A",
                  "parts": [
                    { "type": "rectangle", "x": 0, "y": 0, "width": 800, "height": 56, "fill_color": "#1E293B", "border_color": "#38BDF8" },
                    { "type": "text", "x": 20, "y": 14, "width": 360, "height": 28, "text": "Process Overview", "fore_color": "#FFFFFF", "font_size": 22 },
                    { "type": "bit_switch", "x": 40, "y": 90, "width": 140, "height": 50, "address": "[PLC1]M00000", "action": "momentary", "lamp_enabled": true, "lamp_address": "[PLC1]M00010", "label_off": "START", "label_on": "RUNNING", "color_off": "#2563EB", "color_on": "#16A34A" },
                    { "type": "numeric_display", "x": 220, "y": 90, "width": 160, "height": 48, "address": "[PLC1]D00100", "digits": 4, "decimal_places": 2, "allow_input": true, "input_min": 0, "input_max": 1000 }
                  ]
                }
              ]
            }
            """)
    };

    public static IReadOnlyList<McpPromptDef> Prompts { get; } = new List<McpPromptDef>
    {
        new("design_industrial_hmi_project",
            "Design and build a complete multi-screen industrial Pro-face GP-Pro EX HMI project from process requirements.",
            new[]
            {
                new McpPromptArg("process_name", "Industrial process or machine name (e.g. Constant Pressure Water Supply)", true),
                new McpPromptArg("hmi_model", "Target Pro-face HMI model (default GP-4501T)", false),
                new McpPromptArg("plc_driver", "Target PLC driver dll_name (default MIT_SLMP)", false)
            },
            args =>
            {
                string proc = args.GetValueOrDefault("process_name", "Industrial Process HMI");
                string hmi = args.GetValueOrDefault("hmi_model", "GP-4501T");
                string plc = args.GetValueOrDefault("plc_driver", "MIT_SLMP");
                return $"""
                Please design and generate a complete, production-ready Pro-face GP-Pro EX (.prx) HMI project for "{proc}" targeting HMI `{hmi}` and PLC driver `{plc}`:
                1. Call `gppro_doctor` and check HMI dimensions via `gppro_list_models`.
                2. Design a cohesive industrial dark-slate visual grid (top header bar with title + datetime clock, main workspace cards, bottom navigation bar across all base screens).
                3. Include at least 4 Base screens (Process Overview, Parameter Settings with numeric keypad inputs, Trend & Sampling Monitor, Alarm Center) plus 1 Confirmation Window screen.
                4. Define complete Symbol Variables, Sampling Group 1, and Alarm Block 1 bit alarms.
                5. Build in one shot with `gppro_build_project` (`verify_convert: true`) and confirm `error_count == 0`, `warning_count == 0`, and `convert_verify.passed == true`.
                """;
            }),

        new("inspect_and_audit_prx",
            "Inspect an existing .prx/.prxe project, audit all screens/addresses/alarms, and run native Error Check.",
            new[] { new McpPromptArg("project_path", "Absolute path to the .prx or .prxe file", true) },
            args =>
            {
                string path = args.GetValueOrDefault("project_path", "");
                return $"""
                Please perform a full engineering audit on Pro-face project `{path}`:
                1. Run `gppro_inspect_project` with `include_error_check: true`.
                2. For every Base and Window screen, run `gppro_inspect_screen` to catalog all parts and PLC/internal address bindings.
                3. Summarize HMI model, PLC drivers, screen topology, address map, alarm coverage, and any Error Check findings.
                """;
            }),

        new("diagnose_and_fix_error_check",
            "Run GP-Pro EX native Error Check on a project, explain each diagnostic code, and propose/apply concrete fixes.",
            new[] { new McpPromptArg("project_path", "Absolute path to the .prx or .prxe file", true) },
            args =>
            {
                string path = args.GetValueOrDefault("project_path", "");
                return $"""
                Run `gppro_error_check` on `{path}`. For every reported Error or Warning, inspect the affected screen via `gppro_inspect_screen`, explain the root cause, and fix it cleanly until `gppro_error_check` returns 0 Errors and 0 Warnings.
                """;
            })
    };
}
