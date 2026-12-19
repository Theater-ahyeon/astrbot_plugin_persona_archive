# 人物生境档案（astrbot_plugin_persona_archive）

AstrBot 插件：**证据优先**的个人认知档案。把关于某个真实的人的原始证据（聊天、朋友圈、QQ空间、关注的博主等）以可追溯、可证伪的方式存在本机，再生成四层人物生境画像（基础信息 / 生活结构 / 人物性情 / 场景表达），并在需要时给出带不确定度的心理推断与候选回复。

> 隐私红线：本仓库只有代码，不含任何人的数据。数据存使用者本机 SQLite。分析真实第三方属于敏感数据处理，请先取得知情同意、做到最小必要、可删除、目的限定。

<!-- theater-ahyeon-readme-refresh: 2026-12-19 -->

## At a glance

AstrBot plugin: evidence-first personal persona archive

| | |
| --- | --- |
| Primary technology | Project repository |
| Default branch | `main` |
| Local start | `See the sections below for the project-specific entry point.` |

### Repository map

```text
main.py
metadata.yaml
persona_archive/
README.md
skills/
sync_core.py
tests/
```

### Documentation

Continue with the detailed sections in this README.

---
## 特性

- **免命令**：内置 `persona-archive` 技能，自然语言即可使用（“她刚说累，我该怎么回？”）。
- 证据与结论分离：每条画像结论必须引用证据编号，无引用不入库（防 AI 脑补）。
- 四层人物生境画像 + 情境推理（多假设 + 候选回复）+ 反馈闭环。
- 默认拒绝非主人账号，数据本机存储。

## 快速开始（3 步）

1. 在 AstrBot 插件市场搜索「人物生境档案」安装，启用并重载。
2. 私聊机器人发送 `/pa设主人`（斜杠可省略）绑定唯一主人。
3. 开始自然对话，无需记命令：

| 你说 | 会发生 |
|---|---|
| 「以后把张元英当分析对象」 | 记住分析对象 |
| 「她今天朋友圈说加班到很晚」（直接发原始信息） | 自动存证 |
| 「她刚说最近好累，我该怎么回？」 | 多假设推断 + 候选回复 |
| 「她是什么样的人？」 | 四层人物生境画像 |
| 「每天给我发她的状态小结」 | 定时任务 + 主动推送 |

## 让效果更好的配置

- 关闭其它记忆/主动类插件（如 livingmemory、self_learning、proactive_chat），避免上下文污染。
- 主 agent 使用较强推理模型，温度建议 0.3–0.6。
- （可选）在人格设定追加一句：当用户发来关于其分析对象的信息或询问怎么回复时，使用 persona-archive 技能。

## 兜底命令（可以不用）

| 命令 | 作用 |
|---|---|
| `pa设主人` | 绑定唯一主人（私聊） |
| `pa设对象 名字` | 设置分析对象 |
| `pa记 内容` | 手动存证（来源=聊天） |
| `pa反馈 内容` | 记一条反馈证据 |
| `pa时间线` | 查看最近 20 条证据 |
| `pa画像` | 生成四层画像 |
| `pa分析 情境` | 分析当前情境 |
| `pa确认 id` / `pa驳回 id` | 确认 / 驳回画像结论 |

## 数据与隐私

- 证据与结论：AstrBot 数据目录 `persona_archive/evidence.db`
- 分析对象名：`persona_archive/target.json`；主人 id：`persona_archive/owners.json`
- 生成画像/分析时，只有必要证据片段会发给 AstrBot 已配置的 LLM。

## 开发

```bash
python -m unittest discover -s tests -v
python sync_core.py ../persona-archive/persona_archive
```

## 目录结构

- `main.py`：命令入口（兜底）
- `persona_archive/`：核心（证据库 + 画像/分析引擎）
- `skills/persona-archive/`：自然语言技能（SKILL.md + archive.py 脚本）
