# n06：扩展运行时，而不是模型 -- 动态 Package 生命周期

[English](README.md) | [中文](README.zh.md)

[课程首页](../../README-zh.md) · [n05](../n05_multi_agent/README.zh.md) ← n06

> **“模型可以编写进程内插件，但这不是训练、进化或安全沙箱。”**
>
> **Harness 层**：检查、不可变定义、运行、停止、版本与回滚。

---

## 本课目标

最后一课让模型通过 Tool 定义新的进程内 Package：

- `runtime_inspect`：先观察当前组合；
- `package_define`：验证并追加不可变版本，但不执行；
- `package_run`：把选中版本挂载为 Fiber；
- `package_stop`：卸载运行资源，保留定义；
- `package_rollback`：重新运行前一个不可变版本。

![动态 Package 状态机](images/dynamic-lifecycle.zh.svg)

只有 [`profile-dynamic.json`](../../profile-dynamic.json) 启用这些工具。核心和普通扩展 Profile 都不会执行模型生成代码。

---

## 先划清边界

动态 Package 能改变的是当前 Harness 进程中的行为：

```text
新增 Tool
新增 Listener
新增 Service
挂载或卸载 Fiber
```

它不能：

- 更新模型权重；
- 计算梯度或训练 checkpoint；
- 自动把实验代码提升为正式源码；
- 把 Python 进程变成安全沙箱。

准确名称是**受控运行时扩展**，不是模型自进化。

---

## 1. Inspect：编写前先观察

`runtime_inspect` 返回：

```text
可见 Services
当前 Tools
已挂载 Fibers 与状态
动态 Packages、版本数、current、running
```

动态代码不应猜测 Host API。先检查可以减少重复工具名、错误 Service 依赖和对当前状态的误判。

---

## 2. Define：定义与运行必须分离

`package_define(name, source)` 只做：

1. 验证 Package 名称；
2. 使用 `ast.parse` 检查 Python；
3. 确认顶层存在 `apply(ctx, config)`；
4. 编译但不执行；
5. 计算源码摘要；
6. 追加不可变 `Version`。

返回值明确写着 `not running`。

这条边界非常重要：模型描述一种能力，不等于 Host 已同意执行它。生产系统可以在 Define 与 Run 之间加入人工审查、签名或外部沙箱。

---

## 3. Run：Package 成为普通 Fiber

运行时才执行编译后的源码，取出 `apply`，构造：

```python
Plugin(
    name="dynamic:<package>@<version>",
    apply=namespace["apply"],
    requires=("tools",),
)
```

之后仍通过 `Context.mount()` 激活。动态 Tool 使用相同的 registry 和 effect，因此停止 Fiber 时会自动消失。

动态能力没有第二套生命周期。

---

## 4. Stop：停止行为，不删除定义

`package_stop` 调用 `Context.unmount(fiber)`：

```text
ACTIVE Fiber
  -> reverse owned effects
  -> remove dynamic Tool/Listener/Service
  -> DISPOSED
```

Package 的版本列表与 current 指针仍然保留。停止是运行时资源操作，不是历史删除操作。

---

## 5. Version 与 Rollback

每次 Define 都追加：

```text
demo@1
 demo@2
 demo@3
```

旧源码不被覆盖。`package_run` 默认选择最新版本；`package_rollback` 运行 `current - 1`。

升级流程是事务式的最小实现：

1. 记住旧 running 版本；
2. 停止旧 Fiber；
3. 尝试挂载目标版本；
4. 若挂载失败，重新运行旧版本；
5. 继续抛出原始失败。

因此失败升级不会让已经工作的能力永久消失。

---

## 6. 为什么它不是安全边界？

AST 与 `compile()` 只能发现语法和入口错误。`exec()` 仍发生在 Harness Python 进程内。动态源码可以使用进程中暴露给它的对象，并共享当前用户权限。

教学实现没有：

- OS 级隔离；
- 文件系统 capability sandbox；
- CPU、内存和网络配额；
- 源码签名与审批；
- 独立进程故障边界。

因此只能在可信、可丢弃的环境中启用动态 Profile。

---

## 代码地图

| 位置 | 责任 |
|---|---|
| [`dynamic.py`](../../dynamic.py) `Version/Package` | 不可变版本与指针 |
| [`dynamic.py`](../../dynamic.py) `inspect` | 运行时可见性 |
| [`dynamic.py`](../../dynamic.py) `define` | 验证、摘要与追加版本 |
| [`dynamic.py`](../../dynamic.py) `run` | 执行并挂载动态 Fiber |
| [`dynamic.py`](../../dynamic.py) `stop/rollback` | 资源停止与版本切换 |
| [`runtime.py`](../../runtime.py) `unmount` | 拒绝活动依赖者并撤销 effect |

---

## 运行

先只检查组合：

```bash
.venv/bin/python index.py \
  --profile profile-dynamic.json \
  --dump-plugins
```

真实 GPT-5.4 E2E：

```bash
AZURE_OPENAI_DEPLOYMENT=gpt-5.4 \
  .venv/bin/python tests/e2e_azure.py dynamic
```

测试要求模型完成完整序列：

```text
define v1 -> run -> call dynamic tool
define v2 -> run -> call dynamic tool
rollback  -> call v1 behavior
stop      -> dynamic tool disappears
```

---

## 建议实验

1. Define 一个语法错误版本，确认没有 Package 运行。
2. Define 后检查 Tool registry，确认新 Tool 尚未出现。
3. Run 后调用动态 Tool，再 Stop，确认 Tool 被 effect 清理。
4. 让新版本在 `apply` 中抛错，确认旧版本自动恢复。
5. 尝试卸载仍有依赖者的动态 Service Provider，确认 Context 拒绝。
6. 为 Define 与 Run 之间增加人工批准标志，保持 Package 格式不变。

---

## 验收标准

完成本课后，你应该能清楚区分：

- 定义与执行；
- current 版本与 running 版本；
- 停止运行资源与删除历史定义；
- 版本追加与源码覆盖；
- 运行时扩展与模型训练；
- 输入验证与真正的安全沙箱。

到这里，Nano DeepSeek Harness 用同一套插件模型走完了从最小 Context 到动态运行时扩展的完整路径。
