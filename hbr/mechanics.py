"""Conditional attack, buff and effective-hit arithmetic, independent of any lineup."""

from fractions import Fraction
from math import ceil, floor

from .files import integer


def require_ready(remaining, name, turn, phase):
    """Check before any action. A later bonus window may move the date forward."""
    if remaining:
        message = f"{name} 冷却未结束，还需经过 {remaining} 次有效行动"
        if phase == "natural":
            message += f"，只走自然回合时最早 T{turn + remaining} 可用"
        raise ValueError(message)


def advance_cooldowns(cooldowns, phase, actors, used):
    """Finish one player window. The cast itself never ticks its new CT."""
    for pair in tuple(cooldowns):
        if phase == "natural" or pair[0] in actors:
            cooldowns[pair] -= 1
            if not cooldowns[pair]:
                del cooldowns[pair]
    for pair, ct in used.items():
        if integer(ct, "冷却回合数", 0, 99):
            cooldowns[pair] = ct


def skill_power(part, level, stat, jewel, border):
    integer(level, "等级", 1, 99)
    integer(jewel, "宝珠", 0, 9)
    if part["diff_for_max"] <= 0:
        raise ValueError("技能上限不支持")
    delta = stat - border
    limit = part["diff_for_max"]
    low, high = part["power"]
    g_low, g_high = part["growth"]
    base_low, base_high = low * (1 + g_low * (level - 1)), high * (1 + g_high * (level - 1))
    if delta < 0:
        base = max(1, base_low * (1 + delta / limit))
    elif delta < limit:
        base = base_low + (base_high - base_low) * delta / limit
    else:
        base = base_high * (1 + 0.0025 * (delta - limit))
    jewel_limit = limit + 20 * jewel
    bonus = (
        low * (1 + delta / jewel_limit)
        if delta < 0
        else low + (high - low) * min(1, delta / jewel_limit)
    )
    return floor(100 * (base + max(0, bonus) * jewel * 0.02)) / 100


def buff(part, level, wisdom, jewel=0):
    integer(level, "等级", 1, 99)
    integer(jewel, "宝珠", 0, 9)
    if (
        not part["parameters"]["wis"] == sum(part["parameters"].values()) == 1
        or part["diff_for_max"] <= 0
    ):
        raise ValueError("只支持纯智力参照的强化")
    low, high = part["power"]
    g_low, g_high = part["growth"]
    limit = part["diff_for_max"]
    scaled_low, scaled_high = low * (1 + g_low * (level - 1)), high * (1 + g_high * (level - 1))
    if wisdom >= limit:
        base = scaled_high * (1 + (wisdom - limit) * 0.0002)
    else:
        base = scaled_low + (scaled_high - scaled_low) * wisdom / limit
    jewel_base = low + (high - low) * min(1, wisdom / (limit + 60 * jewel))
    return base + jewel_base * 0.04 * jewel


def incoming(
    *,
    con,
    spr,
    morale,
    single,
    enemy_power,
    border,
    rate,
    attack_buff=0,
    mitigation=(),
    roll=1.10,
    hit_count=1,
):
    """Upper-envelope estimate for the supported 108-style enemy power curve."""
    integer(morale, "士气", 0, 10)
    integer(hit_count, "段数", 1, 100)
    if type(single) is not bool:
        raise ValueError("必须注明单体或全体")
    if not all(0 < m <= 1 for m in mitigation):
        raise ValueError("减伤乘数应在 (0,1] 内")
    defense = ((2 * con + spr) if single else (con + 2 * spr)) / 3 + 5 * morale
    power = enemy_power * (1 + 4 * max(0, border - defense) / 1000)
    power *= rate * (1 + attack_buff) * roll
    for m in mitigation:
        power *= m
    return ceil(power) + hit_count - 1


def hit_points(base, landed, *, native=None, drive=None, support=0):
    """Use integer hundredths of OD. A Drive curve is (low, high, start, end)."""
    integer(landed, "有效段数", 0, 600)
    integer(base, "每击 OD 百分点的百分之一", 0, 10000)
    rate = Fraction(str(support))
    if drive is not None:
        low, high, start, end = map(lambda n: Fraction(str(n)), drive)
        if not 0 <= low <= high or not start < end:
            raise ValueError("耳环曲线无效")
        pos = min(end, max(start, integer(native, "原始段数", 1, 100)))
        rate += low + (high - low) * (pos - start) / (end - start)
    if rate < 0:
        raise ValueError("OD 修正无效")
    return floor(base * (1 + rate)) * landed
