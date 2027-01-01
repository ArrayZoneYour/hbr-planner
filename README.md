# HBR Planner

用自己持有的风格和饰品，给《绯染天空》日服积分挑战排一条能照着操作的行动轴。你出目标，AI 提案，本机程序逐行算账，你再拿游戏里的读数核对。

**源码公开，采用[自定义许可](LICENSE)。** 许可不授予 Anthropic 及其受控实体，任何人都不得将本项目代码、修改稿或片段交给 Claude 或 Anthropic 服务，包括通过第三方模型路由、IDE 和代理。使用前请先核对自己的 AI 工具设置。这份许可基于 MIT 条款，附有额外限制，不属于标准 MIT 或 OSI 开源许可。

遇到问题时，先保留出错的存档和输出。可以把下面这句话发给自己的 AI，也可以[直接填 GitHub 问题模板](https://github.com/ArrayZoneYour/hbr-planner/issues/new?template=problem.md)。

> 请按 [反馈说明](docs/feedback.md) 确认这次实际用的项目、资料和存档，给 `python -m hbr feedback --out local/report` 补上这次实际用的参数。只在本机生成 `issue.md` 给我检查，不换存档、不重跑、不上传。

**已经在用？** 建议每周检查一次项目更新，开始新一期前再看一眼。[怎样保留存档更新](#update) · [让 AI 帮我检查](docs/ask.md#update)

<a id="start"></a>

## 第一次用，先让 AI 问你用哪份存档

在 GitHub 点 **Code → Download ZIP**，解压。用能读本机目录的 AI 工具打开项目，把这句话发给它。

> 请先读 AGENTS.md。我要排日服第 108 期后半 EX，目标 180 万。先问我想用示例试排、打开网页改成自己的存档，还是从空白开始。有现成存档就用我指定的那份。帮我准备资料和本机页面，排完给我六站位表，逐动写清楚技能、目标和 OD 时机，再用工具复算。

[完整示例](examples/account.json) 是持有人同意公开的第 108 期排轴存档。含 61 名角色、367 个持有风格和 535 件装备，保留未持有、未知属性和各件的开孔记录。[示例目录](examples/) 说明了各文件的用途及一处待核实的戒指孔位。

只想先看页面，可以直接双击 `index.html`。要手动操作或让 AI 生成可编辑的副本，使用 Python 3.10 以上，无需安装第三方库。以下命令在项目根目录运行，Windows 可将 `python` 换为 `py -3`。

### 准备资料

已有相应日服表就直接使用。缺表时先核对[来源与条款](docs/data.md)，有权获取后可以自行放入 `local/jp` 或执行一次下载。只有 `fetch` 会联网，不会上传存档。

```sh
python -m hbr fetch --event 108 --out local/jp
```

### 选一个起点

| 你想做什么 | AI 可以怎么做 |
| --- | --- |
| 先试排 | 直接运行下方的示例命令，不必登记角色。 |
| 在示例上修改 | `python -m hbr workbench --starter --data local/jp --out local/roster.html` |
| 从空白开始 | `python -m hbr workbench --blank --data local/jp --out local/blank.html` |
| 继续已有存档 | `python -m hbr workbench --account local/my-account.json --data local/jp --out local/edit.html` |

打开生成的网页，点角色名核对养成、开花、潜能和已学宝玉，勾选实际持有的风格和技能来源。按属性区分同名装备，改词条、魂等级和开孔。再核对「部队与提问」里的已解锁等级。**修改示例时，没有改过的项仍沿用示例数值。** 如果差距很大，建议从空白开始。

点「导出账号」，将下载的新文件另存为 `local/my-account.json`。保存前关页会丢失修改。下面的命令会核对存档和资料标识，汇总持有，并提示是否仍与示例相同。请确认后再排自己的轴。

```sh
python -m hbr check-account --data local/jp --account local/my-account.json
```

### 用完整示例试排一次

```sh
python -m hbr solve-ex --data local/jp --account examples/account.json --event 108 --at 2027-01-01T14:00+09:00 --target 1800000 --out local/sample
python -m hbr verify-ex local/sample/proposal.json --data local/jp --account examples/account.json --event 108 --at 2027-01-01T14:00+09:00 --target 1800000 --out local/sample-check
```

打开 `local/sample-check/axis.html`。先看「配队与技能」，再按站位逐行动核对。模拟分只适用于所选库存、资料和训练条件。换自己的存档时，用自己的 `--account` 和全新输出目录。只有第一条命令生成了动作提案时才运行第二条，并让它读取同一份存档和新提案。换表、换半期或改过持有后都要重新求解。用旧提案混搭新资料会被拒绝。

<a id="update"></a>

## 已经在用，什么时候更新

| 变化 | 要做的事 |
| --- | --- |
| 每周一次、新一期开打前，或看到修复公告 | 比对[主线最近的提交](https://github.com/ArrayZoneYour/hbr-planner/commits/main/)。更新项目后，重新打开新目录里的网页或 AI 工作区。 |
| 换期、新增风格、技能调整，或进入后半发现场次与规则不符 | 核对[日服资料](docs/data.md)。需要刷新时让 AI 先说明来源，经你同意后取到新目录。更新项目不会同步游戏资料。 |
| 抽卡、突破、开孔、换饰品或部队升级 | 在持有页打开自己的存档，改完导出新文件。个人持有只靠你记录，示例不会跟游戏同步。 |

**先保存。** 网页里有未导出的改动先导出。把 `local/`、另存的账号文件和自备图标备份到项目外。复盘旧轴或反馈问题时，保留当时的项目、资料、存档和原始输出。

- **下载 ZIP 的玩家**从[仓库首页](https://github.com/ArrayZoneYour/hbr-planner)重新下载，解压到新文件夹。把个人存档和需要的本机资料、图标复制过去，保留原目录。记下下载时的主线提交，方便下次比较。
- **用 Git 的玩家**在仓库根目录运行 `git status -sb` 和 `git remote -v`。先用 `git rev-parse HEAD` 记下旧版本。确认在跟踪官方仓库的 `main`、工作区干净且无需保留旧目录时，运行 `git pull --ff-only`，再查看新提交。需要保留复盘现场，或有本地改动、分支分叉、来源不明时，保留原目录，改用新目录解压 ZIP。

例如重新准备第 108 期的原表和个人存档时，在新项目根目录运行下面两步。把期数、资料目录和存档路径换成自己实际使用的值。已有可用资料就跳过第一步。需要部队任务和恒星战时，在第一步加 `--missions`。

```sh
python -m hbr fetch --event 108 --out local/jp-108-new
python -m hbr check-account --data local/jp-108-new --account local/my-account.json
```

确认持有数量和未知项后，用同一份新资料与存档重新排轴、复算，输出到新目录。即使复制了整个 `local/`，旧的 HTML 也只保留生成时的内容。继续编辑持有信息时，请用新版项目、要用的资料和自己的存档重新生成持有页，另起文件名。程序不会在后台检查版本、下载资料或改写存档。

## 想继续冲分

先用自己的存档[选队](docs/ex.md#other-teams)。例如第 108 期后半 EX，雷、光、暗都能打弱点。程序会查看实际持有和可用技能，分别尝试同属性风格和自由配队。可以混编，也可以不用属性超越。

```sh
python -m hbr solve-ex --teams-only --data local/jp --account local/my-account.json --event 108 --at 2027-01-01T14:00+09:00 --rule D --target 1800000 --out local/choices
```

打开 `local/choices/teams.txt` 看队伍。让 AI 读同目录的 `candidates.json`，按实际库存比较技能来源、回合与所需伤害，排好后用 [check](docs/plan.md) 查逐动资源。

去掉 `--teams-only` 并换新输出目录，就会尝试模拟整场 EX。想按自己的库存[另排一队](docs/ex.md#general)，可加 `--strategy general`。例如 `--element Thunder` 试雷队，`--mixed` 试混编。没有相应超越角色时也能尝试。原有的动作提案仍可复算。

只有拿到 `proposal.json` 时才运行 `verify-ex`。未击杀的轴只供复盘，击杀后还要检查各档分数是否过线。没有找到可复算的轴时，保留初选队伍继续研究。

想比较两套库存或继续冲分，给 `solve-ex` 加 `--optimize`，保持目标分、挑战和时间一致。它用同一组规则比较各方案的最低模拟分，耗时会增加。详见[如何对比两份库存](docs/ex.md#optimize)。

## 想先完成部队任务

还没解锁同步时，用 [部队任务核对](docs/data.md#squad-missions) 读取所选日期的积分、恒星战和称号要求。可指定六个位置，检查是否持有、是否同队、是否有重复角色。未填的称号会单列，计算不会借用目标等级的同步收益。

## 没有日服资料也能看的六人演示

双击 `examples/preview.html`。表格默认前左、前中、前右、后左、后中、后右。点回合名看 SP 和 OD，点「按角色」追踪同一个人。

点「配队与技能」按第一动的位置配装。宽屏上每列一人，从主战、支援向下看技能和装备，同一行比较全队的同一部位。点头像或名字看单人配装，左右方向键换人，点「全队对照」返回。小屏直接点前后排的六个位置换人。缺少头像也可用姓名选人。

这份演示使用 `examples/demo-account.json`。演示中的人物和招式均为虚构。铃音只有 8 SP，两个技能要 6 和 7。先开 OD1 补 5，第一招之后刚好剩 7。把开场 SP 改成 7，第二行动就会报错。这个例子演示为什么要把追加单列。

也可以在本机运行演示。

```sh
python -m hbr demo --out local/demo
python -m hbr compare local/demo/ledger.json examples/observations.json
```

打开 `local/demo/axis.html`。第二个命令将示例录像读数与账本对照，返回第 2 行角色 b 选招前预计 7 SP、实际 6 SP。每次输出要用新目录，保留旧稿便于复盘。

## 按自己的库存准备其他任务

### 手动从浏览器开始

双击根目录的 `index.html`，可选择 `examples/account.json` 作为起点，或导入自己已有的存档，也可以直接从空白登记。由于本地浏览器需要你主动选择文件，接着请一次选中 `local/jp` 中的 JSON。至少需要 `styles.json`，繁中名称需要 `zhTW.json`，完整装备需要 `accessories.json`、`boosters.json` 和 `chips.json`。如果 AI 已生成编辑页，就可以直接打开，不用重复选文件。

### 风格图标可选

不放图也可以登记、求解和验算。如果有权使用相应缩略图，按 [本机映射规则](docs/data.md#icons) 将同名 WebP 放入项目的 `local/icons/`。每个风格单独对应一张图，可以只放常用的。录入页、行动轴和配队页会显示已有图片。工具不下载图片，缺图时保留文字。生成的个人排轴包含用到的缩略图，离线打开一个 HTML 就能看。请勿把私人文件发到公开仓库。

### 准备普通与 EX 的资料

```sh
python -m hbr prepare --data local/jp --account local/my-account.json --event 108 --at 2026-12-28T20:00+09:00 --out local/108
```

示例日期固定在日服第 108 期前半。换一期时连日期、时区和输出目录一起改。切换半期时重新生成资料。先检查 `local/108` 的内容，确认你允许 AI 看到哪些资料。它含个人持有信息，请勿发到公开 Issue。建议让可读取本机文件的 AI 在本目录操作。网页对话可先给它目录中的问题、规则和少数候选，再按需要补资料。无需把整个项目、游戏截图或登录信息传给模型。

> 帮我按我现在的角色和装备，排一下《绯染天空》日服第 108 期普通和 EX 的轴。普通先打到 300 万解锁 EX，EX 拿齐单次奖励，能冲 200 万更好。大概两小时后用，按前后排站位写清楚每一步。

为了让提案可以直接复算，再补一句。

> 先读 local/108 和 docs/plan.md。按 examples/plan.json 的格式写普通和 EX 两份方案，去掉 demo，用真实游戏 ID。把你的假设写进文件。从第一条失败的检查开始修，保留初稿。最后给我六站位页面，列出还得进游戏验证的地方。

[一套可复制的对话](docs/ask.md) · [方案字段与时序](docs/plan.md)

#### 在页面标明排轴模型

在 `check`、`solve-ex` 或 `verify-ex` 命令末尾加上 `--model "示例模型" --model-version "1.2"`，把示例替换成这次实际排轴的模型名与版本。浏览器标签、行动总览、配队与技能、分数线共用同一署名。只知道模型名就只传 `--model`，页面会写「版本未确认」。都不填则省略署名。

署名由使用者或提案工具声明，只写进 HTML。工具不探测聊天记录，不从应用版本猜测模型，也不验证身份。复算时请再次传入原提案者的署名，避免把验算者当作排轴者。

### 核对，再实战

如果走上面的 EX 专用求解，请用 [verify-ex](docs/ex.md)。以下是通用资源检查。假设 AI 把 EX 方案放在 `local/ex.json`。

```sh
python -m hbr check local/ex.json --data local/jp --account local/my-account.json --out local/ex-01
```

成功后打开 `local/ex-01/axis.html`，看配队、技能和选招顺序。账本在 `ledger.json`。在第一次和实战不一致的地方记一笔，用 `compare` 对照。若 `check` 退出码为 2，先检查错误行，无须继续试打。

## 能算到哪里

| 问题 | 目前能核对的内容 |
| --- | --- |
| 选哪些人 | 持有、突破、角色去重、六席筛选与偏好加权。搜索器精确处理这些约束，偏好值不代表实战强度。 |
| 技能能否带上 | 同角色来源与专属限制、技能格、宝玉激活或装备、已登记大师、使用上限及部分追加来源。未记录的实际训练仍需核实。 |
| 能否出手 | 选招前 SP 和 EP、全 SP 技、上限、追加与 OD 次序、有效段数、同步和部分异常。敌方动作与触发效果需要据实输入。 |
| 要打多少伤害 | 普通 v2 与支持的 EX 按最高单动伤害估分、反求门槛。程序不能凭阵容保证击杀、承伤或最终分数。 |
| 还能做什么 | 查询技能原表、估算裸装面板、核对装备、单项伤害和增益函数。复杂效果和概率需要按关卡另建模型。 |

这是人工与 AI 合作的规划工具。不会替你控制游戏，不内置模型，也未提供适用于所有关卡的全自动全局最优求解。公式、资料来源、限制和更多命令见 [数据与计算](docs/data.md)。

本地测试用 `python -m unittest discover -s tests`。除上述已授权的固定示例外，公开贡献只用合成样本。不要提交个人存档、游戏资产、录像、密码或 AI 对话。
