"""Validate roster and skill provenance separately from proposed turn commands."""

import re
from collections import Counter

from .account import review_account
from .cost import resource_limits, self_points, sp_rules
from .files import integer, keys, label, text
from .panel import charm_slot, item_slot

CATEGORIES = ("support", "weak", "attack", "finish", "ordinary")
TARGETS = (
    "enemy",
    "self",
    "all",
    "front",
    "other",
    "ally",
    "other_front",
    "others",
    "front_others",
    "bench",
    "field",
    "none",
)


def slots(account, card):
    manual = account.get("skill_state", {}).get(card["label"] + "|slots")
    if manual is not None:
        return manual
    level = account.get("characters", {}).get(card["chara_label"], {}).get("reincarnation")
    extra = sum(level >= x for x in (1, 5, 10, 20)) if level is not None else 0
    return (
        3
        + extra
        + int(card["role"] == "Admiral")
        + int(account["styles"][card["label"]].get("blossomed") is True)
    )


def _sources(catalog, gear):
    roots = {}
    for sid, row in catalog.styles.items():
        for sk in row["skills"]:
            roots.setdefault(sk["label"], set()).add(sid)
    by_id = {r["id"]: k for k, r in catalog.skills.items()}
    for sid, row in catalog.styles.items():
        for group in row["ability_tree"]:
            for node in group["ability_list"]:
                key = by_id.get(node.get("skill"), "")
                if node["type"] == "Skill" and key.startswith(row["chara_label"]):
                    roots.setdefault(key, set()).add(sid)
    orbs = {}
    for k, item in gear.items():
        for sk in item.get("skill", []) or []:
            orbs.setdefault(sk["label"], set()).add(k)
    return roots, orbs


def _check_source(catalog, account, member, skill_id, roots, orbs):
    sid = member["style"]
    card = catalog.styles[sid]
    char = card["chara_label"]
    if skill_id not in catalog.skills:
        raise ValueError(f"{sid} 未找到技能 {skill_id}")
    raw = catalog.skills[skill_id]
    if raw.get("is_strval"):
        raise ValueError(f"{sid} {skill_id} 是技能内部分支，请携带原技能")
    if skill_id in orbs:
        unlocked = account.get("orb_activation", {})
        if not any(
            k in member.get("gear", []) or unlocked.get(char + "|" + k) is True for k in orbs[skill_id]
        ):
            raise ValueError(f"{sid} 未激活或装备对应宝玉 {skill_id}")
        return raw
    if skill_id.startswith(char + "Masterly"):
        if account.get("skill_state", {}).get(char + "|master") is not True:
            raise ValueError(f"{sid} 未确认大师技能")
        return raw
    family = re.sub(r"Ev\d+[a-z]*$", "", skill_id)
    if family not in catalog.skills:
        family = skill_id
    for source in sorted(roots.get(skill_id, set()) | roots.get(family, set())):
        own = account["styles"].get(source, {})
        other = catalog.styles[source]
        if not own.get("owned") or other["chara_label"] != char:
            continue
        if source != sid and raw["is_restricted"] and not other["generalize"]:
            continue
        if family != skill_id and not any(
            n.get("type") == "SkillEvolution" and n.get("skill") == catalog.skills[family]["id"]
            for group in other["ability_tree"]
            for n in group["ability_list"]
        ):
            continue
        return raw
    raise ValueError(f"{sid} 找不到已持有且可使用的技能来源 {skill_id}")


def extra_unlock(card, key):
    """Find explicit same-skill passive links instead of inferring from a status name."""
    for step in card.get("limit_break", {}).get("bonus_per_level", []):
        for passive in step["bonus"]:
            parts = passive.get("parts", [])
            for part in parts:
                if part.get("skill_type") != "AdditionalHitOnSpecifiedSkill" or not part.get("sv"):
                    continue
                if any(
                    isinstance(v, dict) and v.get("label") == key for v in part.get("strval") or []
                ) and any(
                    v.get("label") == part["sv"]
                    and v["skill_type"] == "AdditionalTurn"
                    and v["target_type"] == "Self"
                    for v in parts
                ):
                    return step["step"]
    return None


def all_sp_attack(raw):
    """Validate the shared cost, never infer the selected branch or its damage."""

    def direct(skill):
        parts = skill.get("parts")
        return (
            isinstance(parts, list)
            and len(parts) == 1
            and isinstance(parts[0], dict)
            and parts[0].get("skill_type") == "AttackBySp"
            and parts[0].get("target_type", skill["target_type"]) == skill["target_type"]
            and not any(parts[0].get(k) for k in ("cond", "target_condition", "hit_condition"))
        )

    if raw.get("consume_type") != "Sp" or raw.get("sp_cost") != -1:
        return False
    if direct(raw):
        return True
    parts = raw.get("parts")
    if not isinstance(parts, list) or len(parts) != 1 or not isinstance(parts[0], dict):
        return False
    part = parts[0]
    choices = part.get("strval")
    if (
        part.get("skill_type") != "SkillCondition"
        or not isinstance(part.get("cond"), str)
        or not part["cond"].strip()
        or part.get("target_type") != raw["target_type"]
        or part.get("target_condition")
        or part.get("hit_condition")
        or not isinstance(choices, list)
        or len(choices) != 2
    ):
        return False
    shared = ("sp_cost", "consume_type", "target_type", "hit_count", "use_count", "interval_turn")
    if any(not isinstance(c, dict) or type(c.get("id")) is not int for c in choices):
        return False
    if choices[0]["id"] == choices[1]["id"]:
        return False
    return all(
        choice.get("is_strval") is True
        and choice.get("passive") is None
        and not choice.get("cond")
        and all(choice.get(k) == raw[k] for k in shared)
        and direct(choice)
        for choice in choices
    )


def _check_raw(sid, key, sk, raw, card, breakthrough):
    resource = sk.get("resource", "sp")
    if raw.get("passive") is not None or raw.get("consume_type") != {"ep": "Ep", "sp": "Sp"}[resource]:
        raise ValueError(f"{sid} {key} 需核对主动技能及资源类型")
    if sk["cost"] == "all":
        if not all_sp_attack(raw):
            raise ValueError(f"{sid} {key} 没有全 SP 攻击依据")
    elif sk["cost"] != raw["sp_cost"]:
        raise ValueError(f"{sid} {key} 原始 {resource.upper()} 应为 {raw['sp_cost']}")
    if "gain_ep" in sk and sk["gain_ep"] != self_points(raw["parts"], "HealEp"):
        raise ValueError(f"{key} 自身 EP 回复与原表不符")
    interval = integer(raw.get("interval_turn", 0), "原表冷却回合数", 0, 99)
    if sk.get("cooldown", 0) < interval:
        raise ValueError(f"{sid} {key} 的冷却不能低于原表 CT {interval}")
    count = raw["use_count"]
    limit = max(map(abs, count)) if isinstance(count, list) and count else count
    if type(limit) is not int:
        raise ValueError(f"{key} 次数结构未知")
    if limit >= 0 and sk.get("uses", 10**6) > limit:
        raise ValueError(f"{sid} {key} 未设置合法次数上限 {limit}")
    permissible = {
        "Single": {"enemy"},
        "All": {"enemy"},
        "Self": {"self"},
        "AllyAll": {"all"},
        "AllyFront": {"front"},
        "AllySingle": {"ally", "other", "other_front"},
        "AllySingleWithoutSelf": {"other", "other_front"},
        "AllyAllWithoutSelf": {"others"},
        "AllyFrontWithoutSelf": {"front_others"},
        "AllySub": {"bench"},
        "Field": {"field"},
        "None": {"none"},
    }
    if sk["target"] not in permissible.get(raw.get("target_type"), set()):
        raise ValueError(f"{sid} {key} 目标不符合 {raw.get('target_type')}")
    if raw.get("hit_count", -1) < 1 and sk.get("hits", 0) > 0:
        raise ValueError(f"{sid} {key} 不能按主动攻击回收 OD")
    if sk.get("extra"):
        targets = {
            p["target_type"] for p in raw.get("parts", []) if p["skill_type"] == "AdditionalTurn"
        }
        scope = {"self": {"Self"}, "front": {"AllyFront"}, "pair": {"Self", "AllySingleWithoutSelf"}}
        unlock = extra_unlock(card, key) if sk["extra"] == "self" else None
        if not scope[sk["extra"]] <= targets and unlock is not None:
            if breakthrough < unlock:
                raise ValueError(f"{sid} 的 {key} 追加需要 {unlock} 突")
        elif not scope[sk["extra"]] <= targets and not sk.get("basis"):
            raise ValueError(f"{sid} {key} 的追加需要条件分支依据")
    if sk.get("hits", 0) > max(0, raw["hit_count"]) and not sk.get("basis"):
        raise ValueError(f"{sid} {key} 需要写明额外段数的依据")


def check_party(plan, account, catalog=None):
    """Keep the public inventory return value while also checking the SP rules."""
    return checked_loadout(plan, account, catalog)[0]


def checked_loadout(plan, account, catalog=None):
    stock = review_account(account, catalog.styles if catalog else None)
    roster = plan["members"]
    if not isinstance(roster, dict) or len(roster) != 6:
        raise ValueError("需要六名不同角色")
    if not catalog and plan.get("demo") is not True:
        raise ValueError("实际排轴需要 --data 指向原表目录")
    if catalog and plan.get("demo"):
        raise ValueError("演示不能与实表混用")
    equipment = catalog.gear() if catalog else {}
    roots, orbs = _sources(catalog, equipment) if catalog else ({}, {})
    names = set()
    char_ids = set()
    gear_used = Counter()
    for actor, member in roster.items():
        label(actor)
        keys(
            member,
            "name style sp skills",
            "style_name kit gear reduction highboost dp passive sp_cap ep",
        )
        names.add(text(member["name"], "角色名", 32))
        sid = label(member["style"])
        integer(member["sp"], "开场 SP", 0, 99)
        if "dp" in member:
            integer(member["dp"], "开局 DP", 1, 999999)
        if "kit" in member:
            text(member["kit"], "装备说明", 400)
        if "style_name" in member:
            text(member["style_name"], "风格名称", 80)
        integer(member.get("reduction", 0), "减耗", 0, 20)
        if type(member.get("highboost", False)) is not bool:
            raise ValueError("高阶增强需用布尔值")
        owned = account["styles"].get(sid, {})
        if not owned.get("owned"):
            raise ValueError(f"{actor} 未持有 {sid}")
        if owned.get("breakthrough") is None:
            raise ValueError(f"{actor} 突破数未知")
        if not isinstance(member.get("gear", []), list):
            raise ValueError("装备应为数组")
        gear_used.update(label(k) for k in member.get("gear", []))
        if catalog:
            assigned = Counter()
            capacity = 0
            for gear_id in member.get("gear", []):
                full, tagged, amount = gear_id.partition("@")
                if full not in equipment:
                    raise ValueError(f"{actor} 未知装备 {gear_id}")
                gear = equipment[full]
                slot = item_slot(gear)
                if slot == "booster":
                    capacity = gear["max_slot"]
                if slot == "soul" and full != "Acc.Soul." + sid:
                    raise ValueError(f"{actor} 魂与风格不符")
                if (
                    full.startswith("Acc.COrb.")
                    and full != "Acc.COrb." + catalog.styles[sid]["chara_label"] + "01"
                ):
                    raise ValueError(f"{actor} 遗能宝玉角色不符")
                if slot == "charm":
                    slot = charm_slot(gear, amount if tagged else None)
                elif tagged:
                    raise ValueError("仅吊饰支持 @实际属性值")
                assigned[slot] += 1
            if assigned["chip"] > capacity:
                raise ValueError(f"{actor} 芯片超过增幅器槽数")
            if any(n > 1 for slot, n in assigned.items() if slot != "chip"):
                raise ValueError(f"{actor} 同一装备槽重复")
        skills = member["skills"]
        if not isinstance(skills, dict):
            raise ValueError("技能栏格式无效")
        passive = member.get("passive", [])
        if (
            not isinstance(passive, list)
            or len(set(passive)) != len(passive)
            or set(passive) & set(skills)
        ):
            raise ValueError("被动技能重复或格式不符")
        char_ids.add(catalog.styles[sid]["chara_label"] if catalog else sid)
        if catalog:
            if len(skills) + len(passive) > slots(account, catalog.styles[sid]):
                raise ValueError(f"{actor} 技能格不足或未登记")
            for key in passive:
                raw = _check_source(catalog, account, member, key, roots, orbs)
                if raw.get("passive") is None:
                    raise ValueError(f"{key} 不是被动")
        resource_limits(member, catalog)
        for key, sk in skills.items():
            if label(key) == "normal":
                raise ValueError("normal 保留给普攻")
            keys(
                sk,
                "name cost kind target",
                "hits uses cooldown effect od extra refund basis resource gain_ep",
            )
            text(sk["name"], "技能名", 80)
            if sk["kind"] not in CATEGORIES or sk["target"] not in TARGETS:
                raise ValueError(f"{key} 类别或目标不支持")
            resource = sk.get("resource", "sp")
            if resource not in ("ep", "sp"):
                raise ValueError(f"{key} 暂不支持这种资源类型")
            if resource == "ep" or "gain_ep" in sk:
                if "ep" not in member:
                    raise ValueError(f"{actor} 缺少开场 EP 与上限")
            if "gain_ep" in sk:
                integer(sk["gain_ep"], "技能回复 EP", 1, 99)
            if not (sk["cost"] == "all" and resource == "sp"):
                integer(sk["cost"], resource.upper(), 0, 99)
            integer(sk.get("hits", 0), "命中段数", 0, 600)
            if "uses" in sk:
                integer(sk["uses"], "使用上限", 1, 99)
            integer(sk.get("cooldown", 0), "冷却", 0, 99)
            integer(sk.get("od", 0), "固定回复 OD", 0, 50000)
            if "effect" in sk and type(sk["effect"]) is not bool:
                raise ValueError("effect 应为布尔值")
            if "basis" in sk:
                text(sk["basis"], "技能依据", 300)
            if "extra" in sk and sk["extra"] not in ("self", "front", "pair"):
                raise ValueError("追加对象未知")
            if "refund" in sk:
                r = sk["refund"]
                keys(r, "to value", "cap")
                if r["to"] not in ("self", "target", "others", "front", "all"):
                    raise ValueError("回复对象未知")
                integer(r["value"], "SP 回复", 1, 99)
                if "cap" in r:
                    integer(r["cap"], "回复上限", 1, 99)
            if catalog:
                raw = _check_source(catalog, account, member, key, roots, orbs)
                _check_raw(sid, key, sk, raw, catalog.styles[sid], owned["breakthrough"])
    if len(names) != 6 or len(char_ids) != 6:
        raise ValueError("队员重复，请检查角色与名字")
    for key, n in gear_used.items():
        if stock[key] < n:
            raise ValueError(f"装备 {key} 需要 {n} 件，仅有 {stock[key]} 件")
    caps, fees = sp_rules(roster, catalog)
    return gear_used, caps, fees
