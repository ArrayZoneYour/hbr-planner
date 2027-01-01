"""Panel, accessory, support and growth arithmetic with explicit catalogs."""

import math
from collections import Counter
from fractions import Fraction

from .accessory_options import validate_option
from .level_growth import white_panel

SIX = ("str", "dex", "con", "spr", "wis", "luk")
STATS = SIX + ("dp", "hp", "sp")
TYPES = dict(
    Power="str",
    Dexterity="dex",
    Toughness="con",
    Spirit="spr",
    Wisdom="wis",
    Luck="luk",
    Dp="dp",
    Hp="hp",
    Sp="sp",
)
ROLE_TEST = {
    "Is" + r + "()": r
    for r in (
        "Attacker",
        "Breaker",
        "Blaster",
        "Healer",
        "Buffer",
        "Debuffer",
        "Defender",
        "Admiral",
    )
}


def zero():
    return dict.fromkeys(STATS, 0)


def add(a, b):
    return {k: a.get(k, 0) + b.get(k, 0) for k in STATS}


def ceil_ratio(base, percent, flat=0):
    return math.ceil(Fraction(str(base)) * (100 + Fraction(str(percent))) / 100) + flat


def naked(
    style_id, lb, *, styles, base, trained, orb_trained, blossomed, common=None, extra_ratio=None
):
    """base includes level/reincarnation/latent flat; common includes title bonuses.
    Percent bonuses only multiply base+common, never equipment or support.
    lb increases SIX stats only, not DP or HP. All inputs must be explicit.
    orb_trained is independent of non-orb training; all flags are explicit.
    """
    s = styles[style_id]
    maxlb = {"SS": 4, "SSR": 4, "S": 10, "A": 20}[s["tier"]]
    if type(lb) is not int or not 0 <= lb <= maxlb:
        raise ValueError("invalid breakthrough")
    if base is None:
        raise ValueError("explicit base panel required")
    common = common or {}
    extra_ratio = extra_ratio or {}
    ratio = {
        k: s["base_param"][k]
        + (s["limit_break"]["stat_up_per_level"] * lb if k in SIX else 0)
        + extra_ratio.get(k, 0)
        + (10 if blossomed and k in SIX else 0)
        for k in STATS
    }
    flat = zero()
    if trained:
        for group in s["ability_tree"]:
            if not orb_trained and (
                "Hoju" in group.get("label", "") or group.get("name") == "宝珠強化"
            ):
                continue
            for node in group["ability_list"]:
                if not node.get("is_exclusive"):
                    continue
                targets = SIX if node["type"] == "ParamAll" else [TYPES.get(node["type"])]
                for k in targets:
                    if k not in STATS:
                        continue
                    if node["value_type"] == "Ratio":
                        ratio[k] += node["value"][0]
                    elif node["value_type"] == "Addition":
                        flat[k] += node["value"][0]
    panel = {k: ceil_ratio(base.get(k, 0) + common.get(k, 0), ratio[k], flat[k]) for k in STATS}
    return {"panel": panel, "base": base, "common": common, "ratio_percent": ratio, "flat": flat}


def owned_common(style_id, owned, *, styles):
    """Only reviewed owned styles; full training is a PLAN, not an observation."""
    char = styles[style_id]["chara_label"]
    flat = zero()
    ratio = zero()
    sources = []
    for sid, record in owned.items():
        if record.get("owned") is not True:
            continue
        s = styles[sid]
        if s["chara_label"] != char:
            continue
        sources.append(sid)
        for group in s["ability_tree"]:
            for n in group["ability_list"]:
                if (
                    not n.get("is_exclusive")
                    and n["value_type"] == "RealNumber"
                    and n["type"] in TYPES
                ):
                    flat[TYPES[n["type"]]] += n["value"][0]
        for step in s["limit_break"]["bonus_per_level"]:
            if record.get("breakthrough") is None or step["step"] > record["breakthrough"]:
                continue
            for n in step["bonus"]:
                if n.get("type") == "ParamAllOtherCard" and sid != style_id:
                    for k in SIX:
                        ratio[k] += n["value"][0]
                elif n.get("type") in TYPES and n.get("value_type") == "RealNumber":
                    flat[TYPES[n["type"]]] += n["value"][0]
    return flat, ratio, sources


def item_slot(item):
    if item["kind"] == "boosters":
        return "booster"
    if item["kind"] == "chips":
        return "chip"
    part = item["label"].split(".")[1]
    for prefix in ("Ring", "Earring", "Bracelet", "Necklace", "Soul", "Charm", "COrb", "Orb"):
        if part.startswith(prefix):
            return "orb" if prefix in ("Orb", "COrb") else prefix.lower()
    raise ValueError("unknown accessory slot " + item["label"])


def charm_slot(item, suffix=None):
    """Different stats can coexist. Higher grades still use the same stat slot."""
    fixed, groups = item.get("effects", []), item.get("rng_eff", [])
    if groups and (len(groups) != 1 or fixed):
        raise ValueError("吊饰随机属性结构未知")
    if not groups and len(fixed) != 1:
        raise ValueError("吊饰固定属性结构未知")
    choices = groups[0] if groups else fixed
    stats, amounts = set(), set()
    for effect in choices:
        stat = TYPES.get(effect.get("type"))
        values = effect.get("value")
        if (
            stat not in SIX
            or effect.get("condition")
            or effect.get("value_type") != "RealNumber"
            or not isinstance(values, list)
            or not values
            or type(values[0]) is not int
            or values[0] < 0
        ):
            raise ValueError("吊饰属性或数值未知")
        stats.add(stat)
        amounts.add(str(values[0]))
    if len(stats) != 1 or len(amounts) != len(choices):
        raise ValueError("吊饰属性不唯一或数值重复")
    if suffix is not None and suffix not in amounts:
        raise ValueError("吊饰需填写该款的实际属性值")
    return "charm:" + stats.pop()


def equipment_from_catalog(style_id, loadout, *, styles, catalog):
    """Use only explicit public tables; battle passives stay separate."""
    s = styles[style_id]
    panel = zero()
    effects = []
    notes = []
    usage = Counter()
    slots = Counter()
    chipcount = 0
    chipcap = 0
    socketcap = 0
    critical = Fraction(0)
    for spec in loadout:
        label = spec["id"]
        item = catalog[label]
        slot = item_slot(item)
        usage[label] += 1
        if slot == "chip":
            chipcount += 1
        elif slot == "charm":
            slots[charm_slot(item)] += 1
        else:
            slots[slot] += 1
        if slot == "booster":
            chipcap = item["max_slot"]
        if slot == "soul":
            if label != "Acc.Soul." + style_id:
                raise ValueError("soul belongs to another style")
            level = spec.get("soul_level", 0)
            if type(level) is not int or not 0 <= level <= 5:
                raise ValueError("soul level outside0..5")
            for k in SIX:
                panel[k] += 5 + 4 * level
        if label.startswith("Acc.COrb.") and label != "Acc.COrb." + s["chara_label"] + "01":
            raise ValueError("relic belongs to another character")
        all_effects = list(item.get("effects", []))
        rolls = spec.get("rolls", [])
        groups = item.get("rng_eff", [])
        if len(rolls) != len(groups):
            raise ValueError(label + ": select every random-effect group explicitly")
        for i, choice in enumerate(rolls):
            if type(choice) is not int or not 0 <= choice < len(groups[i]):
                raise ValueError("invalid item roll")
            all_effects.append(groups[i][choice])
        for e in all_effects:
            cond = e.get("condition", "")
            if cond:
                if cond not in ROLE_TEST:
                    raise ValueError("unresolved equipment condition " + cond)
                if ROLE_TEST[cond] != s["role"]:
                    notes.append(label + ": " + cond + " inactive")
                    continue
            k = TYPES.get(e["type"])
            if k:
                if e["value_type"] not in ("Addition", "RealNumber"):
                    raise ValueError("unsupported equipment ratio")
                panel[k] += e["value"][0]
            elif e["type"] == "CriticalRate":
                # Master-data values 20/40/60 are displayed as 0.2/0.4/0.6%.
                if e["value_type"] != "Ratio":
                    raise ValueError("unsupported critical-rate unit")
                critical += Fraction(str(e["value"][0])) / 100
            elif isinstance(e.get("skill"), dict):
                effects.append(e["skill"])
            else:
                notes.append(label + ": unmodeled effect " + e["type"])
        gems = spec.get("gems", [])
        cap = (
            item.get("max_lv", 0)
            if slot in ("ring", "earring", "bracelet", "necklace", "soul")
            else 0
        )
        socketcap += cap
        if len(gems) > cap:
            raise ValueError("too many accessory options")
        for gem in gems:
            k = gem["stat"]
            v = gem["value"]
            validate_option(k, v, zero_six=True)
            if k == "critical_rate":
                critical += Fraction(str(v))
            else:
                panel[k] += v
    if any(n > 1 for n in slots.values()):
        raise ValueError("duplicate equipment slot")
    if chipcount > chipcap:
        raise ValueError("more chips than booster sockets")
    return {
        "panel": panel,
        "battle_effects": effects,
        "battle_modifiers": {"critical_rate_pct": float(critical)},
        "notes": notes,
        "item_usage": dict(usage),
        "option_slots": socketcap,
    }


def support_elements_compatible(main, sub):
    # An empty element list denotes neutral, not an incompatible missing value.
    a, b = set(main["elements"]), set(sub["elements"])
    return bool((not a and not b) or a & b or "Void" in a or "Void" in b)


def support_contribution(support_naked):
    # No gear from support; SP is a resource, not a transferred panel stat.
    return {k: math.ceil(Fraction(str(support_naked[k])) / 10) for k in SIX + ("dp", "hp")}


def support(main_style, support_style, support_naked, *, styles):
    m = styles[main_style]
    s = styles[support_style]
    if m["chara_label"] == s["chara_label"]:
        raise ValueError("same character support")
    if not support_elements_compatible(m, s):
        raise ValueError("support element mismatch")
    stats = support_contribution(support_naked)
    return {"panel": stats, "resonance_allowed": m["tier"] == "SSR", "support_style": support_style}


def derived_panel(naked_panel, gear, support_panel=None, battle_bonus=None):
    menu = add(add(naked_panel, gear), support_panel or {})
    return {"menu": menu, "battle": add(menu, battle_bonus or {})}


def ensure_stock(loadouts, stock):
    count = Counter()
    for items in loadouts:
        count.update(x["instance"] for x in items if x.get("instance"))
    if any(v > 1 for v in count.values()):
        raise ValueError("same equipment instance assigned twice")
    demand = Counter(x["id"] for items in loadouts for x in items)
    for key, v in demand.items():
        if type(stock.get(key)) is not int or stock[key] < v:
            raise ValueError("unverified/insufficient stock: " + key)
    return dict(demand)


def skill_max(skill):
    level = skill.get("max_level")
    if type(level) is not int or level < 1:
        raise ValueError("missing skill maximum")
    return level


def weighted(panel, target):
    if target == "survival":
        return (2 * panel["con"] + panel["spr"]) / 3
    if target == "dp":
        return (panel["str"] + 2 * panel["dex"]) / 3
    if target == "hp":
        return (2 * panel["str"] + panel["dex"]) / 3
    if target == "debuff":
        return (panel["wis"] + panel["luk"]) / 2
    return panel[target]


def title_bonus(rank):
    if type(rank) is not int or not 1 <= rank <= 15:
        raise ValueError("称号等级需在 1–15 之间")
    result = zero()
    for n in range(2, rank + 1):
        if n in (5, 9, 14, 15):
            result["dp"] += 50
        elif n != 10:
            for k in SIX:
                result[k] += 1
    return result


def estimate(style_id, account, styles, characters, *, all_nodes=False):
    """Estimate a range endpoint, never infer unrecorded training as an observed stat."""
    owned = account["styles"]
    rec = owned[style_id]
    if rec.get("owned") is not True:
        raise ValueError("未登记持有")
    cid = styles[style_id]["chara_label"]
    growth = account["characters"][cid]
    if rec.get("style_level") is None or growth.get("level") is None:
        raise ValueError("请填写角色等级和风格等级")
    level = min(200, growth["level"] + rec["style_level"])
    base = white_panel(characters[cid], level, growth.get("reincarnation"))
    if "latent_nodes" in rec and "latent_levels" in rec:
        raise ValueError("潜能输入单位冲突")
    nodes = rec.get("latent_nodes", {})
    if not all(type(n) is int and 0 <= n <= 15 for n in nodes.values()):
        raise ValueError("潜能节点等级需为 0–15")
    latent = rec.get("latent_levels", {k: 2 * v for k, v in nodes.items()})
    if not set(latent) <= set(SIX) or not all(
        type(v) is int and 0 <= v <= 100 for v in latent.values()
    ):
        raise ValueError("请核对潜能数值")
    base = add(base, latent)
    fixed, percent, used = (
        owned_common(style_id, owned, styles=styles) if all_nodes else (zero(), zero(), [])
    )
    common = add(fixed, title_bonus(growth.get("title_rank")))
    known = rec.get("blossomed")
    result = naked(
        style_id,
        rec["breakthrough"],
        styles=styles,
        base=base,
        common=common,
        extra_ratio=percent,
        trained=all_nodes,
        orb_trained=all_nodes and rec.get("orb_complete") is not False,
        blossomed=known is True,
    )
    assumptions = ["仅裸装含已填潜能，不含装备、战斗加成与支援。"]
    assumptions.append(
        "假定已持有的风格均满训练，已标未完成的当前风格宝珠树除外。"
        if all_nodes
        else "未计入能力树、共通能力和跨风格突破加成。"
    )
    if known is None:
        assumptions.append("开花未知，未计加成。")
    if not latent:
        assumptions.append("潜能未填，未计加成。")
    return dict(result, sources=used, assumptions=assumptions)
