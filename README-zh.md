# Nano DeepSeek Harness -- 1000 行核心，2000 行扩展

[English](README.md) | [中文](README-zh.md)

![Nano DeepSeek Harness：从 0 到 0.1](Nano_DeepSeek_Harness.jpg)

## 主体性来自模型，Harness 提供行动环境

一个 Agent 产品可以拆成两个部分：

```text
Agent 产品 = 训练后的模型 + 运行 Harness
```

模型负责理解、推理和决策；Harness 负责模型能看到什么、能调用什么、事实如何保存、插件何时启动与停止，以及多个 Agent 如何拥有不同的运行环境。

Nano DeepSeek Harness 用一套很小的 Python 实现讲清 DeepSeek Harness 最重要的主张：

> **Loop 不是内核。Loop 也是一个插件。**

模型适配器、Session、Prompt、工具注册表、策略、工作区、Agent Loop、Skill、后台任务、Subagent 与动态扩展都通过同一个 `Plugin` 协议进入 `Context`。

---

## 两条代码边界

![1000 行核心与 2000 行扩展](assets/core-extended.zh.svg)

项目刻意维护两条物理源码行数预算：

- **1000 行以内的核心**：一个可运行、可组合、可重放的单 Agent；
- **2000 行以内的完整运行时**：加入长任务、多 Agent 与显式启用的动态扩展。

测试、文档、Profile、Prompt 与示例 Skill 不计入源码预算。预算是上限，不是要求把代码填满的目标。

---

## 六课学习路径

![六课学习路径](assets/learning-path.zh.svg)

| 课程 | 核心问题 | 最终得到什么 |
|---|---|---|
| [n01 一切皆插件](course/n01_plugin_runtime/README.zh.md) | 真正的运行时内核是什么？ | Context、Plugin、Fiber、effect、Service、事件与 waterfall |
| [n02 Loop 也是插件](course/n02_agent_spine/README.zh.md) | 一个可用 Agent 如何由插件组装出来？ | Model、Workspace、Tools、Policy、Session 与 Agent Loop |
| [n03 凡模型可见，皆可重建](course/n03_replayable_core/README.zh.md) | 如何证明模型实际看到了什么？ | Prompt contribution、JSONL、request header 与结构化工具结果 |
| [n04 Agent 必须能长期工作](course/n04_long_running/README.zh.md) | 知识、上下文和慢任务如何不阻塞 Loop？ | Skill、Compaction 与 Background Job |
| [n05 同一进程，不同世界](course/n05_multi_agent/README.zh.md) | 多个 Agent 如何拥有不同工具和历史？ | Child Context、Preset 与普通 Tool 形式的委派 |
| [n06 扩展运行时，而不是模型](course/n06_runtime_extension/README.zh.md) | 进程如何受控地获得新行为？ | Inspect、Define、Run、Stop、不可变版本与 Rollback |

前三课组成完整核心，后三课是渐进扩展。课程解释同一套累计实现，不复制六份代码快照，因此修复会同时进入最终产品与课程。

---

## 核心模式

```python
ctx = Context()
await ctx.mount(Plugin(name="hello", apply=hello))


def hello(ctx, config):
    ctx.provide("greeter", Greeter())
    ctx.on("greeted", observe)
    ctx.effect(close_connection)
```

这段表面会逐步长成：

```text
Context
  + 可逆 effect 与依赖激活
  + Provider 无关的 Model / Tool Service
  + 可重建的事件 Session
  + 有序 Prompt contribution
  + 长上下文与后台 Job
  + 作用域 Agent 与 Subagent
  + 受控的运行时 Package
```

---

## 安装

需要 Python 3.11+、Azure CLI 和一个可用的 Azure OpenAI 部署。仓库不保存真实资源地址或部署名称，运行前通过环境变量提供：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
az login

export AZURE_OPENAI_ENDPOINT='https://<resource>.openai.azure.com/'
export AZURE_OPENAI_DEPLOYMENT='gpt-5.4'
```

---

## 运行

默认 Profile 只启用 1000 行核心：

```bash
nano-deepseek-harness --workdir /path/to/project \
  "检查这个项目并总结它的结构"
```

按需选择扩展：

```bash
nano-deepseek-harness --profile profile-extended.json  # Skill、压缩、Job
nano-deepseek-harness --profile profile-agents.json    # 再加入 Subagent
nano-deepseek-harness --profile profile-dynamic.json   # 再加入动态 Package
```

`profile-dynamic.json` 会在 Harness 进程中执行 Package 源码。AST 与编译检查只能发现格式错误，**不是安全沙箱**。

---

## 验证

本地确定性测试不调用模型：

```bash
.venv/bin/python -m pytest -q
```

核心真实模型 smoke：

```bash
AZURE_OPENAI_DEPLOYMENT=gpt-5.4 \
  .venv/bin/python tests/smoke_azure.py
```

逐层端到端验证：

```bash
AZURE_OPENAI_DEPLOYMENT=gpt-5.4 \
  .venv/bin/python tests/e2e_azure.py \
  extended compaction agents dynamic
```

这些测试使用临时工作区，分别验证 Skill 与 Job、可重放压缩、作用域委派，以及动态 Package 的版本、回滚和停止。

---

## 项目结构

```text
runtime.py          插件内核与作用域 Context
plugins.py          单 Agent 核心能力
extensions.py       Skill、Compaction、Background Job
agents.py           Preset、Child Context、Subagent
dynamic.py          动态 Package 生命周期
index.py            Profile 组合与 CLI
profile.json        1000 行核心组合
profile-*.json      渐进扩展组合
course/             六课中英文课程
assets/             中英文课程总览图
skills/             示例 Skill
tests/              本地测试与真实 Azure E2E
```

---

## 安全边界

这是教学实现，不是生产替代品。Shell 使用当前用户权限；动态 Package 在当前 Python 进程中执行；简短的 deny-list 不是完整权限系统。只在可信、可丢弃的工作区运行，并通过环境变量提供云资源配置。

**模型提供决策，Harness 提供可组合、可观察、可撤销的行动世界。**
