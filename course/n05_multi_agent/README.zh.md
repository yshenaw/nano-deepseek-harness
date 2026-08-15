# n05：同一进程，不同世界 -- Scoped Context 与 Subagent

[English](README.md) | [中文](README.zh.md)

[课程首页](../../README-zh.md) · [n04](../n04_long_running/README.zh.md) ← n05 → [n06](../n06_runtime_extension/README.zh.md)

> **“Subagent 是一种 Capability，不是主 Loop 中的特殊递归分支。”**
>
> **Harness 层**：作用域组合、Preset 与委派。

---

## 本课目标

一个进程需要同时承载不同 Agent：

- Researcher 只能读文件；
- Worker 可以读、写和运行 Shell；
- 两者共享同一个 Model Provider 与工作区；
- 各自拥有独立 Prompt、Tool registry、Session 和 Loop；
- Parent 通过普通 `delegate` Tool 发起委派。

![作用域 Agent 委派](images/scoped-agents.zh.svg)

这些能力由 [`profile-agents.json`](../../profile-agents.json) 显式启用。

---

## 问题：为什么不能只给 Loop 增加递归？

一种直接做法是：

```python
if tool_name == "delegate":
    run_agent_loop_again(...)
```

但这会让主 Loop 知道 Subagent 的创建、Preset、历史和传输方式。未来改成本地进程、远程 Provider 或不同模型时，都要修改 Loop。

Nano 把委派建模为普通 Tool：

```text
Parent Model
  -> delegate(preset, task)
     -> Subagents Provider
        -> Child Context
           -> Child AgentLoop
```

Parent Loop 只知道 Tool Call 和 Tool Result。

---

## 1. Child Context：继承与覆盖

`parent.child()` 创建一个独立 Context。`require(name)` 的解析顺序是：

```text
child local service
    ↓ missing
parent service
    ↓ missing
parent's parent ...
```

因此 Child 可以继承昂贵或共享的 Provider：

```text
model
workspace
shell
```

同时在本地覆盖 Agent 世界：

```text
session
prompt
tools
agent loop
```

Child 关闭后，本地注册全部撤销，Parent Service 不受影响。

---

## 2. Preset 在行动前完成组合

[`agents.py`](../../agents.py) 定义两个最小 Preset：

| Preset | Prompt | Tool |
|---|---|---|
| `researcher` | 调查并返回证据，不编辑 | `read_file` |
| `worker` | 完成编码任务并验证 | `read_file`、`write_file`、`bash` |

Preset 不是模型运行时的模式开关。它在 Child Agent 行动前决定挂载哪些插件，因此模型从第一步开始就只看到属于自己的 Prompt 和 Tool schema。

---

## 3. Session 必须隔离

每个 Preset 使用独立 JSONL：

```text
.nano/subagents/researcher.jsonl
.nano/subagents/worker.jsonl
```

Parent 和 Child 不能共享同一个 Session，否则会产生三个问题：

- Child 的 Tool Call 混入 Parent 对话；
- 模型输入投影无法区分作用域；
- 恢复时无法知道哪个 Agent 拥有哪些工具。

共享 Model Provider 不等于共享对话世界。

---

## 4. Event 与 Policy 的继承

Child Context 的 event/waterfall 会先执行本地 Listener，再沿 Parent 链执行继承 Listener。

在 Nano 中，Parent policy 因而可以作为中央观察与 Guard 层。Child 不重复挂载第二套同样的 Policy，避免一个 Tool Call 被重复审计。

如果产品需要真正不同的权限边界，应把策略设计为作用域注册表，而不是依赖这个教学级继承模型。

---

## 5. Subagent 生命周期

`Subagents` 缓存已创建的 Preset Context，使同一个 Researcher 可以继续自己的历史。Parent Context 关闭时：

1. 逆序关闭所有 Child；
2. Child 撤销 Tool、Prompt、Session 和 Loop；
3. 清空 Child 表；
4. Parent 再继续卸载共享 Provider。

这保持了“依赖者先于 Provider 关闭”的同一生命周期规则。

---

## 代码地图

| 位置 | 责任 |
|---|---|
| [`runtime.py`](../../runtime.py) `Context.child/require` | Service 继承与局部覆盖 |
| [`runtime.py`](../../runtime.py) `_listeners` | Listener 的作用域链 |
| [`agents.py`](../../agents.py) `PRESETS` | Agent 世界定义 |
| [`agents.py`](../../agents.py) `Subagents.context` | 组合 Child 插件树 |
| [`agents.py`](../../agents.py) `Subagents.run` | Provider 无关的委派入口 |
| [`agents.py`](../../agents.py) `mount_subagents` | 注册普通 `delegate` Tool |

---

## 运行

查看多 Agent Profile：

```bash
.venv/bin/python index.py \
  --profile profile-agents.json \
  --dump-plugins
```

真实 GPT-5.4 E2E：

```bash
AZURE_OPENAI_DEPLOYMENT=gpt-5.4 \
  .venv/bin/python tests/e2e_azure.py agents
```

测试创建一个证据文件，并要求：

```text
Parent: delegate(researcher, task)
Child:  read_file(evidence.txt)
Parent: 返回 Child 找到的 marker
```

它还断言 Parent 与 Child Session 是不同对象。

---

## 建议实验

1. 让 Researcher 尝试写文件，确认它看不到 `write_file` schema。
2. 连续委派 Researcher 两次，观察其 Session 如何延续。
3. 同时创建 Researcher 和 Worker，比较 Prompt 与 Tool registry。
4. 在 Child 中局部提供同名 Service，确认 Parent 不被覆盖。
5. 关闭 Child 后再次解析 Service，确认回落到 Parent Provider。
6. 把 `delegate` Provider 替换成远程实现，保持 Parent Loop 不变。

---

## 验收标准

完成本课后，你应该能解释：

- Child Context 如何同时做到继承与隔离；
- Preset 为什么是行动前的组合，而不是运行中模式；
- 为什么 Subagent Session 必须独立；
- 为什么委派应该表现为普通 Tool；
- 为什么 Parent 关闭必须先关闭所有 Child。
