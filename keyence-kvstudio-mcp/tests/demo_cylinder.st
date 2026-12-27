(* ==============================================================================
 * 示例文件 : demo_cylinder.st
 * 用途     : 演示通过 kvstudio-mcp (--cli import-st 或 kvs_generate_and_import)
 *            将纯 ST 结构体、功能块与主程序自动编译为 IEC 61131-10 XML 并导入 KV STUDIO
 * ============================================================================== *)

TYPE ST_CylDemoCmd :
STRUCT
    bWorkCmd  : BOOL; (* 伸出/工作位指令 *)
    bHomeCmd  : BOOL; (* 缩回/原位指令 *)
    bReset    : BOOL; (* 报警复位指令 *)
END_STRUCT;
END_TYPE

FUNCTION_BLOCK FB_CylDemo
VAR_INPUT
    i_stCmd        : ST_CylDemoCmd; (* 气缸控制指令结构体 *)
    i_bHomeSensor  : BOOL;          (* 原位磁簧开关 *)
    i_bWorkSensor  : BOOL;          (* 动位磁簧开关 *)
    i_tTimeout     : TIME := T#3s;  (* 动作超时时间 *)
END_VAR
VAR_OUTPUT
    o_bHomeValve   : BOOL;          (* 原位电磁阀输出 *)
    o_bWorkValve   : BOOL;          (* 动位电磁阀输出 *)
    o_bAtHome      : BOOL;          (* 原位到位状态 *)
    o_bAtWork      : BOOL;          (* 动位到位状态 *)
    o_bAlarmTmo    : BOOL;          (* 动作超时报警锁存 *)
END_VAR
VAR
    fbTonWorkTmo   : TON;           (* 动位超时定时器 *)
    fbTonHomeTmo   : TON;           (* 原位超时定时器 *)
END_VAR

(* 报警复位 *)
IF i_stCmd.bReset THEN
    o_bAlarmTmo := FALSE;
END_IF;

(* 互斥驱动双电磁阀 *)
IF i_stCmd.bWorkCmd AND (NOT i_stCmd.bHomeCmd) AND (NOT o_bAlarmTmo) THEN
    o_bWorkValve := TRUE;
    o_bHomeValve := FALSE;
ELSIF i_stCmd.bHomeCmd AND (NOT i_stCmd.bWorkCmd) AND (NOT o_bAlarmTmo) THEN
    o_bWorkValve := FALSE;
    o_bHomeValve := TRUE;
END_IF;

(* 到位状态判断 *)
o_bAtWork := o_bWorkValve AND i_bWorkSensor;
o_bAtHome := o_bHomeValve AND i_bHomeSensor;

(* 超时报警监测 *)
fbTonWorkTmo(IN := o_bWorkValve AND (NOT i_bWorkSensor), PT := i_tTimeout);
fbTonHomeTmo(IN := o_bHomeValve AND (NOT i_bHomeSensor), PT := i_tTimeout);
IF fbTonWorkTmo.Q OR fbTonHomeTmo.Q THEN
    o_bAlarmTmo := TRUE;
END_IF;
END_FUNCTION_BLOCK

PROGRAM PRG_CylDemo
VAR
    fbCyl1    : FB_CylDemo;    (* 1号演示气缸实例 *)
    stCmd1    : ST_CylDemoCmd; (* 1号演示气缸指令 *)
    bAtHome1  : BOOL;          (* 原位到位反馈 *)
    bAtWork1  : BOOL;          (* 动位到位反馈 *)
    bAlarm1   : BOOL;          (* 超时报警反馈 *)
END_VAR

(* ST 调用 FB 时输出参数必须使用 => *)
fbCyl1(
    i_stCmd       := stCmd1,
    i_bHomeSensor := TRUE,
    i_bWorkSensor := FALSE,
    i_tTimeout    := T#3s,
    o_bAtHome     => bAtHome1,
    o_bAtWork     => bAtWork1,
    o_bAlarmTmo   => bAlarm1
);
END_PROGRAM
