"""Check SP and EP costs and their unconditional sources."""

from .files import integer, keys


def effective_cost(base_sp, *, highboost=False, reduction=0, resolved_sp=None):
    """The supported cost orders only; unknown combinations must be researched.

    resolved_sp represents an already verified skill condition (e.g. servants
    halve Mega, Super Down makes Symmetry free), never an SP refund/net cost.
    """
    values = [base_sp, reduction] + ([] if resolved_sp is None else [resolved_sp])
    if any(type(x) is not int or x < 0 for x in values):
        raise ValueError("SP values must be nonnegative integers")
    if highboost and reduction:
        raise ValueError("HighBoost plus reduction order is not covered")
    cost = base_sp if resolved_sp is None else resolved_sp
    if highboost and cost > 0:
        cost += 2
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


def resource_limits(member, catalog):
    """Opening readings include turn one's effects. Do not infer an unknown EP balance."""
    card = catalog.styles[member["style"]] if catalog else {}
    sp_cap = integer(member.get("sp_cap", 20), "常规 SP 上限", 20, 99)
    if (
        catalog
        and sp_cap != 20
        and sp_cap != passive_points(card, "OnFirstBattleStart", "SpLimitOverwrite", "Eternal")
    ):
        raise ValueError("SP 上限缺少本风格的常驻被动")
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
