# 和自己的 AI 一起排轴

先确认工具使用的模型符合 [LICENSE](../LICENSE)。不把代码发给 Claude 或 Anthropic 的服务。下面用日服第 108 期复盘，游戏的其他期数请换日期和目标。

## 我会怎样问

> 帮我按我现在的角色和装备，排一下《绯染天空》日服第 108 期普通和 EX 的轴。普通先打到 300 万解锁 EX，EX 拿齐单次奖励，能冲 200 万更好。大概两小时后用，按前后排站位写清楚每一步。

这句话默认 AI 已经拿到当前版本的角色、饰品、敌方和技能资料。第一次用时，接着给它这一段。

> 先看 README、docs/plan.md 和 local/108 下的资料。先说清楚采用的半期、解锁分数、最高单次奖励和可选规则。角色只选我已确认持有的风格，缺的技能、训练和装备要列出来。不要从网上抄成队答案。
>
> 普通与 EX 分开。先选队，说明每个人解决哪一个问题。再按六个站位逐行动列出技能、目标、选招前 SP 和行动后 OD。被麻痹、混乱、封技或不能换排的回合要说清楚谁接招。告诉我用哪套策略、哪一段插 OD、最后一击前最低要有多少血和多少破坏率。
>
> 参考 examples/plan.json，删掉 demo 字段。把真实行动写在 local/normal.json 和 local/ex.json。不得为了通过验证修改我的库存或游戏数据。检查普通和 EX 的技能、资源与分数线。只修改方案，每次校验输出新目录。交付 HTML 站位表，并把手算、猜测和录像证实的内容分开。

## 数据太多时

让能访问本地目录的工具先做筛选。给网页模型的资料可以缩小到当期挑战、敌人和少量候选。确认服务条款与自己愿意分享的内容，再提供必要的数值。不要发游戏登录凭据。

```sh
python -m hbr search 31C --data local/jp --account local/account.json
python -m hbr teams examples/team.json --data local/jp --account local/account.json
python -m hbr event --data local/jp --event 108 --mode ex --at 2026-12-28T20:00+09:00
```

`examples/team.json` 只是尝试按职业找六个不同角色的模板。实战可以先把六个位置设为 `{}` 再逐项加约束。每格可以指定 `roles`、`teams`、`styles`、`tiers`、`elements`、`skills` 或 `min_lb`。同一条件列表内任选其一，技能列表要求风格自带全部指定技能，属性按主风格表中至少一项匹配。不同条件同时满足。若要考虑继承，请移除自带技能限制，再用 check 验。用 `prefer` 给具体风格 ID 整数偏好，返回最多 `limit` 支队伍。同一角色不会重复上场。找不到只说明现有筛选条件下无解。

## 试打后我会怎样反馈

> 第一次不一致出现在第 2 行，前中选招前应该有 7 SP，真机是 6。请先找出从哪一次自然回复、前排被动或回合内回复开始算错了。保留旧账，先修规则假设，再重算后面的追加和 OD。

观测格式见 [observations.json](../examples/observations.json)。`row` 从 1 开始，按操作行计数，和游戏自然回合号不同。SP 填 `before` 或 `after`，并给出方案里的角色键。OD 填 `od_ready` 或 `od_end`，不填角色，1% 写成 100。注意画面可能只显示取整值。

```sh
python -m hbr compare local/ex-01/ledger.json local/observations.json
```

差异报告只覆盖你记下的位置。为区分机制错误和装备差异，建议保留同一次战斗里此前最近一次读数相符的截图。每次只改一个有依据的假设，再看差异是否消失。
