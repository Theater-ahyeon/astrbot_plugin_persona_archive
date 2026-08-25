---
name: persona-archive
description: 维护和使用“人物生境档案”。当用户发来关于其分析对象（默认“她”）的原始信息（聊天记录、朋友圈、QQ空间、关注的博主动态、对象的回复等）需要存证；或询问对象的画像、性格、当前状态、该怎样回复；或要求设置/更换分析对象、查看时间线、定时推送状态小结时，使用本技能。
---

# 人物生境档案

用本机 SQLite 证据库维护一个真实人物的认知档案。所有确定性数据操作都通过本技能目录下的脚本完成：

```text
python "<this-skill-directory>/scripts/archive.py" <子命令> ...
```

## 数据位置

- 证据库：AstrBot 数据目录 `persona_archive/evidence.db`
- 当前分析对象：`persona_archive/target.json`

## 工作流

### 1. 设置分析对象

用户说“以后把 X 当作分析对象 / 对象是 X / 分析 X”时，运行：

```text
python "<this-skill-directory>/scripts/archive.py" set-target X
```

然后简短确认一句即可。之后“她 / 对象”都指 X。

### 2. 存证（用户发来原始信息时）

用户发来的是关于对象的**原始信息**（聊天记录、朋友圈文案、说说、转发、博主动态、对象的回复等）时，先存证，不要评论：

```text
python "<this-skill-directory>/scripts/archive.py" remember "<原文>" "<来源>"
```

来源从内容判断：朋友圈 / QQ空间 / 聊天 / 反馈 / 博主 / 其他。存完只简短确认“已记 #id”，不要把证据原文整段回显。

### 3. 画像 / 状态（“她是什么样的人 / 她最近怎么样”）

先取数据：

```text
python "<this-skill-directory>/scripts/archive.py" claims
python "<this-skill-directory>/scripts/archive.py" evidence --limit 100
```

然后按四层归纳：基础信息 / 生活结构 / 人物性情 / 场景表达。

- 只写证据支持、跨场景长期成立的；不知道的留白，不脑补。
- 倾向写“往往、容易、更愿意”，只有真正的边界才写“永远、绝不会”。
- 尽量引用证据编号（如 #3、#12）。

用自然语言讲给用户，不要输出术语表格。

### 4. 情境分析（“她刚说…我该怎么回 / 帮我分析”）

先取数据：

```text
python "<this-skill-directory>/scripts/archive.py" evidence --limit 50
python "<this-skill-directory>/scripts/archive.py" claims
```

然后输出：

- 【多假设推断】2-4 个当前心理假设，每个带概率、依据（引用证据编号）、如何验证。
- 【候选回复】2-4 条，每条带理由和风险。

明确提醒：推断不是真相，决策权在用户。用户回复对象之后把对象的反应发来时，回到第 2 步用“反馈”来源存证。

### 5. 定时小结（“每天 / 定时给我发她的状态”）

用 AstrBot 的 future_task 安排定时任务；任务内容：运行 evidence 脚本归纳她近期状态，再用 send_message_to_user 发给用户。

## 红线

- 只在与主人的私聊中执行；不要在其他群聊或无关对话中读取、泄露档案内容。
- 证据只在需要时读取必要片段，不在无关场景复述全文。
- 分析真实第三方涉及隐私，不对外共享、不用于伤害性用途。
