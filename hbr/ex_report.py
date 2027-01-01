"""Cross-check the specialized simulator with the general resource ledger and view."""

from dataclasses import asdict

from .ex_damage import Combat, Scenario
from .ex_flow import ATTACK, EXTRA, PASSIVE, casts, gives_status, hits, limit
from .ex_roles import JOBS, branches
from .ex_search import scenario_grid
from .render import render
from .replay import replay
from .loadout import slots
from .panel import SIX
from .view import STAT_NAMES, equipment_view, guide


def skill_spec(c, flow, j, tag):
    row = flow.skills[j][tag]
    target = {
        "All": "enemy",
        "Single": "enemy",
        "AllyAll": "all",
        "Self": "self",
        "AllySingle": "ally",
        "AllySingleWithoutSelf": "other",
        "AllyFront": "front",
    }
    kind = "support"
    if tag in ("blast", "execute"):
        kind = "finish"
    elif tag in ("expose", "zone", "shred"):
        kind = "weak"
    elif tag in ATTACK:
        kind = "attack"
    sk = dict(
        name=c.title("skill", row),
        cost=row["sp_cost"],
        kind=kind,
        target=target[row["target_type"]],
        hits=hits(tag, row),
        effect=gives_status(tag),
        cooldown=row.get("interval_turn", 0),
    )
    if limit(row) < 999:
        sk["uses"] = limit(row)
    if tag in EXTRA:
        sk["extra"] = EXTRA[tag]
    if tag == "blast":
        sk["basis"] = "本体与自身同一招赋予的连击，未借其他队友连击"
    if tag in flow.refunds:
        sk["refund"] = flow.refunds[tag]
    return sk


def roster(c, flow, rows):
    party = {}
    initial = flow.initial()
    family = c.zh.get("character", {}).get("lastname", {})
    surnames = [family.get(b.profile.card["chara_label"], "") for b in flow.kits.values()]
    for j, b in flow.kits.items():
        chosen = dict.fromkeys(tag for r in rows for actor, tag, _, _ in r["moves"] if actor == j)
        active = {flow.skills[j][tag]["label"]: skill_spec(c, flow, j, tag) for tag in chosen}
        passive = [flow.skills[j][tag]["label"] for tag in sorted(PASSIVE & flow.skills[j].keys())]
        full = c.char_name(b.profile.card)
        surname = family.get(b.profile.card["chara_label"], "")
        short = surname if len(full) > 4 and surname and surnames.count(surname) == 1 else full
        party[j] = dict(
            name=short,
            style=b.profile.style,
            sp=initial.sp[j],
            skills=active,
            passive=passive,
            dp=initial.dp[j],
            gear=b.loadout,
            reduction=flow.reduction,
        )
    return party


def make_rows(c, flow, history):
    out = []
    seats = list(JOBS)
    for row in history:
        front = row["front"]
        seats = list(front) + [j for j in seats if j not in front]
        actions = {}
        for j, tag, target, base in row["moves"]:
            skill = flow.skills[j][tag]
            move = dict(skill=skill["label"])
            if target:
                move["target"] = target
            if base != skill["sp_cost"]:
                move.update(resolved=base, reason="士气满 10，按原表条件费用")
            actions[j] = move
        r = dict(turn=row["turn"], phase=row["phase"], seats=seats, actions=actions)
        if row["income"]:
            r["before"] = [row["income"]]
        if row["open"]:
            r["open"] = row["open"]
        if row["recover"]:
            r["recover"] = row["recover"]
        if row["special"]:
            key = c.title("skill", flow.skills["recruit"]["special"])
            r["follow"] = dict(
                hits=flow.ride_hits, reason=f"开 OD 后，选招前先按 {flow.ride_count} 次「{key}」"
            )
        if row["enemy"]:
            threat = flow.enemy[row["turn"] - 1]
            enemy = dict(name=threat.name, damage=row["harm"])
            if threat.lock:
                enemy["status"] = [dict(kind="paralysis", targets="front", turns=threat.lock)]
            r["enemy"] = enemy
        out.append(r)
    return out


def resource_check(c, account, flow, no, target, history):
    plan = dict(
        title="EX 排轴",
        edition=no,
        mode="ex",
        at=flow.fight["at"],
        rule=flow.rule,
        members=roster(c, flow, history),
        initial_od=0,
        exceed=flow.element,
        rows=make_rows(c, flow, history),
        target=target,
        assumptions=[
            "按已登记的风格、支援、饰品和开花计算，未填的潜能不加。按可用能力树全开、对应宝珠满训估算，明确未满的宝珠不计。",
            "主攻技能按可用上限，零消耗全体攻击按上限低一级。辅助强化和回复按满级。低估分不计记忆修复加成。",
            "单体未被吸引时按每名前排都可能被打，承伤取高浮动。连发须满 DP，支援有半盾条件时逐动检查。",
        ],
    )
    generic = replay(plan, account, c)
    for i, (strict, receipt) in enumerate(zip(history, generic["history"], strict=True), 1):
        for key in (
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
        ):
            if strict[key] != receipt[key]:
                raise ValueError(f"第 {i} 动的 {key} 两套资源复算不同")
        if strict["charged"] != receipt["od_charged"]:
            raise ValueError(f"第 {i} 动的 OD 开启前读数不同")
    return plan, generic


def measure(flow, history, target):
    trials = []
    floor_run = None
    for sc in scenario_grid(flow):
        result = Combat(flow, sc).run(history)
        if floor_run is None or result["score"] < floor_run["score"]:
            floor_run = result
        end = result["last_row"] == len(history)
        final = result["windows"][-1]
        trials.append(
            dict(
                scenario=asdict(sc),
                score=result["score"],
                peak=result["peak"],
                peak_row=result["peak_row"],
                last_row=result["last_row"],
                killed=result["killed"],
                break_at=result["break_at"],
                reached_final=end,
                final_actors=[x["actor"] for x in final["casts"]] if end else [],
                hp_before=final["casts"][0]["hp_before"] if final["casts"] else final["hp"],
                dr_before=final["dr"] if not final["casts"] else final["casts"][0]["dr_before"],
            )
        )
    mid = Combat(flow, Scenario()).run(history)
    tests = {}
    for name, opts in [
        ("one_level_lower", dict(level_loss=1)),
        ("without_jewel_effects", dict(jewels=False)),
    ]:
        low = 1 - flow.config["asset"]["random_revision"]
        trial = Combat(flow, Scenario(low, low, True, **opts)).run(history)
        tests[name] = dict(killed=trial["killed"], score=trial["score"], peak=trial["peak"])
    scores = [s["score"] for s in trials]
    summary = dict(
        target=target,
        minimum=min(scores),
        nominal=mid["score"],
        maximum=max(scores),
        passed=sum(n >= target for n in scores),
        cases=len(scores),
        all_reached=all(t["killed"] and t["reached_final"] for t in trials),
        simulated=True,
        actual_score=None,
    )
    summary["meets_target"] = summary["all_reached"] and summary["minimum"] >= target
    return dict(summary=summary, scenarios=trials, nominal=mid, lowest=floor_run, sensitivity=tests)


def skill_source(c, armory, build, key):
    """Label only confirmed sources of a selected skill, never other wishlist items."""
    style = build.profile.style
    char = build.profile.card["chara_label"]
    if key in armory.origins:
        sources = armory.origins[key]
        equipped = [i for i in sources if i in build.loadout]
        learned = armory.account.get("orb_activation", {})
        owned = [i for i in sources if learned.get(char + "|" + i) is True]
        choices = equipped or owned
        if len(choices) != 1:
            return ""
        name = c.title("accessory", armory.items[choices[0]])
        return ("装备 " if equipped else "已习得 · ") + name
    if key.startswith(char + "Masterly"):
        return "大师技能"
    if style in c.owners.get(key, []):
        return "本风格"
    if len(c.owners.get(key, [])) == 1:
        source = c.owners[key][0]
        if (c.styles[source]["chara_label"] == char
                and armory.account["styles"].get(source, {}).get("owned")):
            return "来自 " + c.style(source)["style"]
    return ""


def training_hint(flow, actor, tag, selections):
    """Only report levels actually applied in the base scenario, on the chosen paths."""
    if tag == "order":
        return {"source": "替代普攻 · 固定指令"}
    raw = flow.skills[actor][tag]
    hint = {}
    if limit(raw) < 999:
        condition = (raw.get("iuc_cond") or "").replace(" ", "")
        # Flow.fee has already required 10 morale before each zone selection.
        if tag == "zone" and condition == "MoraleLevel()>=10":
            hint["usage"] = "士气 10 不扣次数"
        elif condition:
            hint["usage"] = f"选 {selections} 次"
        else:
            count = casts(actor, tag) * selections
            hint["usage"] = f"预留 {count} 次"
            if count != selections:
                hint["repeat"] = f"选 {selections} 次，满盾自动连发"

    attack = flow.attacks.get((actor, tag))
    row = attack.skill if attack else raw
    level = None
    if tag in ("execute", "blast"):
        if any(row["parts"][0].get("growth") or ()):
            level = row["max_level"] - int(tag == "blast")
    elif tag == "recover":
        # Flow.play uses only the upper, wisdom-capped end of the recovery curve.
        if any(p["growth"][1] for p in row["parts"] if p["skill_type"] == "ReviveDp"):
            level = raw["max_level"]
    elif tag in ("cheer", "focus", "flare", "eye", "barrage"):
        # Match Combat.boost. Attack growth alone does not scale the support effect.
        stages = branches(raw)[:selections] if tag == "flare" else [row]
        if any(
            any(p.get("growth") or ())
            for stage in stages
            for p in stage["parts"]
            if p["skill_type"] in ("AttackUp", "MindEye")
        ):
            level = raw["max_level"]
    if level and level > 1:
        hint["estimate_level"] = level
    return hint


def build_page(c, flow, plan, ledger, analysis, *, armory, credit=""):
    display = guide(plan, ledger, c, armory=armory)
    summary = analysis["summary"]
    windows = analysis["nominal"]["windows"]
    labels = {j: plan["members"][j]["name"] for j in JOBS}
    peaks = summary["minimum"], summary["maximum"]
    display["summary"] = f'T{ledger["history"][-1]["turn"]} · {len(plan["rows"])} 动'
    display["team"] = "暗超越"
    display["status"] = "模拟过线，待实测" if summary["meets_target"] else "模拟未全部过线"
    display["cue"] = (
        f"模拟 {peaks[0]/10000:.2f}–{peaks[1]/10000:.2f} 万分。点回合看 SP、OD 和敌方行动。"
    )
    display["setup"] = (
        "属性切暗。技能按首次使用排列，显示基础 SP 和全程需预留的次数（含自动连发）。"
        "标出的等级仅供估分，未测最低等级。指挥行动占固定格。"
    )
    for m, (j, b) in zip(display["members"], flow.kits.items(), strict=True):
        support = c.style(b.sub)
        m["support_id"] = b.sub
        m["support_label"] = f'支援 {support["name"]}「{support["style"]}」'
        m["support"] = dict(name=support["name"], style=support["style"], lb=b.support_lb)
        m["capacity"] = slots(armory.account, b.profile.card)
        m["lb"] = b.profile.lb
        m["main_style"] = m["style"]
        m["style"] += f" · {b.profile.lb} 突"
        for key, skill in (m["skills"] | m["passives"]).items():
            skill["source"] = skill_source(c, armory, b, key)
        for tag, raw in flow.skills[j].items():
            key = raw["label"]
            if key not in m["skills"]:
                continue
            skill = m["skills"][key]
            skill.update(training_hint(flow, j, tag, skill["selections"]))
            if "repeat" in skill:
                skill["source"] = " · ".join(filter(None, (skill["source"], skill["repeat"])))
        m["gear"] = equipment_view(c, armory.items, b.refs, samples=armory.samples)
        m["stats"] = {"DP": b.initial_dp, **{STAT_NAMES[k]: b.panel[k] for k in SIX}}
    display["score"] = [
        (
            f"模拟过线 {summary['passed']}/{summary['cases']} 组",
            f"最低 {peaks[0]:,}，中档 {summary['nominal']:,}，最高 {peaks[1]:,}。浮动组合不代表成功概率。",
        )
    ] + display["score"]
    low = analysis["sensitivity"]["one_level_lower"]
    display["score"].append(
        (
            "准备不足时",
            f"两名主攻各低一级时，低档估分 {low['score']:,}。宝珠效果不计时，低档估分 {analysis['sensitivity']['without_jewel_effects']['score']:,}。",
        )
    )
    rows = display["stages"][0]["rows"]
    current = "蓄槽"
    stages = []
    notes = ["切暗。"]
    for i, (r, raw, hist) in enumerate(zip(rows, plan["rows"], ledger["history"], strict=True)):
        hint = "保住前排 DP，轰音后的自然回合换人。"
        if raw.get("open"):
            n = raw["open"]
            current = f"OD{n} 爆发" if n == len(flow.actions) else f"OD{n} 铺垫"
            if (
                i
                and plan["rows"][i - 1]["phase"] == "extra"
                and not plan["rows"][i - 1].get("enemy")
            ):
                rows[i - 1]["note"] = f"本动动画中插入 OD{n}。" + rows[i - 1]["note"]
                rows[i - 1]["phase"] += f" → OD{n}"
            if raw.get("follow"):
                notes.append(f'{r["turn"]} 开 OD{n} 后按骑兵 {flow.ride_count} 次。')
                r["phase"] += f" · 骑兵×{flow.ride_count}"
        if hist["turn"] == ledger["history"][-1]["turn"]:
            hint = "连发者须满 DP，注意追加和 OD 的先后。"
        if not stages or stages[-1]["title"] != current:
            stages.append(dict(title=current, lead=hint, rows=[]))
        stages[-1]["rows"].append(r)
        if i < len(windows) and windows[i]["casts"]:
            w = windows[i]
            seq = " → ".join(labels[t["actor"]] for t in w["casts"])
            r[
                "note"
            ] += f'。中档模拟 {seq}，本动伤害 {w["damage"]:,}，敌方剩余 DP {w["dp"]:,}、HP {max(0,w["hp"]):,}，破坏率 {w["dr"]:g}%'
    display["opening"] = "".join(notes)
    display["stages"] = stages
    return render(display, c, credit=credit)
