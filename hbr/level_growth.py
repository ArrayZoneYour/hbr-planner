"""Level growth before style percentages; positive ties round upward.

The published white-stat implementation uses round((max-min)*(Lv-1)/199)
and adds the level-one value. Use rational arithmetic, not Python's bankers
rounding or a float floor. Account common/latent/gear values do not belong here.
"""

import math
from fractions import Fraction

SIX = ("str", "dex", "con", "spr", "wis", "luk")
MEASURED = SIX + ("dp", "hp")
SOURCES = {
    "level_growth": "https://github.com/RoyWu0922/hbr_calc_web/blob/main/src/engine/whiteStats.ts",
    "hp_dp_rounding": "https://gacha-data.com/heaven-burns-red/stat_calc/",
}


def positive_round(value):
    value = Fraction(value)
    if value < 0:
        raise ValueError("等级基础值不能为负。")
    return math.floor(value + Fraction(1, 2))


def white_panel(character, effective_level, reincarnation):
    if type(effective_level) is not int or not 1 <= effective_level <= 200:
        raise ValueError("角色等级＋形态等级需在 1–200 范围内。")
    if type(reincarnation) is not int or not 0 <= reincarnation <= 20:
        raise ValueError("转生次数需为 0–20 的整数。")
    params = character["base_param"]
    if params["level"] != [1, 200]:
        raise ValueError("基础成长数据的等级端点不匹配。")
    result = {}
    for k in MEASURED:
        low, high = params[k]
        if type(low) is not int or type(high) is not int or high < low:
            raise ValueError("基础成长数据无效。")
        result[k] = low + positive_round(Fraction((high - low) * (effective_level - 1), 199))
        if k in SIX:
            result[k] += reincarnation
    return result
