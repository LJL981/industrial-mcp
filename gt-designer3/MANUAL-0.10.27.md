# GT Designer3 MCP 0.10.27 按页读取冷开属性

本版沿用[数值输入确认](MANUAL-0.10.26.md)。按 GOT3000 手册 5.4、5.5、29.6 和 30.5，区分对象表能提供的字段与须在属性表另行核对的字段。新实现只适用于 GOT3000 的 `page_creation` 建页路径。双页字符串与 REAL 输入混排的原厂冷开已通过。含叠加位置的基本页在本版遍历受阻，见[后续修复](MANUAL-0.10.28.md)。

## 查看读取计划

先查 `gt_status` 的 `build_capabilities["3000"].engineering.cold_readback`。值为 `per_page_properties` 表示当前版本提供按页核对路径。仍须检查实际机型、参数、`native_limits`、`offline_only`、`isolation_suspension` 和 `native_session_ready`。

用现有 `gt_build(plan=..., dry_run=true)` 即可。未增加写参数或独立执行入口。下例只展示返回值的一部分。

```json
{
  "engineering": {
    "cold_readback": {
      "scope": "cold_property_reads",
      "pages": [
        {
          "screen": "B-2",
          "objects": 12,
          "targets": [{"item": 3, "stage": "cold_text"}, {"item": 9, "stage": "cold_input"}]
        }
      ],
      "targets": 2,
      "grouped": true,
      "native_verified": false,
      "dispatch": false
    }
  }
}
```

* `item` 从 1 开始，标明页内清单序号。只列需要额外回读的属性。全部对象及各状态仍须包含在两阶段完整对象表中。
* `cold_text` 核对显式字符代码、位数、地址、字族等。声明直接 Unicode 显示时另核对偏置、字节顺序和汉字圈。
* `cold_input` 仅适用于已支持的 `permit_and_notify` 数值输入。核对地址、格式、小数位、字族、许可及结束通知。完整业务应答等未适配参数仍由原预检阻断。不能依靠这份读取计划确认其已实现。
* `grouped` 表示至少一页有多个额外属性目标。它不解除执行限制，没有新建、复制或原厂通过的含义。

## 执行与复核

同页有多个目标时，新代码将该工程的补充回读按页合并。只读遍历使用隔离桌面的副本画布。按完整保存前表校验对象身份，以实际选择矩形定位，不假定顺序。每次只前进一步，遇到位置不明、选中项重复、页号或标题变化、属性不符、等待超时或隔离异常即停止。不会自动退回逐个重试或前台操作。

成功时 `property_pass` 逐页记录 `screen`、实际读取次序 `items` 和遍历步数 `tabs`。合并耗时在 `steps.properties_verified`，单位为秒。单项路径沿用原计时字段。离线复核会验证日志的页、成员和步数，旧版无该日志的回执仍按原证据核对。

`character_codes` 和 `input_settings` 继续按清单顺序返回。每项都须与保存前结果严格相同。整表比对、全画面数据检查和隔离记录各自保留。遍历日志不代表运行时信号、通信或 PLC 保存成功。
