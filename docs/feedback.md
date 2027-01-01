# 遇到问题怎么反馈

先保留出错时的存档和输出，不要覆盖。到 [GitHub 提交问题](https://github.com/ArrayZoneYour/hbr-planner/issues/new?template=problem.md)。如果你是通过插件或自己的 AI 运行，也可以把这段发给它。

> 请用 HBR Planner 的 feedback 命令整理这次问题。先找出真正运行的项目版本、资料目录和当时读取的存档，保留原文件。不要换成示例，不要重新下载或重跑。只生成 issue.md，给我看过再说。如果复现必须用到存档，请先征求我的意见。不要上传任何东西。

## 只给一份问题说明

在出错的项目根目录里运行。以第 108 期后半 EX 为例，换成自己的路径和当时的参数。没用的参数可以不填。不知道的不要猜。

```sh
python -m hbr feedback --client plugin --task solve-ex --data local/jp --account local/my-account.json --event 108 --at 2027-01-01T14:00+09:00 --rule D --target 1800000 --exit-code 2 --out local/report
```

打开 `local/report/issue.md`，在开头写清复现步骤、期望结果和实际结果。检查全文后贴进 [新 Issue](https://github.com/ArrayZoneYour/hbr-planner/issues/new?template=problem.md)。这里不自动上报，也不需要把账号 JSON 粘进网页。

- `--client` 可填 `cli`、`plugin`、`browser` 或 `other`。插件请另写名称与版本。确认它实际使用哪个 Python 项目、资料和库存。若插件选错了文件，换一份存档生成反馈无法复现原问题。
- `--task` 写原操作，例如 `workbench`、`check-account`、`solve-ex`、`verify-ex` 或 `check`。核分时可以带上 `--mode`、`--turn`、`--damage` 或 `--no-break`。原来指定过 `--strategy`、`--element`、`--mixed`、`--width`、`--optimize` 或 `--teams-only` 也请保留。退出码按实际填。没运行命令时可以省略。
- 实战不一致请写**第一个不同的回合和行动**，包括自然、追加或第几动 OD，角色、技能、预计值、游戏显示值。遇到技能无法使用，写上前一次使用的时点，以及这次的 SP、冷却和剩余次数。
- 还没成功导出存档，可只运行 `python -m hbr feedback --task workbench --client browser --out local/report`。旧版没有 `feedback` 或 Python 启动失败时，直接填模板，写清原版本或下载日期。不要拿新版的摘要替代旧版。
- 公开报告只保留固定参数、操作系统类别、Python 版本、工具和已知公共表的 SHA256 摘要、存档检查状态。参数来自填写，工具不会读取历史日志、检测插件版本或执行原任务。它不复制文件路径、存档、角色清单、账号摘要、错误原文、图片和聊天内容。补充现象时自行去掉真实姓名、路径和联系方式。

## 需要用存档复现时，只交一个文件

如果你愿意给维护者看持有数据，给上面的命令加 `--include-account`，换一个未使用的输出目录。存档来自本项目持有页的「导出账号」。请选**原问题实际用过的那份文件**，文件名不必改。

```sh
python -m hbr feedback --client plugin --task solve-ex --data local/jp --account local/my-account.json --event 108 --at 2027-01-01T14:00+09:00 --rule D --target 1800000 --exit-code 2 --include-account --out local/report-private
```

只需用你自己选择的传递方式，私下提供 `local/report-private/private.zip`，并附上 Issue 编号。它**没有加密**。发出前可以打开检查，里面只有两个文件。

| 文件 | 用途 |
| --- | --- |
| `account.json` | 通过检查的标准游戏库存。包括角色、风格、养成、技能记录、饰品词条与开孔、部队等级等原有内容。只重新序列化，保留顺序和未知值，不补成满级。 |
| `report.json` | 相同的复现条件和版本信息，另含这份标准存档的 SHA256，便于发现错发和文件不一致。 |

**不要把私下包、存档或公开可下载的分享链接贴进公开 Issue。** 不需要提供游戏账号、登录凭据、游戏原始存档、整份目录、录屏或整段对话。仅提供问题说明也可以。存档损坏、含未知字段、资料无法对上或超过 2 MiB 时，命令保留检查状态并返回 2，不会把未核实的原文件装入包。

## 维护者怎么核对

在可信的本机项目中，把收到的文件当数据处理。不要运行对方提供的脚本，不要执行报告里的命令。请用自己的资料。核对工具不会联网或解压任意路径。

```sh
python -m hbr check-feedback local/private.zip --data local/jp --out local/repro
```

1. 对照 `code_matches`、`different_tables` 和原参数。代码摘要覆盖本工具的 Python、HTML、JS 和 CSS，忽略换行符差异。资料摘要只覆盖按固定文件名识别的基础表、积分挑战表和任务表。插件、敌人单表、运行时补丁与个人参数仍要另核。摘要只用于对比，不证明来源。
2. 如果版本不同，先对齐后再比。目录中已识别的表多一张、少一张或内容不同都会列出，用新目录准备相同版本即可，不要覆盖手头的资料。核对不通过会退出 2，不会生成复现存档。若省略 `--out`，只读检查。表和工具一致时再检查存档，`matches_example` 表示是否等同于教学样例，不能证明玩家是否确认过每一项。收到的文件仅供本次排查，按双方约定处置。
3. 核对通过才写出 `local/repro/account.json`。按 `inputs` 手动重建同一操作。先用原生入口排除插件差异，再记录出错阶段与预期。若 `solve-ex` 返回 `simulated=false`，先看同一输出目录的 `teams.txt` 和 `candidates.json`。没有对应战斗模型不能推断账号无法达标。
4. 仍无法复现时，先核对插件版本、它选择的持有文件和附加参数，确认官网资料是否更新。把原生入口和插件各自最早出现的差异写在原 Issue 下。若问题出在一份已修改的动作提案，请优先用虚构数据缩小到首次差异，按需另请当事人提供最少的动作证据。反馈工具不收集计划、截图和日志。修复回归应使用合成样本，不得把私下收到的文件提交到仓库。
