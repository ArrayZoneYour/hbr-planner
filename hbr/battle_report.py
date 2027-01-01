"""Read a v2 decision trace, cross-check independent resource accounting and render."""

from .abilities import require
from .battle import Roll
from .combat import finish
from .ex_candidates import ELEMENTS
from .ex_report import skill_source
from .panel import SIX
from .render import render
from .replay import WARNINGS, replay
from .score import calculator
from .view import STAT_NAMES, equipment_view, guide


def simulate(b, moves, early=Roll(), last=Roll(), strict=True):
    require(isinstance(moves, list) and 1 <= len(moves) <= 100, "需要 1–100 动")
    s, records = b.initial(), []
    for idx, move in enumerate(moves, 1):
        try:
            rec = b.play(s, move, last if idx == len(moves) else early)
        except ValueError as err:
            raise ValueError(f"第 {idx} 动 T{s.turn} · {err}") from err
        records.append(rec)
        if s.target.hp <= 0:
            require(not strict or (idx == len(moves) and not move["enemy"]), "击杀后还有行动")
            break
    if strict:
        require(not moves[-1]["enemy"] and records[-1]["window"]["casts"], "末行需要一次实际攻击")
    run = finish(b.fight, b.rule, s.target, [r["window"] for r in records])
    run.update(dp=s.target.dp, hp=max(0, s.target.hp), dr=round(s.target.dr, 2))
    return run, records


def measure(b, moves, target, nominal):
    dx = b.cfg["random_revision"]
    low, high = 1 - dx, 1 + dx
    cases = []
    for opening, ending in ((low, low), (low, high), (1, 1), (high, low), (high, high)):
        record = dict(early=opening, last=ending)
        try:
            trial = (
                nominal
                if opening == ending == 1
                else simulate(b, moves, Roll(opening), Roll(ending), strict=False)[0]
            )
            record.update({k: v for k, v in trial.items() if k != "windows"})
            record["reached_final"] = trial["last_row"] == len(moves)
        except ValueError as exc:
            # An earlier break sometimes changes the enemy action and paralysis.
            record.update(score=0, killed=False, reached_final=False, stopped=str(exc))
        cases.append(record)
    scores = [x["score"] for x in cases]
    complete = all(x["killed"] and x["reached_final"] for x in cases)
    summary = dict(
        target=target,
        minimum=min(scores),
        maximum=max(scores),
        nominal=nominal["score"],
        passed=sum(v >= target for v in scores),
        cases=len(cases),
        all_reached=complete,
        meets_target=complete and min(scores) >= target,
        simulated=True,
        actual_score=None,
        strategy="general",
        exceed=b.exceed,
        killed=nominal["killed"],
        remaining_dp=nominal["dp"],
        remaining_hp=nominal["hp"],
        peak=nominal["peak"],
        turn=nominal["windows"][-1]["turn"],
        windows=len(moves),
        rule=b.rule,
    )
    return dict(summary=summary, nominal=nominal, scenarios=cases)


def sensitivity(b, moves):
    """Diagnostics only. Do not count them as additional target trials or percentages."""
    probes = {"without_jewels": Roll(jewels=False), "all_critical": Roll(criticals=True)}
    if any(
        p["skill_type"] == "Fragile"
        for move in moves
        for a, cmd in move["actions"].items()
        for p in b.kits[a].skills[cmd["skill"]].raw["parts"]
    ):
        probes["without_fragile"] = Roll(fragile=False)
    result = {}
    for key, scenario in probes.items():
        try:
            trial, _ = simulate(b, moves, scenario, scenario, strict=False)
            result[key] = {k: v for k, v in trial.items() if k != "windows"}
        except ValueError as exc:
            result[key] = dict(killed=False, score=0, stopped=str(exc))
    return result


def resources(c, save, b, edition, target, moves, recs):
    chosen = {a: {} for a in b.actors}
    rows, seats = [], list(b.actors)
    for move, rec in zip(moves, recs, strict=True):
        front = move["front"]
        seats = front + [a for a in seats if a not in front]
        actions = move["actions"]
        for actor, cmd in actions.items():
            key = cmd["skill"]
            chosen[actor][key] = b.kits[actor].skills[key].spec(c)
        row = dict(turn=rec["turn"], phase=move["phase"], seats=seats, actions=actions)
        if move["open"]:
            row["open"] = move["open"]
        if rec["income"]:
            row["before"] = [dict(sp=rec["income"], reason="按上次结束前排结算闪光和满级印记")]
        if rec["enemy"]:
            row["enemy"] = rec["enemy"]
        if rec["recover"]:
            row["recover"] = rec["recover"]
        rows.append(row)
    initial = b.initial()
    members = {}
    commands = set()
    for a, k in b.kits.items():
        m = members[a] = dict(
            name=c.char_name(k.member.card),
            style=k.style,
            sp=initial.sp[a],
            dp=initial.dp[a],
            skills=chosen[a],
            gear=k.gear,
            reduction=b.reduction[a],
        )
        if a in b.energy:
            m["ep"] = b.energy[a]
        commands.update(key for key in chosen[a] if k.skills[key].command)
    notes = [
        "按已登记突破、装备与养成估算，可用能力树全开。对应宝珠按满训，明确未满不加。"
        "主攻和随等级成长的强化、回复按估算等级准备。另核对技能习得、进化和可用次数。",
        "按攻击及减益命中估算。按敌方最高浮动扣盾。单体攻击按每名前排都可能受击。破盾后从 HP 行动表首行开始。"
        "暴击率未满时不计随机暴击。只计本体有效命中回收，不预支追击 OD。",
        "支援加面板。仅计可确认的无条件个人回合共鸣。未计入的主战被动见资源账，临时加成、命中与敌方时点仍需实测。"
        "这里的高低档是指定伤害浮动的对照，并非分数保证。",
    ]
    if b.energy:
        notes.append("EP 按 0 起算，平时上限 10，OD 上限 20。不计另带被动的自然回复。")
    plan = dict(
        title="EX 排轴",
        edition=edition,
        mode="ex",
        at=b.fight["at"],
        rule=b.rule,
        members=members,
        initial_od=0,
        rows=rows,
        assumptions=notes,
    )
    if b.exceed:
        plan["exceed"] = b.exceed
    final = recs[-1]["window"]
    end = final["executed"][-1] if final["hp"] <= 0 else None
    # The inverse score formula has a finite range. Never throw away a legal
    # forward simulation just because a player's requested score exceeds it.
    calc = calculator(b.fight, final["turn"], b.rule)
    if calc.evaluate(10**14)["score"] >= target:
        plan["target"] = target
    else:
        notes.append(f"按本回合和规则，{target:,} 分超出可反推的伤害范围。")
    report = replay(plan, save, c, commands=commands, last_actor=end)
    for n, (r, x) in enumerate(zip(recs, report["history"], strict=True), 1):
        for field in (
            "turn",
            "level",
            "phase",
            "od_ready",
            "od_end",
            "stock",
            "before",
            "after",
            "costs",
            "dp",
            "exceed",
            "ep_before",
            "ep_after",
        ):
            if r[field] != x.get(field, {}):
                raise ValueError(f"第 {n} 动 · 两份资源账的 {field} 不同")
        x["executed"] = r["window"]["executed"]
    report.update(
        members=members,
        assumptions=notes,
        setup={
            a: dict(
                main=a,
                support=kit.support,
                panel=kit.panel,
                items=kit.refs,
                breakthrough=kit.member.lb,
                mark=b.marks[a],
                resonance=kit.resonance,
                omitted_passives=kit.member.omitted,
            )
            for a, kit in b.kits.items()
        },
    )
    return plan, report


def page(c, b, arm, plan, ledger, result, *, credit):
    warnings = [
        "资源账独立核对装备、行动和消耗。模拟逐击计算破盾、破坏率和剩余血量。"
        "训练、被动触发、命中和实际承伤仍需在游戏内核对。",
        *(w for w in ledger["warnings"] if w not in WARNINGS),
    ]
    view = guide(plan, ledger | dict(warnings=warnings), c, armory=arm)
    summary, run = result["summary"], result["nominal"]
    if not summary["killed"]:
        status = "模拟未击杀 · 仅供复盘"
        line = f'中档剩余 DP {run["dp"]:,}、HP {run["hp"]:,}，不计结算分。'
    else:
        if summary["meets_target"]:
            status = "模拟过线 · 待实测"
        elif not summary["passed"]:
            status = "模拟击杀 · 分数未达标"
        elif summary["passed"] == summary["cases"]:
            status = "分数达标 · 部分提前击杀"
        else:
            status = "仅部分模拟过线"
        line = f'中档模拟 {summary["nominal"]:,} 分。'
    view["summary"] = f'T{summary["turn"]} · {summary["windows"]} 动'
    view["team"] = ELEMENTS[b.exceed] + "超越" if b.exceed else "不开启属性超越"
    view["status"] = status
    view["cue"] = line
    view["opening"] = "按前排左中右选招，追加不换位。"
    view["score"][:0] = [
        (status, line),
        (
            "五组估分",
            f'{summary["minimum"]:,}–{summary["maximum"]:,} 分。'
            f'{summary["passed"]}/{summary["cases"]} 组达到 {summary["target"]:,} 分，未击杀按 0 计。',
        ),
        ("最高单动", f'中档第 {run["peak_row"]} 动，模拟计入 {run["peak"]:,} 伤害。'),
    ]
    if not summary["all_reached"]:
        survived = sum(x["killed"] for x in result["scenarios"])
        early = sum(x["killed"] and not x["reached_final"] for x in result["scenarios"])
        view["score"].insert(
            1, ("浮动复核", f"五组中击杀 {survived} 组，其中 {early} 组提前结束。")
        )
    for key, title in (
        ("without_jewels", "不计宝珠战斗加成"),
        ("without_fragile", "脆弱未生效"),
        ("all_critical", "全部攻击暴击"),
    ):
        sample = result.get("sensitivity", {}).get(key)
        if sample is not None:
            value = (
                f'第 {sample["last_row"]} 动结束，估分 {sample["score"]:,}'
                if sample["killed"]
                else sample.get("stopped", "未击杀")
            )
            view["score"].append((title, "中档对照 · " + value))
    view["setup"] = "按实际选招顺序列出。固定指挥行动占职业格。未标等级的技能仍需能用。"
    if any(b.reduction.values()):
        view["setup"] += "SP 已按各自的队伍减耗计算，选招后回复另算。"
    for card, (a, kit) in zip(view["members"], b.kits.items(), strict=True):
        if kit.support:
            support = c.style(kit.support)
            card["support_id"] = kit.support
            card["support_label"] = f'支援 {support["name"]}「{support["style"]}」'
            card["support"] = dict(
                name=support["name"],
                style=support["style"],
                lb=arm.account["styles"][kit.support]["breakthrough"],
            )
        fixed = any(kit.skills[k].command for k in card["skills"])
        card.update(
            capacity=kit.member.capacity + int(fixed),
            lb=kit.member.lb,
            main_style=card["style"],
            gear=equipment_view(c, arm.items, kit.refs, samples=arm.samples),
            stats={"DP": kit.panel["dp"], **{STAT_NAMES[k]: kit.panel[k] for k in SIX}},
        )
        card["style"] += f" · {kit.member.lb} 突"
        for key, text in card["skills"].items():
            sk = kit.skills[key]
            if not sk.ep:
                text["price"] = f"SP {b.fee(a, sk)}"
            text["source"] = "替代普攻 · 固定指令" if sk.command else skill_source(c, arm, kit, key)
            if sk.rank > 1:
                text["estimate_level"] = sk.rank
            if sk.uses < 999:
                text["usage"] = f'预留 {text["selections"]} 次'
    rows = view["stages"][0]["rows"]
    for i, (row, w) in enumerate(zip(rows, run["windows"], strict=True)):
        if (
            i
            and plan["rows"][i].get("open")
            and any(r["phase"] == "natural" and r["turn"] == w["turn"] for r in plan["rows"][:i])
        ):
            lv = plan["rows"][i]["open"]
            rows[i - 1]["note"] = f"在本动攻击动画中插入 OD{lv}。" + rows[i - 1]["note"]
            rows[i - 1]["phase"] += f" → OD{lv}"
            row["note"] = row["note"].replace(f"先开 OD{lv}", f"已插入 OD{lv}", 1)
        if w["casts"]:
            row["note"] += (
                f'。中档本动 {w["damage"]:,}，敌剩 DP {w["dp"]:,}、'
                f'HP {max(0, w["hp"]):,}，破坏率 {w["dr"]:g}%'
            )
        if w.get("dp_after_enemy", w["dp"]) > w["dp"]:
            row["note"] += f'。敌方回复后 DP {w["dp_after_enemy"]:,}'
        if w["hp"] <= 0:
            finisher = c.char_name(b.kits[w["executed"][-1]].member.card)
            row["note"] += f"。中档模拟由{finisher}击杀，后续动作不计"
        row["note"] = row["note"].lstrip("。").replace("。。", "。")
    return render(view, c, credit=credit)
