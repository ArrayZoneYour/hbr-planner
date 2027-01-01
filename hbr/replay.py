"""Replay one player's proposed decisions. Never accept a supplied closing SP or OD."""

from collections import Counter

from .cost import effective_cost
from .files import integer, keys, label, text
from .loadout import checked_loadout
from .mechanics import advance_cooldowns, hit_points, require_ready
from .score import calculator, encounter

NORMAL = {"name": "普攻", "cost": 0, "target": "enemy", "hits": 3, "kind": "ordinary"}
PHASES = {"natural": "自然", "extra": "追加", "od": "OD"}
WARNINGS = ["只核对声明的装备数量、行动与资源。技能训练、被动触发、命中、伤害和承伤仍以实战为准。"]


def add_sp(sp, actor, amount, cap=20):
    sp[actor] += max(0, min(amount, cap - sp[actor]))


def unpack(command, actor, roster, front):
    if isinstance(command, str):
        command = {"skill": command}
    keys(command, "skill", "target resolved reason landed")
    key = label(command["skill"])
    item = NORMAL if key == "normal" else roster[actor]["skills"].get(key)
    if not item:
        raise ValueError(f"{actor} 未携带 {key}")
    target = command.get("target")
    scope = item["target"]
    valid = {
        "other": set(roster) - {actor},
        "ally": set(roster),
        "other_front": set(front) - {actor},
    }.get(scope)
    if valid is not None:
        if target not in valid:
            raise ValueError(f"{actor} 的 {key} 缺少有效目标")
    elif "target" in command:
        raise ValueError(f"{actor} 的 {key} 不接受手选目标")
    if "resolved" in command:
        integer(command["resolved"], "条件费用", 0, 99)
        text(command.get("reason"), "条件费用依据", 200)
    landed = integer(command.get("landed", item.get("hits", 0)), "有效段数", 0, item.get("hits", 0))
    return key, item, command, landed


def derive_rules(plan, account, catalog):
    mode = plan["mode"]
    if mode not in ("normal", "ex"):
        raise ValueError("模式错误")
    ex = mode == "ex"
    cap = 50000 if ex else 30000
    hit = 25 if ex else 250
    effect = 1200 if ex else 0
    sp = [5, 12, 20, 20, 20]
    turns = [1, 2, 3, 3, 3]
    fight = None
    if catalog:
        fight = encounter(catalog.event(plan["edition"]), mode, plan["at"], plan.get("difficulty", 40))
        cfg = catalog.read("battle_config")["asset"]
        tail = "_level5" if ex else ""
        sp = cfg["over_drive_recovery_sp" + tail]
        turns = cfg["over_drive_bonus_turn" + tail]
        if cfg["sp_recovery_per_turn"] != 2 or cfg["sp_max"] != 20:
            raise ValueError("自然回合规则变化，暂不适用")
        od = fight["battle"].get("od")
        if od:
            if (
                od["no_stock"]
                or od["per_hit_taken"]
                or len(set(od["per_hit"])) != 1
                or len(set(od["per_status"])) != 1
            ):
                raise ValueError("不支持本期 OD 覆盖值")
            hit, effect = od["per_hit"][0], od["per_status"][0]
        elif not ex:
            hit = cfg["over_drive_point_per_hit"]
        else:
            raise ValueError("EX 缺少 OD 数据，拒绝套用其他期规则")
    squad = plan.get("squad")
    eligible = set()
    sync = None
    if squad:
        level = account.get("squad_sync", {}).get(squad)
        if not level:
            raise ValueError("部队等级未确认")
        if catalog and squad not in ("30G", "31C"):
            raise ValueError("尚未核对该部队的同步规则")
        sync = 100 * (level - 1)
        if catalog:
            eligible = {
                a for a, m in plan["members"].items() if catalog.styles[m["style"]]["team"] == squad
            }
        else:
            eligible = set(plan["members"])
        if not eligible:
            raise ValueError("当前队伍没有同步成员")
    return cap, hit, effect, sp, turns, fight, eligible, sync


def _enemy(row, form, turn, locks, dp):
    keys(row, "name", "damage status gauge_hits")
    text(row["name"], "敌方行动")
    front = form[:3]
    for actor, value in row.get("damage", {}).items():
        if actor not in front or actor not in dp:
            raise ValueError(f"{actor} 缺少前排 DP 记录")
        dp[actor] -= integer(value, "扣除 DP")
        if dp[actor] <= 0:
            raise ValueError(f"{actor} 的 DP 已耗尽，本模型不推断破盾后的存活")
    for status in row.get("status", []):
        keys(status, "kind targets turns")
        kind = status["kind"]
        if kind not in ("paralysis", "confusion", "seal", "no_swap"):
            raise ValueError("需要补充该负面状态的规则")
        victims = front if status["targets"] == "front" else status["targets"]
        if not isinstance(victims, list) or not victims or not set(victims) <= set(form):
            raise ValueError("负面状态目标无效")
        end = turn + integer(status["turns"], "受限自然回合数", 1, 99)
        for actor in victims:
            locks[actor, kind] = max(end, locks.get((actor, kind), 0))


def replay(plan, account, catalog=None, *, commands=(), last_actor=None):
    keys(
        plan,
        "title edition mode at rule members initial_od rows assumptions",
        "demo setup squad exceed difficulty budget no_break target damage",
    )
    text(plan["title"], "标题")
    text(plan["at"], "时期")
    text(plan["rule"], "规则", 12)
    integer(plan["edition"], "期数", 1, 99999)
    if "setup" in plan:
        text(plan["setup"], "准备", 320)
    if "squad" in plan:
        label(plan["squad"])
    if "no_break" in plan and type(plan["no_break"]) is not bool:
        raise ValueError("no_break 应为布尔值")
    if not isinstance(plan["assumptions"], list) or not plan["assumptions"]:
        raise ValueError("请列出开场和触发假设")
    for note in plan["assumptions"]:
        text(note, "条件", 400)
    stock, sp_cap, surcharge = checked_loadout(plan, account, catalog)
    limit, point, status_points, od_sp, steps, fight, synced, sync = derive_rules(
        plan, account, catalog
    )
    people = plan["members"]
    exceed = None
    if "exceed" in plan:
        if sync is not None:
            raise ValueError("属性超越和部队同步不能同时启用")
        if plan["exceed"] not in ("Fire", "Ice", "Dark", "Light", "Thunder"):
            raise ValueError("请核对超越属性")
        if catalog and any(
            plan["exceed"] not in catalog.styles[m["style"]]["elements"] for m in people.values()
        ):
            raise ValueError("此模型只支持六人同属性的超越")
        exceed = 90
    sp = {a: m["sp"] for a, m in people.items()}
    ep_info = {a: m["ep"] for a, m in people.items() if "ep" in m}
    ep = {a: info["start"] for a, info in ep_info.items()}
    dp = {a: m["dp"] for a, m in people.items() if "dp" in m}
    od = integer(plan["initial_od"], "初始 OD", 0, limit)
    stock_od = integer(plan.get("budget", 9), "OD 总格数", 0, 9)
    if not isinstance(plan["rows"], list) or not 1 <= len(plan["rows"]) <= 120:
        raise ValueError("请给出 1–120 行行动")
    pending = set()
    consumed = Counter()
    cooldowns = {}
    statuses = {}
    history = []
    warnings = WARNINGS.copy()
    if not dp or any(
        "enemy" in row and not (row.get("enemy") or {}).get("damage") for row in plan["rows"]
    ):
        warnings.append("未提供完整的逐次受击记录，未核准全队存活。")
    if not any(m.get("gear") for m in people.values()):
        warnings.append("没有逐件声明装备，无法核对整队库存。")
    turn = 1
    previous = None
    natural = False
    left = level = 0
    once = False
    for n, row in enumerate(plan["rows"], 1):
        try:
            keys(row, "turn phase seats actions", "open before follow note enemy recover")
            if integer(row["turn"], "回合", 1, 99) != turn:
                raise ValueError(f"应为 T{turn}，请检查是否漏了敌方行动")
            phase = row["phase"]
            seats = row["seats"]
            if phase not in PHASES:
                raise ValueError("阶段只能是 natural / od / extra")
            if not isinstance(seats, list) or len(seats) != 6 or set(seats) != set(people):
                raise ValueError("六个座位必须各有一人")
            if "note" in row:
                text(row["note"], "提示", 400)
            active = {(a, k) for (a, k), end in statuses.items() if turn <= end}
            if previous:
                for a, k in active:
                    if k == "no_swap" and (a in previous[:3]) != (a in seats[:3]):
                        raise ValueError(f"{a} 被限制切换前后排")
            if bool(pending) != (phase == "extra"):
                raise ValueError("追加回合来源或顺序错误")
            if phase == "extra" and previous != seats:
                raise ValueError("追加不能换位")
            if phase == "natural":
                if natural or left:
                    raise ValueError("自然行动重复或 OD 未结束")
                natural = True
            if phase == "od" and not left and not row.get("open"):
                raise ValueError("缺少 OD 开启点")
            if "open" in row and (phase != "od" or left):
                raise ValueError("OD 开启时机错误")
            front = seats[:3]
            required = set(pending or (set(front) | (synced if sync == 1000 else set())))
            actions = row["actions"]
            if not isinstance(actions, dict) or set(actions) != required:
                raise ValueError("应操作 " + ", ".join(a for a in seats if a in required))
            pending.clear()
            begin = od
            income = sp.copy()
            if n > 1 and history[-1]["enemy"]:
                for a in sp:
                    add_sp(sp, a, 2, sp_cap[a])
                for a, info in ep_info.items():
                    add_sp(ep, a, info.get("turn", 0), info["cap"])
            for item in row.get("before", []):
                keys(item, "reason", "sp od")
                text(item["reason"], "开场效果依据", 240)
                for a, v in item.get("sp", {}).items():
                    add_sp(sp, a, integer(v, "开场 SP", 0, 99), sp_cap[a])
                od = min(limit, od + integer(item.get("od", 0), "开场 OD", 0, limit))
            charged = od
            if "open" in row:
                level = integer(row["open"], "OD 等级", 1, limit // 10000)
                if od < level * 10000 or stock_od < level:
                    raise ValueError(
                        f"OD{level} 需 {level * 100}%，当前 {od / 100:g}%，余 {stock_od} 格"
                    )
                od -= level * 10000
                stock_od -= level
                left = steps[level - 1]
                for a in sp:
                    sp[a] += od_sp[level - 1]
            ep_cap = {}
            for a, info in ep_info.items():
                ep_cap[a] = info.get("od_cap", info["cap"]) if level else info["cap"]
                if "open" in row:
                    add_sp(ep, a, info.get("od", 0), ep_cap[a])
            ep_before = ep.copy()
            ep_costs = {}
            if "follow" in row:
                keys(row["follow"], "hits reason")
                text(row["follow"]["reason"], "跟随攻击依据")
                od = min(limit, od + point * integer(row["follow"]["hits"], "跟随命中", 0, 600))
            before = sp.copy()
            ready = od
            costs = {}
            queue = []
            selected_ct = {}
            delta = 0
            for a in seats:
                if a not in required:
                    continue
                key, skill, cmd, hits = unpack(actions[a], a, people, front)
                for k in ("paralysis", "confusion", "seal"):
                    if (a, k) in active and (k != "seal" or key != "normal"):
                        raise ValueError(f"{a} 受 {k} 限制，不能执行 {key}")
                pair = (a, key)
                consumed[pair] += 1
                if consumed[pair] > skill.get("uses", 999):
                    raise ValueError(f"{a} 的 {key} 次数不足")
                require_ready(cooldowns.get(pair), skill["name"], turn, phase)
                selected_ct[pair] = skill.get("cooldown", 0)
                if key == "normal" and cmd.get("resolved") is not None:
                    raise ValueError("普攻不能修改费用")
                if (
                    catalog
                    and key == "normal"
                    and catalog.styles[people[a]["style"]]["role"] == "Admiral"
                ):
                    raise ValueError(f"{a} 司令官不能普攻，请使用指挥行动或技能")
                if skill.get("resource") == "ep":
                    if "resolved" in cmd:
                        raise ValueError("EP 技不能调整 SP 费用")
                    ep_costs[a] = skill["cost"]
                    if ep_before[a] < ep_costs[a]:
                        raise ValueError(f"{a} 的 {key} 需 {ep_costs[a]} EP，选招前仅 {ep_before[a]}")
                    fee = 0
                elif skill["cost"] == "all":
                    if "resolved" in cmd or before[a] < 1:
                        raise ValueError(f"{a} 全 SP 技需要正余额，且不能改费")
                    fee = before[a]
                else:
                    fee = effective_cost(
                        skill["cost"],
                        reduction=max(people[a].get("reduction", 0), int(a in synced)),
                        highboost=surcharge[a] is not None,
                        surcharge=surcharge[a],
                        resolved_sp=cmd.get("resolved"),
                    )
                if before[a] < fee:
                    raise ValueError(f"{a} 的 {key} 需 {fee} SP，选招前仅 {before[a]}")
                costs[a] = fee
                queue.append((a, key, skill, cmd, hits))
            # All six selections use the same SP snapshot. Apply each payment
            # and refund in execution order so the SP cap matters between skills.
            paid = set()
            for a, key, skill, cmd, hits in sorted(queue, key=lambda q: q[2].get("hits", 0) > 0):
                paid.add(a)
                if skill["cost"] == "all":
                    costs[a] = sp[a]
                sp[a] -= costs[a]
                if a in ep_costs:
                    ep[a] -= ep_costs[a]
                if "gain_ep" in skill:
                    add_sp(ep, a, skill["gain_ep"], ep_cap[a])
                delta += (
                    hit_points(point, hits)
                    + skill.get("od", 0)
                    + status_points * int(skill.get("effect", False))
                )
                if exceed is not None:
                    exceed = min(100, exceed + (1 if key == "normal" or key in commands else 4))
                    if exceed == 100 and not once:
                        delta += 10000
                        once = True
                if a in synced:
                    sync = min(1000, sync + 50 + (9 if key == "normal" else hits * 3))
                    if sync == 1000 and not once:
                        delta += 10000
                        once = True
                if phase != "extra" and "extra" in skill:
                    extra = skill["extra"]
                    if extra == "front":
                        pending.update(front)
                    elif extra == "pair":
                        pending.update((a, cmd.get("target")))
                    else:
                        pending.add(a)
                if last_actor == a and n == len(plan["rows"]):
                    # The lethal cast is known only to the combat simulator.
                    # No later cast, refund or enemy turn is actually executed.
                    costs = {x: fee for x, fee in costs.items() if x in paid}
                    ep_costs = {x: fee for x, fee in ep_costs.items() if x in paid}
                    selected_ct = {k: ct for k, ct in selected_ct.items() if k[0] in paid}
                    pending.clear()
                    break
                if "refund" in skill:
                    refund = skill["refund"]
                    group = {
                        "self": [a],
                        "front": front,
                        "target": [cmd.get("target")],
                        "all": seats,
                        "others": [x for x in seats if x != a],
                    }[refund["to"]]
                    for recipient in group:
                        if recipient not in sp:
                            raise ValueError("未指定 SP 回复目标")
                        add_sp(sp, recipient, refund["value"], refund.get("cap", sp_cap[recipient]))
            advance_cooldowns(cooldowns, phase, required, selected_ct)
            if not pending <= set(front):
                raise ValueError("追加对象不在前排")
            for item in row.get("recover", []):
                keys(item, "actor amount cap reason")
                text(item["reason"], "DP 回复依据")
                a = item["actor"]
                if a not in dp:
                    raise ValueError(f"{a} 未记录 DP")
                add_sp(dp, a, integer(item["amount"], "DP 回复"), integer(item["cap"], "DP 上限", 1))
            od = min(limit, ready + delta)
            if phase == "od":
                left -= 1
            enemy = row.get("enemy")
            if "enemy" in row:
                if not natural or left or pending:
                    raise ValueError("本回合尚有待执行的指令，不能进入敌方行动")
                _enemy(enemy, seats, turn, statuses, dp)
                if sync is not None:
                    taken = integer(enemy["gauge_hits"], "同步受击次数", 0, 99)
                    for i in range(taken):
                        sync = sync * 97 // 100
                    if (
                        taken
                        and "每次受击按保留 97% 逐次向下取整估算，同步显示值可能略高。" not in warnings
                    ):
                        warnings.append("每次受击按保留 97% 逐次向下取整估算，同步显示值可能略高。")
            history.append(
                dict(
                    index=n,
                    turn=turn,
                    phase=phase,
                    level=level,
                    opening=income,
                    before=before,
                    after=sp.copy(),
                    costs=costs,
                    od_start=begin,
                    od_charged=charged,
                    od_ready=ready,
                    od_nominal=delta,
                    od_end=od,
                    stock=stock_od,
                    sync=sync,
                    exceed=exceed,
                    dp=dp.copy(),
                    enemy=enemy.get("name") if enemy else None,
                )
            )
            if ep:
                history[-1].update(ep_before=ep_before, ep_costs=ep_costs, ep_after=ep.copy())
            if not left and not pending:
                if level:
                    for a, info in ep_info.items():
                        ep[a] = min(ep[a], info["cap"])
                level = 0
            previous = seats[:]
            if enemy:
                turn += 1
                natural = False
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            raise ValueError(f"第 {n} 行 · T{turn} · {exc}") from exc
    if left or pending:
        warnings.append("最后一动仍有追加或 OD 指令，只有已击杀时才能省略。")
    if history[-1]["enemy"]:
        warnings.append("最后一行包含敌方行动。这是一段未结束的推演。")
    score = {}
    if fight:
        calc = calculator(fight, history[-1]["turn"], plan["rule"], plan.get("no_break", False))
        if "target" in plan:
            score["threshold"] = calc.threshold(plan["target"])
        if "damage" in plan:
            score["conditional"] = calc.evaluate(plan["damage"])
    return {
        "kind": "demo" if not catalog else "conditional",
        "checks": "resource_replay_only",
        "history": history,
        "gear": dict(stock),
        "score": score,
        "warnings": warnings,
    }
