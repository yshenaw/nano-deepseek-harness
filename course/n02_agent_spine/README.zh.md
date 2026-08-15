# n02：Loop 也是插件 -- 组装最小可用 Agent

[English](README.md) | [中文](README.zh.md)

[课程首页](../../README-zh.md) · [n01](../n01_plugin_runtime/README.zh.md) ← n02 → [n03](../n03_replayable_core/README.zh.md)

> **“模型是 Provider，Loop 是 Consumer；两者都不是内核。”**
>
> **Harness 层**：Agent 主干与 Profile 组合。

---

## 本课目标

在 n01 的插件运行时上，挂载一个真实编码 Agent：

- Azure 模型适配器；
- 工作区与 Shell Provider；
- Tool registry 和编码工具；
- Permission waterfall；
- Session、Prompt 与 Agent Loop；
- 声明最终产品的 `profile.json`。

![一次模型工具循环](images/agent-loop.zh.svg)

---

## 问题：最小 Agent Loop 里谁拥有谁？

常见实现让 Loop 直接创建所有对象：

```python
model = AzureModel()
tools = {"read_file": ..., "bash": ...}
session = []
```

它能运行，却无法局部替换。测试另一个模型、移除 Shell 或加入策略都需要编辑 Loop。

Nano 的 Loop 只消费稳定 Service：

```python
session = ctx.require("session")
model = ctx.require("model")
tools = ctx.require("tools")
prompt = ctx.require("prompt")
```

Profile 决定这些 Service 来自哪些插件。

---

## 1. 模型适配器只是 Provider

[`plugins.py`](../../plugins.py) 的 `AzureModel` 把 Azure Chat Completions 映射成 Provider 无关的字典：

```python
{
    "content": "...",
    "tool_calls": [
        {"id": "...", "name": "read_file", "arguments": {...}}
    ],
}
```

Loop 不读取 Azure SDK 对象，也不负责 Azure CLI Token。云认证位于 [`azure_api.py`](../../azure_api.py)，并通过环境变量选择 endpoint 和 deployment。

换 Provider 时，只需提供相同的 `complete(system, messages, tools)` 语义。

---

## 2. Tool registry 分离 Schema 与执行

`Tools.register()` 同时接收：

- 模型可见的 JSON Schema；
- Host 内部的 Python handler。

编码工具插件挂载三个能力：

```text
read_file    读取 UTF-8 文件
write_file   写入 UTF-8 文件
bash         在工作区运行命令
```

新增工具只需挂载另一个插件，无需修改 Agent Loop。

`Workspace.path()` 使用解析后的路径检查目标仍在根目录内。Shell 则运行于相同工作区。它们是教学级 Provider，不是完整沙箱。

---

## 3. Policy 包裹工具，而不污染工具

`permission_policy` 监听 `tools/execute` waterfall：

```text
Tool Call
   -> Policy Guard
      -> allowed: next()
      -> denied: ToolResult(is_error=True)
```

`read_file` 和 `bash` 不包含策略分支。工具只实现自己的能力；组合决定执行前有哪些 Guard。

---

## 4. Loop 只驱动协议

`AgentLoop.run()` 的控制流非常小：

1. 追加用户消息；
2. 渲染 Prompt 与 Tool schema；
3. 调用 Model Service；
4. 若模型返回 Tool Call，则执行并追加结果；
5. 把新的消息投影再次发送给模型；
6. 没有 Tool Call 时结束 turn。

Loop 不拥有模型客户端、工具表或 Session，因此它自己也能作为插件替换。

---

## 5. Profile 决定产品

[`profile.json`](../../profile.json) 故意把 Consumer 写在 Provider 前面：

```json
{"id": "agent-loop", "plugin": "agent-loop"}
```

Agent Loop 最先进入组合，却会保持 `PENDING`，直到 `session`、`prompt`、`tools` 和 `model` 全部存在。

这证明 Profile 是声明式组合，而不是按顺序执行的启动脚本。

---

## 代码地图

| 位置 | 责任 |
|---|---|
| [`azure_api.py`](../../azure_api.py) | Azure CLI Token Provider 与 Client 创建 |
| [`plugins.py`](../../plugins.py) `AzureModel` | Provider 适配 |
| [`plugins.py`](../../plugins.py) `Workspace/Shell` | 本地行动 Provider |
| [`plugins.py`](../../plugins.py) `Tools` | Tool schema、handler 与 waterfall 执行 |
| [`plugins.py`](../../plugins.py) `permission_policy` | 执行前 Guard |
| [`plugins.py`](../../plugins.py) `AgentLoop` | Provider 无关的模型/工具循环 |
| [`index.py`](../../index.py) | 读取 Profile 并挂载插件 |

---

## 运行

配置真实部署：

```bash
az login
export AZURE_OPENAI_ENDPOINT='https://<resource>.openai.azure.com/'
export AZURE_OPENAI_DEPLOYMENT='gpt-5.4'
```

运行 Agent：

```bash
nano-deepseek-harness --workdir /path/to/project \
  "创建 hello.txt，读回并确认内容"
```

运行真实端到端 smoke：

```bash
AZURE_OPENAI_DEPLOYMENT=gpt-5.4 \
  .venv/bin/python tests/smoke_azure.py
```

该测试要求模型真实调用 `write_file` 与 `read_file`，然后验证文件字节和 Session 事件链。

---

## 建议实验

1. 从 Profile 删除 `shell-local`，观察编码工具为何保持等待。
2. 保留 Tool registry，但删除 `tool-coding`，观察模型收到空工具集。
3. 添加一个只返回固定字符串的 Tool 插件，确认 Loop 无需修改。
4. 请求执行被 deny-list 命中的命令，观察 Guard 如何短路 handler。
5. 用另一个 Model Provider 替换 `model-azure`，保持 Loop 和 Tool 不变。

---

## 验收标准

完成本课后，你应该能回答：

- 为什么 Model 是 Provider，而不是 Agent 本身；
- 为什么 Tool schema、执行与策略属于不同责任；
- Agent Loop 为什么不应创建自己的依赖；
- Profile 顺序与依赖激活的区别；
- 一次真实 Tool Call 如何回到下一次模型请求。

下一课将解决一个更严格的问题：如何证明模型实际看到了什么，并在进程重启后重建它。
