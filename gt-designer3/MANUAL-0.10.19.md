# GT Designer3 MCP 0.10.19 固定字写入

沿用[数值输入参数](MANUAL-0.10.18.md)。字开关的 `value` 是写入目标的常数。即使参数在声明范围内，也要按 `gt_status` 的 `engineering.page_creation.reference_controls.word.verified_values` 核对具体值。参考 `gt_build` 的 `engineering.reference_controls[].writer_available` 和 `native_limits`。未通过的值不能用加减操作、触摸次数或另一地址代替。

本版本实测通过的常数为 `1`。三种控件可用仍返回 `status=partial` 和 `native_verified=false`，因为其他常数尚未验收。

只接受新建页上的显式参数。核对原厂表的监视软元件、常数、完整动作及两个状态。操作中不运行开关，不连接设备。
