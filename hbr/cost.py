"""Check SP and EP costs and their unconditional sources."""

from .files import integer, keys


def effective_cost(base_sp, *, highboost=False, surcharge=None, reduction=0, resolved_sp=None):
    """The supported cost orders only; unknown combinations must be researched.

    resolved_sp represents an already verified skill condition (e.g. servants
    halve Mega, Super Down makes Symmetry free), never an SP refund/net cost.
    """
    values = [base_sp, reduction] + ([] if resolved_sp is None else [resolved_sp])
    if any(type(x) is not int or x < 0 for x in values):
        raise ValueError("SP values must be nonnegative integers")
    cost = base_sp if resolved_sp is None else resolved_sp
    if not highboost and surcharge is not None:
        raise ValueError("额外费用缺少高阶增强来源")
    if highboost:
        if type(surcharge) is not int or surcharge not in (0, 2):
            raise ValueError("需核对高阶增强的 SP 加耗")
        if cost and surcharge and reduction:
            raise ValueError("高阶增强加耗与减耗的先后顺序尚未核定")
        if cost:
            cost += surcharge
    return max(0, cost - reduction)


def self_points(parts, kind, expires="None"):
    """Read only unconditional, integral effects on the user of the skill."""
    amounts = [
        p["power"][0]
        for p in parts
        if p.get("skill_type") == kind
        and p.get("target_type") == "Self"
        and not any(p.get(k) for k in ("cond", "hit_condition", "target_condition"))
        and p.get("effect", {}).get("exitCond", "None") == expires
    ]
    if not amounts:
        return 0
    if len(amounts) != 1 or not 0 < amounts[0] <= 99 or int(amounts[0]) != amounts[0]:
        raise ValueError(f"无法确认 {kind} 的数值")
    return int(amounts[0])


def passive_points(card, timing, kind, expires="None"):
    return self_points(
        (
            p
            for entry in card.get("passives", [])
            if entry.get("timing") == timing
            and not entry.get("condition")
            and not entry.get("activ_rate")
            and not entry.get("card_form")
            for p in entry.get("parts", [])
        ),
        kind,
        expires,
    )


def team_boost(roster, catalog):
    """Only equipped, source-checked, unconditional team passives grant these rules."""
    required = ("HighBoost", "SpLimitOverwrite")
    equipped = (key for m in roster.values() for key in m.get("passive", []))
    sources = [
        catalog.skills[key]
        for key in equipped
        if any(p["skill_type"] in required for p in catalog.skills[key]["parts"])
    ]
    if not sources:
        return None, 0
    if len(sources) != 1:
        raise ValueError("高阶增强与 SP 上限的多重来源尚未核定")
    skill = sources[0]
    passive = skill["passive"]
    if (
        passive.get("timing") != "OnFirstBattleStart"
        or passive.get("activ_rate") != 0
        or passive.get("limit") != 0
        or passive.get("condition") != ""
        or any(skill.get(k) for k in ("cond", "card_form", "overwrite_cond"))
    ):
        raise ValueError("不能确认高阶增强为开场常驻被动")
    parts = [p for p in skill["parts"] if p["skill_type"] in required]
    if sorted(p["skill_type"] for p in parts) != list(required):
        raise ValueError("高阶增强与 SP 上限的组合尚未核定")
    for part in parts:
        if (
            part.get("target_type") != "AllyAll"
            or part.get("effect", {}).get("exitCond") != "Eternal"
            or any(part.get(k) != "" for k in ("cond", "hit_condition", "target_condition"))
        ):
            raise ValueError("不能确认高阶增强对全队常驻生效")
        if part["skill_type"] == "SpLimitOverwrite" and part.get("power") != [30, 0]:
            raise ValueError("高阶增强 SP 上限尚未核定")
    rules = catalog.read("define_values")
    extra = rules.get("HIGH_BOOST_INCREASE_SP") if isinstance(rules, dict) else None
    if type(extra) is not int or extra not in (0, 2):
        raise ValueError("请核对 define_values 的 HIGH_BOOST_INCREASE_SP")
    return extra, 30


def sp_rules(roster, catalog):
    """Return each actor's ordinary recovery cap and an optional SP surcharge."""
    extra, team_cap = team_boost(roster, catalog) if catalog else (None, 0)
    caps, fees = {}, {}
    for actor, member in roster.items():
        if not catalog:
            caps[actor] = integer(member.get("sp_cap", 20), "常规 SP 上限", 20, 99)
            fees[actor] = 2 if member.get("highboost") else None
            continue
        if "highboost" in member and member["highboost"] != (extra is not None):
            raise ValueError(f"{actor} 高阶增强与实际携带的全队常驻被动不符")
        card = catalog.styles[member["style"]]
        own = passive_points(card, "OnFirstBattleStart", "SpLimitOverwrite", "Eternal")
        if own and team_cap and team_cap != own:
            raise ValueError(f"{actor} SP 上限存在冲突")
        cap = team_cap or own or 20
        if integer(member.get("sp_cap", cap), "常规 SP 上限", 20, 99) != cap:
            raise ValueError(f"{actor} SP 上限与常驻被动不符")
        caps[actor], fees[actor] = cap, extra
    return caps, fees


def resource_limits(member, catalog):
    """Opening readings include turn one's effects. Do not infer an unknown EP balance."""
    card = catalog.styles[member["style"]] if catalog else {}
    if "ep" not in member:
        return
    ep = member["ep"]
    keys(ep, "start cap", "turn od od_cap")
    cap = integer(ep["cap"], "常规 EP 上限", 1, 99)
    integer(ep["start"], "开场 EP", 0, cap)
    integer(ep.get("od_cap", cap), "OD 中 EP 上限", cap, 99)
    integer(ep.get("turn", 0), "每回合自身 EP", 0, 99)
    integer(ep.get("od", 0), "开 OD 时自身 EP", 0, 99)
    if not catalog:
        return
    if ep.get("turn"):
        sources = [catalog.skills[k] for k in member.get("passive", [])]
        parts = (
            p
            for s in sources
            if s.get("passive")
            and s["passive"].get("timing") == "OnEveryTurn"
            and not s["passive"].get("condition")
            and not s["passive"].get("activ_rate")
            for p in s.get("parts", [])
        )
        if self_points(parts, "HealEp") != ep["turn"]:
            raise ValueError("自然回合 EP 缺少已携带的被动")
    if ep.get("od") and ep["od"] != passive_points(card, "OnOverdriveStart", "HealEp"):
        raise ValueError("开 OD 回复 EP 缺少风格被动")
    if ep.get("od_cap", cap) != cap and ep["od_cap"] != passive_points(
        card, "OnOverdriveStart", "EpLimitOverwrite", "OverDriveEnd"
    ):
        raise ValueError("OD 中 EP 上限与风格被动不符")
