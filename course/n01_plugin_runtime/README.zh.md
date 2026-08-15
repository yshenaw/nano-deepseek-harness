# n01：一切皆插件 -- 构建最小组合运行时

[English](README.md) | [中文](README.zh.md)

[课程首页](../../README-zh.md) · n01 → [n02](../n02_agent_spine/README.zh.md)

> **“Loop 不是内核，组合协议才是。”**
>
> **Harness 层**：生命周期与组合。

---

## 本课目标

这一课不构建 Agent。我们先构建一个足够小、却能承载后续所有能力的运行时：

- `Plugin` 描述一项贡献；
- `Fiber` 表示一次已挂载实例；
- `Context` 持有 Service、Listener 和 Fiber；
- effect 让每项注册都能撤销；
-依赖关系决定何时激活，而不是 Profile 顺序；
- event 广播事实，waterfall 包裹一次可决断的操作。

![插件生命周期与依赖激活](images/plugin-lifecycle.zh.svg)

---

## 问题：为什么不能直接从 Agent Loop 开始？

直接写 Loop 很容易：

```python
while True:
    reply = model.complete(messages, tools)
    if reply.tool_calls:
        execute(reply.tool_calls)
```

但这样会创造一个享有特权的中心。模型、工具、Session、权限和压缩都被 Loop 拥有；每增加一种能力，就要修改 Loop 或再发明一套注册机制。

Nano 从更低一层开始：

```text
最小能行动的 Agent：一个 Loop + 一个工具
最小可组合的运行时：一个 Context + 一个 Plugin
```

这里还没有模型，但已经确定了以后每种能力如何进入和离开应用。

---

## 1. Plugin 描述贡献

[`runtime.py`](../../runtime.py) 中的 `Plugin` 只包含四件事：

```python
@dataclass(frozen=True)
class Plugin:
    name: str
    apply: Apply
    requires: tuple[str, ...] = ()
    config: dict[str, Any] = field(default_factory=dict)
```

- `name` 是组合身份；
- `apply` 在激活时贡献行为；
- `requires` 声明稳定的 Service 依赖；
- `config` 属于这个插件实例。

插件不导入全局应用对象。它接收 `Context`，因此测试和不同 Profile 可以选择不同 Provider。

---

## 2. Fiber 持有运行时状态

一次挂载会创建一个 `Fiber`：

```text
PENDING -> ACTIVE -> DISPOSED
             |
             +-- effects
             +-- provided services
```

`PENDING` 很重要。Profile 可以故意把 Consumer 写在 Provider 前面；只要依赖尚未满足，Consumer 就等待，而不是因配置顺序不同而得到另一种产品。

当 Provider 出现后，`Context._activate_ready()` 再激活所有满足依赖的 Fiber。

---

## 3. 注册必须可撤销

Service、Listener、Prompt section 和 Tool 最终都通过 effect 归属某个 Fiber：

```python
ctx.provide("clock", Clock())
ctx.on("tick", observe)
ctx.effect(close_connection)
```

Context 通过 `ContextVar` 记住当前正在加载的 Fiber。卸载时，它按相反顺序执行 disposer：

```text
注册：连接 -> Service -> Listener
卸载：Listener -> Service -> 连接
```

这不是清理风格问题，而是局部重组的前提。若注册无法撤销，插件就只是启动脚本。

---

## 4. Service 与 Provider 分离

Consumer 只声明：

```python
Plugin("consumer", apply_consumer, requires=("clock",))
```

它不依赖 `LocalClockPlugin` 或 `RemoteClockPlugin`。Profile 决定谁提供 `clock`，Consumer 只通过 `ctx.require("clock")` 使用接口。

关闭 Context 时，依赖者先卸载，Provider 后卸载，避免 Consumer 清理过程中访问已经消失的 Service。

---

## 5. Event 与 Waterfall

普通 event 广播一个已经发生的事实：

```python
await ctx.emit("tools/result", call, result)
```

waterfall 则允许 Listener 包裹操作：

```python
await ctx.waterfall("tools/execute", call, default=execute)
```

Listener 可以：

- 调用 `next()`，把控制权交给下一层；
- 直接返回，短路后续执行。

权限策略因此可以包裹工具，而工具实现不必知道策略存在。

---

## 代码地图

| 位置 | 责任 |
|---|---|
| [`runtime.py`](../../runtime.py) `Plugin` | 声明贡献与依赖 |
| [`runtime.py`](../../runtime.py) `Fiber` | 保存状态、effect 与 Service 所有权 |
| [`runtime.py`](../../runtime.py) `Context.mount` | 创建 Fiber 并驱动依赖激活 |
| [`runtime.py`](../../runtime.py) `provide/effect/on` | 把注册归属当前 Fiber |
| [`runtime.py`](../../runtime.py) `emit/waterfall` | 广播事实与组合中间件 |
| [`runtime.py`](../../runtime.py) `close/unmount` | 逆序卸载整棵树或单个 Fiber |

---

## 运行

本课完全本地执行：

```bash
.venv/bin/python -m pytest -q \
  tests/test_runtime.py::test_dependencies_activate_out_of_order_and_effects_reverse
```

检查默认组合的激活状态，不调用模型：

```bash
.venv/bin/python index.py --dump-plugins
```

---

## 建议实验

1. 把 Provider 放到 Consumer 前面，确认行为不变。
2. 删除 Provider，确认 Consumer 保持 `PENDING`，组合阶段响亮失败。
3. 注册三个 effect，确认卸载顺序严格相反。
4. 写两个 waterfall Listener，让第一层直接返回，确认第二层和默认处理器都不执行。
5. 尝试卸载仍有活动依赖者的 Provider，确认 `unmount()` 拒绝操作。

---

## 验收标准

完成本课后，你应该能解释：

- Plugin 与 Fiber 为什么不是同一个概念；
- effect 为什么必须归属一个 Fiber；
- 为什么依赖图而不是 Profile 顺序决定激活；
- event 与 waterfall 的控制流差异；
- 为什么 Loop 可以在以后作为普通插件进入，而无需扩大内核。

下一课将用这套唯一机制组装一个真实可行动的 Agent。
