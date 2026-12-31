"""Shared +slot definitions; percentages are battle modifiers, not panel stats.

HP/DP limits are storage guards. Critical-rate input uses displayed percentage
points (0.4 means +0.4%), not a fraction or a critical-damage multiplier.
"""

import math
from fractions import Fraction

OPTION_RULES = {
    k: dict(
        label=label, unit="flat", family="six", minimum=1, maximum=3, step=1, default=3, integer=True
    )
    for k, label in [
        ("str", "力量"),
        ("dex", "灵巧"),
        ("con", "体力"),
        ("spr", "精神"),
        ("wis", "智力"),
        ("luk", "运气"),
    ]
}
OPTION_RULES.update(
    {
        k: dict(
            label=k.upper(),
            unit="flat",
            family=k,
            minimum=1,
            maximum=999,
            step=1,
            default=None,
            integer=True,
        )
        for k in ("dp", "hp")
    }
)
OPTION_RULES["critical_rate"] = dict(
    label="暴击率",
    unit="percent",
    family="critical_rate",
    minimum=0,
    minimum_exclusive=True,
    maximum=100,
    step="any",
    default=None,
    integer=False,
)


def validate_option(stat, value, *, pending=False, zero_six=False):
    if stat not in OPTION_RULES:
        raise ValueError("请选择＋格的实际属性。")
    if value is None and pending:
        return
    rule = OPTION_RULES[stat]
    if rule["integer"]:
        low = 0 if zero_six and rule["family"] == "six" else rule["minimum"]
        valid = type(value) is int and low <= value <= rule["maximum"]
    else:
        valid = type(value) in (int, float) and 0 < value <= rule["maximum"] and math.isfinite(value)
    if not valid:
        raise ValueError("六项属性填 1–3；DP／HP 填实际整数；暴击率填百分比数值（如 0.4 表示 0.4%）。")


def modifier_summary(full, base):
    before = base["battle_modifiers"]
    after = full["battle_modifiers"]
    delta = {k: float(Fraction(str(after[k])) - Fraction(str(before[k]))) for k in after}
    return dict(
        base_battle_modifiers=before, option_battle_modifiers=delta, total_battle_modifiers=after
    )


def modifier_text(equipment):
    value = equipment["battle_modifiers"]["critical_rate_pct"]
    return ["暴击率加成＋" + format(value, ".15g") + "%"] if value else []
