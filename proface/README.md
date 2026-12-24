# Pro-face GP-Pro EX Zero-GUI Headless MCP Server

A production-grade, **100% Zero-GUI Headless** Model Context Protocol (MCP) Server for **Pro-face GP-Pro EX** (`.prx` / `.prxe`) industrial HMI engineering.

Built with strict **BYOI (Bring Your Own Installation)**: zero proprietary Pro-face / Schneider Electric binaries are bundled. At runtime, the isolated `.NET Framework 4.8` x86 worker dynamically binds your locally installed GP-Pro EX V4.09+ engine inside a headless `AppDomain` (`MainWindowHandle == 0`, zero visible windows, zero modal popups).

---

## Key Capabilities

- **100% Headless & Native Fidelity**: Uses GP-Pro EX's own document model, `STDPARTS.PDX` official shape library, native multi-driver address parser, native `ao4` Error Check compiler, and official `Designer.Frame.exe --convert` round-trip verifier.
- **Live Local Hardware & Protocol Catalogs**:
  - **231 Pro-face HMI Models** (`HmiInfo.xml`): GP3000, GP4000 (`GP-4501T`, `GP-4601T`), SP5000 (`SP-5510W`, `SP-5600T`), ST6000 (`ST-6500T`), STM6000, ET6000, LT4000M, WinGP, IPC.
  - **132 PLC Drivers** (`PlcInfo.xml`): Mitsubishi (`MIT_SLMP`, `MIT_QETH`, `MITFXETH`), Siemens (`SIES7TCP`, `SIE_TIAE`), Modbus (`MOD_GRE`, `MOD_TCPM`, `MOD_GRS`), OMRON (`OMR_ETIP`, `OMR_FINE`), Rockwell (`ROC_ETIP`), Schneider, Inovance (`SIT_MODT`, `SIT_MODS`), and built-in `#INTERNAL` (`LS` / `USR`).
- **22 MCP Tools + 3 MCP Resources + 3 MCP Prompts**:
  - Project lifecycle (`gppro_create_project`, `gppro_inspect_project`, `gppro_convert_project`, `gppro_configure_system`) for both `.prx` and `.prxe` formats.
  - Full screen authoring (`Base`, `Window`, `Header`, `Footer`, `Keyboard`): `gppro_upsert_screen`, `gppro_delete_screen`, `gppro_inspect_screen`.
  - **19 Native Part Types** (`gppro_add_parts`, `gppro_update_part`, `gppro_delete_parts`): `rectangle`, `circle`, `line`, `text`, `bit_switch` (with optional lamp feedback, interlock & security level), `word_switch`, `screen_switch`, `special_switch`, `bit_lamp`, `word_lamp`, `numeric_display` / `numeric_float` (with Allow Input, min/max bounds & popup keypad), `text_display`, `datetime_display`, `bar_graph`, `historical_trend`, `alarm_display`, `text_alarm`, `window_call`, plus `raw_attributes` escape hatch.
  - Common industrial data: Symbol Variables (`gppro_upsert_symbols`, `gppro_delete_symbols`, `gppro_export_symbols_csv`), Alarm Blocks 1–8 (`gppro_upsert_alarms`), Multi-Language Text Tables (`gppro_upsert_text_table`), Data Sampling Groups 1–64 (`gppro_configure_sampling`).
  - Native Error Check (`gppro_error_check`) & Flagship One-Shot Declarative Builder (`gppro_build_project`).
- **Zero Lock Leaks**: Automatically releases GP-Pro EX's internal `auh` file streams and cross-process named `Mutex`es after every command, so generated `.prx` files can be opened immediately in GP-Pro EX GUI.

---

## Architecture

```
MCP Client (Claude / Antigravity / Cursor / CLI)
      │  JSON-RPC 2.0 over stdio (UTF-8)
      ▼
proface-gpproex-mcp.exe  (.NET 8, Zero NuGet dependencies)
      │  Base64-framed stdin/stdout IPC (persistent worker)
      ▼
worker/ProfaceGppro.Worker.exe  (.NET Framework 4.8 x86, useLegacyV2RuntimeActivationPolicy=true)
      │  Isolated child AppDomain -> dynamically loads local GPPROEX_DIR (BYOI)
      ▼
Local GP-Pro EX V4.09+ Native Engine (HmiInfo.xml, PlcInfo.xml, STDPARTS.PDX, ao4 ErrorCheck)
```

---

## Prerequisites & Build

- **OS**: Windows 10/11 (x64)
- **SDK**: [.NET 8 SDK](https://dotnet.microsoft.com/download/dotnet/8.0) + .NET Framework 4.8 Developer Pack (Windows built-in runtime)
- **Local Software (BYOI)**: Pro-face GP-Pro EX V4.09+ installed locally (auto-discovered via `GPPROEX_DIR` env var, Windows Registry, or `C:\..G:\Pro-face\GP-Pro_EX_*`).

```powershell
# Build Release (automatically compiles and bundles ProfaceGppro.Worker into worker/)
dotnet build src\ProfaceGppro.McpServer\ProfaceGppro.McpServer.csproj -c Release

# Run full automated xUnit test suite (MCP protocol + E2E .prx/.prxe + Flagship demo)
dotnet test tests\ProfaceGppro.Tests\ProfaceGppro.Tests.csproj -c Release
```

---

## Usage

### 1. MCP Server Registration

```json
{
  "mcpServers": {
    "proface-gpproex": {
      "command": "C:/path/to/proface-gpproex-mcp/src/ProfaceGppro.McpServer/bin/Release/net8.0/proface-gpproex-mcp.exe",
      "args": []
    }
  }
}
```

Optionally set `env: { "GPPROEX_DIR": "C:\\Program Files (x86)\\Pro-face\\GP-Pro_EX_409" }` if GP-Pro EX is installed in a non-standard location.

### 2. Direct CLI Mode

```powershell
$mcp = ".\src\ProfaceGppro.McpServer\bin\Release\net8.0\proface-gpproex-mcp.exe"

# Health check & live catalog counts
& $mcp cli gppro_doctor

# Build the flagship 5-screen, 104-part industrial HMI project in one shot
# (relative paths in JSON blueprints resolve against your current working directory)
& $mcp cli gppro_build_project "@examples/build_smart_water_plant.json"
```

### 3. Agent Skills Included

- **Engineering Skill**: [`skills/proface-gpproex/SKILL.md`](skills/proface-gpproex/SKILL.md) — ready-to-use authoring workflow, address rules, alarm/sampling parameter guide, and mandatory verification gate for AI coding agents.
- **Re-runnable Verification Skill**: [`.agents/skills/verify-proface-gpproex-mcp/SKILL.md`](.agents/skills/verify-proface-gpproex-mcp/SKILL.md) — scripted launch, doctor, drive, evidence capture, and cleanup SOP so any downstream agent can independently prove a checkout works on its own machine.

---

## Flagship Industrial Example (`examples/`)

- Blueprint: [`examples/build_smart_water_plant.json`](examples/build_smart_water_plant.json)
- Generated Project: [`examples/smart_water_plant_gp4601t.prx`](examples/smart_water_plant_gp4601t.prx)
  - **HMI**: `GP-4601T` (800×600 SVGA) | **PLC**: Mitsubishi iQ-R/iQ-F SLMP Ethernet (`MIT_SLMP`, TCP)
  - **Screens**: 4 Base Screens (`01_工艺总览`, `02_参数与配方设定`, `03_历史趋势曲线`, `04_报警中心`) + 1 Confirmation Window (`W01_系统复位确认`)
  - **Parts & Data**: 104 native parts, 14 PLC-bound Symbol Variables, 8 Bit Alarms (Block 1, ON-trigger, levels 1/2), Sampling Group 1 (5 continuous words, 120 occurrences, 1s constant cycle, SRAM backup), 6 bilingual Text Table entries
  - **Verification**: `0 Errors, 0 Warnings` in native `ao4` Error Check, `ExitCode=0` in `Designer.Frame.exe --convert`, visually verified in GP-Pro EX V4.09 GUI and offline `F12` simulator.

---

## License

MIT License — see [`LICENSE`](LICENSE). Pro-face and GP-Pro EX are trademarks of Schneider Electric Japan Holdings Ltd. / Digital Electronics Corporation. This project is an independent open-source interoperability wrapper and contains no proprietary vendor code.
