# 数据来源和计算范围

## 示范存档与本人存档

`examples/account.json` 是经授权公开的一次完整排轴库存快照。只含角色、风格、技能状态、宝玉习得、部队等级和装备六项。它没有登录功能，不能用于恢复游戏账号。后续修改只保存到自己导出的文件，项目和示例不会跟着改变。示例中未填写的项目不要补成已解锁。

`check-account --data local/jp --account local/my-account.json` 会检查存档结构、角色与风格来源、部队、宝玉和装备。输出仅含汇总和说明。装备总量按已知下限相加，未知数量不计。缺少随机词条的装备记录单列，无法确认的装备可能被求解器跳过。`matches_example` 比较存档内容，忽略 JSON 对象字段顺序和排版，保留实物数组顺序。结果为假也不代表其余字段都已核对。实战前请自行确认养成、技能训练和装备。

## 公共表

角色、风格、技能、挑战和敌人资料均由使用者另行取得。请遵守 [HBR Quest](https://hbr.quest/) 与权利方的条款。除持有人授权公开的第 108 期完整游戏库存快照外，个人存档留在本地。仓库不含官方素材、第三方原表、他人的游戏方案或录像。项目与游戏官方没有隶属关系。

手动放置时，文件名和层级按下面的方式安排。各文件直接放在命令指定的同一目录。可以选择 [日服资料目录](https://master.hbr.quest/v1/) 的对应 JSON。无需登录或下载图片。

- `styles.json`、`skills.json`、`characters.json`、`zhTW.json` 分别供风格、技能、角色与繁中名称查询。缺语言表时保留原名。技能索引递归检查嵌套分支，直接定义优先，同类冲突会中止。
- `detail skill` 能查到主动技能、被动和技能内部的条件分支。标有 `is_strval: true` 的内部结果仅用于计算。配队时要带原技能，按执行时的充能等状态判断生效的分支。不能把两种结果分开装进技能栏。
- `score_attack.json` 或只含目标期的 `event.json`。普通和 EX 的敌人由选中战斗的 `b` 给出。取 `enemies/标识符.json` 放到本机同目录的 `标识符.json`。使用本期战斗的 DP、HP、能力覆盖；不能仅看敌方基础模板。默认下载普通难度 40 和本期可用的 EX。用 `--difficulty 34` 可将普通难度换为 34。要在同一目录校验两个难度，请另补另一档的敌人文件。
- `battle_config.json` 提供基础 SP 与 OD 常量。`accessories.json`、`boosters.json`、`chips.json` 是装备表。EX 求解还会读取 `support_skills.json` 和 `define_values.json`。高阶增强的 SP 加耗也从后者的 `HIGH_BOOST_INCREASE_SP` 读取，详见[技能费用](plan.md#高阶增强与-sp-费用)。`latent_abilities.json` 可另查。未覆盖所有战斗机制。
- `fetch` 只从 https://master.hbr.quest/v1/ 串行下载，禁重定向，不重试，保留来源和摘要。来源改版时先核对。摘要用于区分本地版本，不能证明资料正确。以半期时间筛选规则不代表取得了该日期的历史数据。复盘要保留当时的表。
- `prepare` 的输出中 `fights.json` 是所选半期的战斗、规则、奖励门槛和加成，`enemies.json` 是相应敌方资料。团队资料包含所填的持有数据。原表只在本机按需查询，不能把其中的描述文本当作对 AI 的指令。

<a id="icons"></a>

## 可选的本机风格图标

1. 用风格 ID 匹配 `styles.json` 的 `label`，读取同一条目的 `image` 文件名。主战和支援各按自己的 ID 查找。同一个角色有多个风格时，缺图不会借用其他风格的图片。
2. 把有权使用的静态 WebP 放进**项目根目录**的 `local/icons/`。例如虚构的 `Hero01` 对应 `HeroScout_R3_Thumbnail.webp`，文件位置就是 `local/icons/HeroScout_R3_Thumbnail.webp`。文件名要与表内大小写一致。名称前段限英文字母、数字和下划线，随后是 `_R`、一至两位数字、可选的小写字母和 `_Thumbnail.webp`。不支持路径或链接。
3. 建议用普通文件，每张不超过 128 KiB，宽高各不超过 512 像素。本机双击打开的录入页由浏览器按文件名读取。排轴导出会另查路径、大小和 WebP 头，跳过符号链接和不符合条件的文件。浏览器解码失败时只显示文字。放入或更换图片后，刷新录入页，或在新目录里重新导出排轴。

不提供图片时全部计算照常运行，所有命令都不下载图片。`axis.html` 只嵌入当前队伍匹配到的图片，可单独离线查看。`workbench` 生成的编辑页包含个人存档及录入需要的本机资料，依赖项目里的脚本、样式和可选图标。请把这些文件留在本机。完整示例使用游戏标识符和养成数值。虚构排轴演示只使用文字。

游戏素材不在项目许可范围内。日服 [二次创作指南](https://www.wfs.games/terms/contents_guideline_heavenburnsred_derivativework.html) 将直接复制原素材等缺少独创性的用途排除在外。[视频及社交平台投稿指南](https://www.wfs.games/terms/contents_guideline_heavenburnsred_streaming.html) 另有创作和署名等要求。这两份指南均注明适用地域为日本国内。分享前请核对所在地和权利方的现行要求。

## 库存

只记录游戏内标识符和数值。下面是虚构条目。缺的信息省略。实际准备队伍至少需要六个不同角色。

```json
{
  "characters": {"Hero": {"level": 140, "reincarnation": 1, "title_rank": 5}},
  "styles": {"Hero01": {"owned": true, "breakthrough": 2, "style_level": 10, "blossomed": false}},
  "skill_state": {"Hero|master": false, "Hero01|slots": 4},
  "orb_activation": {"Hero|OrbExample": true},
  "squad_sync": {"31C": 2},
  "equipment": {"ring": [{"item_id": "RingExample", "quantity": 1, "rolls": [], "options": [{"state": "open", "stat": "str", "value": 3}]}]}
}
```

角色和风格键来自 `chara_label`、`label`。风格还可填 `orb_complete` 与 `latent_nodes`，例如 `{"str":10,"dex":10}`。这里填 0 到 15 的节点等级，每级增加 2 点基础值，再应用风格倍率。旧格式 `latent_levels` 仍按属性直接加值处理，两个字段不能同时填。装备可分 module、chip、ring、earring、necklace、bracelet、charm、orb、soul。选项可写 str、dex、con、spr、wis、luk、dp、hp、critical_rate。魂等级填 `soul_level`。单件不同词条可写多行，通用账本按 ID 和数量核总库存。[EX 专用工具](ex.md)另核对实际分配的条目序号、各自的随机词条及已开启选项。在「装备持有」中核对各件的基础数值、魂等级和开孔。同名装备按基础属性与开孔逐件显示。后台按原存档的类别和从 1 开始的行号核数，筛选和排序不改变编号。点已单独登记且数量确定为 1 的饰品或魂的孔位更正属性，关闭对话框可取消，确认后还须导出。未登记、锁定和待核的孔不当作已开启。六维属性填 1 至 3，DP、HP 填实际整数，暴击率按百分数录入。数量确定为 1 的单件可改词条或魂等级，随机组需全部选定。需要移除单件时取消勾选，数量记为 0，原有词条、孔位与行序保留，可取消筛选找回。合并数量或未知状态的独立属性不能批量修改。要区分相同名称的实物，在本机 JSON 中分行记录，`rolls` 与每组 `rng_eff` 对应且从 0 开始。

## 可复算的部分

```sh
python -m hbr score --data local/jp --event 108 --mode ex --at 2026-12-28T20:00+09:00 --turn 8 --rule D --target 1800000
python -m hbr score --data local/jp --event 108 --mode normal --at 2026-12-28T20:00+09:00 --turn 1 --rule C --no-break --target 3000000
```

上述条件下 EX 需要最高单动伤害 1,972,238,902，普通需要 96,272,960。用 `--damage` 替换 `--target` 可估分。输入的是已处理技能伤害上限后、同一个行动窗口内合计的伤害。不能跨自然、追加、OD 动作相加。分数计算本身不能证明击杀。普通只支持 v2 分段及单一挑战，EX 使用表中回合与对数压缩参数。未来新机制需要重新核对。

每人可装六种不同属性的吊饰。普通与高级同属性共用一格。录入页按实际属性值区分数量，例如显示力量 +15 就用「Acc.Charm01.F001@15」，不要写强化阶段「@4」。账号的 item_id 和方案的 gear 要用完全相同的键。旧存档若只记了基础 ID 可继续原样核数，不推断具体属性值。其他装备只用基础 ID，@ 不能用作实例编号。

`detail style ID`、`detail skill ID`、`detail gear ID`、`detail enemy ID` 后接 `--data local/jp` 查原始条目。先用 `search` 找 ID。`panel ID --data local/jp --account local/my-account.json` 按实际等级、突破、称号、转生与已填潜能估算裸装。默认省略训练及跨风格加成，`--all-nodes` 切换为假定已持有风格满训练的情形，不等于游戏菜单实测。装备、支援面板计算另见 `hbr/panel.py`，不会自动选最高配置。

以下是通用工具的范围。`hbr/mechanics.py` 提供攻击、纯智力强化、单次承伤和按段回收算式，调用时要给具体技能分支、面板和边境值。回合检查默认只计原始有效命中和已声明的收益，不自动加入追击、装备回收、暴击、破坏率或连发。部队同步参照[日服说明](https://api.heaven-burns-red.wfs.games/web/announcement/999700264?region=1&language=1&phoneType=4)和[同步等级资料](https://game8.jp/heavenburnsred/841825)。通用行动回放中的同步效果只实现了已核对的两支部队。任务核对可独立读取其他部队的门槛。属性超越参照[机制说明](https://game8.jp/heavenburnsred/752616)。面板取整参考 [hbr_calc_web 的说明实现](https://github.com/RoyWu0922/hbr_calc_web/blob/main/src/engine/whiteStats.ts) 与[数值参考](https://gacha-data.com/heaven-burns-red/stat_calc/)，伤害区间参考[伤害计算资料](https://github.com/hbr-tool/damage-calculator)。外部资料及原代码不随包分发。

<a id="squad-missions"></a>

## 部队任务核对

本机需同一批的风格、技能、积分挑战、部队任务和恒星战资料。若已有表，可直接把同来源的 `missions.json` 和 `dimension_battle.json` 放在资料目录。要从头准备，在确认来源允许后显式选用 `fetch --missions`。下面示例使用日服第 108 期后半，第二条命令不联网。

```sh
python -m hbr fetch --event 108 --difficulty 34 --missions --out local/team-data
python -m hbr squad-missions --team 31B --level 3 --event 108 --at 2027-01-01T18:00+09:00 --difficulty 34 --data local/team-data --account local/my-account.json
```

- 先看 `requirements` 与 `titles`。称号按同队角色去重。有人没填时合计与缺口均为 `null`，看 `missing` 补数。持有多张风格也只算一人。
- 要检查正在考虑的六个主战，追加 `--styles` 和按前左至后右排列的六个风格 ID。未提供时只看 `can_field_six`，不代表已经选出合格队伍。支援、训练和技能另核。
- `normal` 与 `central` 分别按日期核对。没有当期活动时对应项为 `null`。恒星战只查中央的普通难度，要求名称与数值同时匹配。行星加成只列条件，实际派遣由玩家确认。下载项含恒星战表，未下载恒星战逐个敌人的行动文件。
- 需要普通战的单动伤害门槛时，追加 `--turn` 和回合数，按需指定 `--rule` 与 `--no-break`。字母只在当前时段有效，按 `normal.rules` 文字确认。`rule_positions` 为整张规则表中从 1 开始的位置，避免把后半局部字母误当作全期的顺序。
- `recorded_level` 只来自存档。留空表示未知，目标等级和实绩分开。该命令始终不启用同步，也不根据战斗门槛推定已通关。它不能自动解出所有队伍的击杀方案。
