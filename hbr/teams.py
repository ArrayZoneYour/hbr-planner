"""Six-seat matching and team mission requirements. No damage or unlock assertions."""

from collections import defaultdict

from .account import review_account
from .files import integer, keys, label
from .score import active, calculator, encounter, when


def fits(card, owned, slot):
    return (
        card["role"] in slot.get("roles", [card["role"]])
        and card["team"] in slot.get("teams", [card["team"]])
        and card["id"] in slot.get("styles", [card["id"]])
        and card["tier"] in slot.get("tiers", [card["tier"]])
        and ("elements" not in slot or bool(set(slot["elements"]) & set(card["elements"])))
        and set(slot.get("skills", [])) <= set(card["skills"])
        and owned.get("breakthrough") is not None
        and owned["breakthrough"] >= slot.get("min_lb", 0)
    )


def shortlist(catalog, account, spec):
    """After processing a character, at most one of their styles occupies the team.

    For each mask, future legal choices are independent of the chosen prefix.
    This permits keeping only the top k additive preference scores per mask.
    """
    review_account(account, catalog.styles)
    keys(spec, "slots", "prefer limit")
    count = integer(spec.get("limit", 3), "返回数量", 1, 20)
    slots = spec["slots"]
    if not isinstance(slots, list) or len(slots) != 6:
        raise ValueError("请为六个位置提供六组约束")
    for slot in slots:
        keys(slot, "", "roles teams styles tiers elements skills min_lb")
        for k, v in slot.items():
            if k == "min_lb":
                integer(v, "最低突破", 0, 20)
            else:
                if not isinstance(v, list) or not v:
                    raise ValueError(f"{k} 应为非空列表")
                for tag in v:
                    label(tag)
    prefer = spec.get("prefer", {})
    if not isinstance(prefer, dict):
        raise ValueError("偏好为风格 ID 到权重的映射")
    for sid, value in prefer.items():
        if sid not in catalog.styles:
            raise ValueError(f"未知风格 {sid}")
        integer(value, "偏好权重", -1000, 1000)
    by_char = defaultdict(list)
    counts = [0] * 6
    for sid, rec in sorted(account["styles"].items()):
        if not rec["owned"]:
            continue
        card = catalog.style(sid)
        for i, slot in enumerate(slots):
            if fits(card, rec, slot):
                by_char[card["character"]].append((i, sid, prefer.get(sid, 0)))
                counts[i] += 1
    states = {0: [(0, ("",) * 6)]}
    for char in sorted(by_char):
        nxt = defaultdict(list)
        for mask, rows in states.items():
            nxt[mask].extend(rows)
            for index, sid, weight in by_char[char]:
                bit = 1 << index
                if bit & mask:
                    continue
                for score, row in rows:
                    nxt[mask | bit].append((score + weight, row[:index] + (sid,) + row[index + 1 :]))
        states = {
            mask: sorted(values, key=lambda pair: (-pair[0], pair[1]))[:count]
            for mask, values in nxt.items()
        }
    return {
        "eligible_per_slot": counts,
        "basis": "只按显式偏好求和，同分按风格 ID 排序，未验证实战强度。",
        "teams": [
            {"preference": value, "seats": [catalog.style(sid) for sid in seats]}
            for value, seats in states.get(63, [])
        ],
    }


MISSION_KINDS = {
    "SpecifiedTeamScoreAttackHighScore": "score",
    "SpecifiedTeamDimensionCentralClearDifficulty": "central",
    "SpecifiedTeamTotalTitleBadgeRank": "titles",
}


def requirements(rows, team, level, instant):
    prefix = f"mission.synchro.team{team}.Lv{level}."
    found = {}
    seen = set()
    for row in rows:
        key = row["label"]
        if not key.startswith(prefix):
            continue
        if when(row["in_date"]) > instant:
            continue
        end = row["out_date"]
        if end != "" and when(end) < instant:
            continue
        kind = MISSION_KINDS.get(row["type"])
        if (
            row["category"] != "Synchro"
            or not key[len(prefix) :].isdigit()
            or key in seen
            or not kind
            or kind in found
        ):
            raise ValueError("部队任务重复或结构未知")
        seen.add(key)
        main, other = row["conditions"]
        if main["label"] != team or other["value"] != 0 or type(other["value"]) is not int:
            raise ValueError("部队或附加条件不匹配")
        found[kind] = integer(main["value"], "任务要求", 1, 10**10)
        if kind == "central":
            found["class"] = label(other["label"])
        elif other["label"] != "":
            raise ValueError("未知部队附加条件")
    if not set(MISSION_KINDS.values()) <= found.keys():
        raise ValueError("该时间缺少完整的部队任务，请核对目标等级、日期与原表")
    return found


def squad_roster(catalog, account, team, styles, required):
    names = {}
    available = defaultdict(list)
    for sid, row in catalog.styles.items():
        if row["team"] != team:
            continue
        who = label(row["chara_label"])
        names.setdefault(who, catalog.char_name(row))
        if account["styles"].get(sid, {}).get("owned"):
            available[who].append(sid)
    if len(names) != 6:
        raise ValueError("部队应有六名不同角色，请核对风格表")
    if styles is not None:
        if not isinstance(styles, list) or len(styles) != 6:
            raise ValueError("请按站位给出六个主战风格")
        members = [catalog.styles.get(label(s)) for s in styles]
        if not all(m and m["team"] == team for m in members):
            raise ValueError("主战有未知风格或其他部队成员")
        if {m["chara_label"] for m in members} != set(names):
            raise ValueError("同一角色不能重复出战")
        if not all(s in available[m["chara_label"]] for s, m in zip(styles, members, strict=True)):
            raise ValueError("主战风格未登记为持有")
    people = []
    for who, name in sorted(names.items()):
        rank = account.get("characters", {}).get(who, {}).get("title_rank")
        people.append(dict(name=name, title_rank=rank, owned_styles=sorted(available[who])))
    ranks = [m["title_rank"] for m in people]
    total = sum(ranks) if None not in ranks else None
    return {
        "members": people,
        "can_field_six": all(m["owned_styles"] for m in people),
        "checked_lineup": styles,
        "titles": {
            "required": required,
            "total": total,
            "missing": [m["name"] for m in people if m["title_rank"] is None],
            "shortfall": None if total is None else max(0, required - total),
        },
    }


def enemy_list(battle):
    values = battle["b"]
    if not isinstance(values, list) or not values:
        raise ValueError("缺少敌方信息")
    return [label(s) for s in values]


def central_target(events, instant, req):
    matches = [v for v in events if active(v, instant)]
    if not matches:
        return None
    if len(matches) != 1:
        raise ValueError("多期恒星战重叠，请核实原表")
    event = matches[0]
    # EX and planet fights never certify a normal central mission.
    rows = [
        b for b in event["central"]
        if b["d"] == req["central"] or b["dn"] == req["class"]
    ]
    if (
        len(rows) != 1
        or type(rows[0]["d"]) is not int
        or rows[0]["d"] != req["central"]
        or rows[0]["dn"] != req["class"]
    ):
        raise ValueError("找不到唯一且等级与名称均一致的中央战斗")
    return dict(
        event=label(event["label"]),
        ends=event["out_date"],
        battle=label(rows[0]["label"]),
        enemies=enemy_list(rows[0]),
        planet_effects=[r["enchant"]["desc"] for r in event.get("satellites", [])],
    )


def squad_missions(
    catalog, account, *, team, level, event, at, difficulty=40, styles=None,
    turn=None, rule="none", no_break=False,
):
    review_account(account, catalog.styles)
    label(team)
    integer(level, "部队等级", 1, 3)
    instant = when(at)
    req = requirements(catalog.read("missions"), team, level, instant)
    report = squad_roster(catalog, account, team, styles, req["titles"])
    ordinary = catalog.event(event)
    score = None
    if active(ordinary, instant):
        facts = encounter(ordinary, "normal", at, difficulty)
        score = dict(
            event=facts["event"],
            ends=ordinary["out_date"],
            difficulty=difficulty,
            enemies=enemy_list(facts["battle"]),
            rule_positions={
                k: next(i for i, row in enumerate(ordinary["rules"], 1) if row is v)
                for k, v in facts["rules"].items()
            },
            rules={k: v["name"] for k, v in facts["rules"].items()},
        )
        if turn is not None:
            result = calculator(facts, turn, rule, no_break).threshold(req["score"])
            score.update(turn=turn, rule=rule, no_break=no_break, threshold=result)
    if (rule != "none" or no_break) and turn is None:
        raise ValueError("反推伤害请指定结算回合 --turn")
    return dict(
        team=team,
        level=level,
        at=at,
        recorded_level=account.get("squad_sync", {}).get(team),
        synchronization_used=False,
        requirements=req,
        **report,
        normal=score,
        central=central_target(catalog.read("dimension_battle"), instant, req),
        note="只核对任务、阵容和门槛。未计同步，未推断已解锁或通关。行星加成须另核对。",
    )
