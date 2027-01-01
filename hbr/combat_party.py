"""Find and rebuild ordinary EX parties from skills, formation-independent stats and inventory."""

from collections import Counter
from dataclasses import dataclass

from .abilities import bind, element, require, whole
from .ex_candidates import options
from .ex_gear import effects, event_bonus
from .ex_roles import passives
from .files import keys, label
from .loadout import slots
from .panel import (
    SIX,
    TYPES,
    add,
    equipment_from_catalog,
    support,
    support_elements_compatible,
    zero,
)

# Do not let automatic commands, a forced repeat, an altered resource or a
# changed turn order masquerade as a conventional one-action style.
OPTIONAL = {
    "BorderRefPDownByAdmiral",
    "EpLimitOverwrite",
    "HealEp",
    "SkillLimitCountUp",
    "AttackUp",
    "CriticalRateUp",
    "CriticalDamageUp",
    "DefenseUp",
    "DefenseDown",
    "GiveAttackBuffUp",
    "GiveDefenseDebuffUp",
    "GiveHealUp",
    "OverDrivePointUp",
    "DamageUpByOverDrive",
    "DamageRateUp",
    "BuffCharge",
    "TokenSet",
    "HealDpRate",
    "HealSp",
    "ReduceSp",
    "Zone",
    "ZoneUpEternal",
    "AttackUpPerToken",
    "DebuffGuard",
    "LightMark",
    "ThunderMark",
    "FireMark",
    "IceMark",
    "DarkMark",
    "Morale",
    "TokenSetByAttacking",
    "TokenSetByAttacked",
    "RemoveSpecialStatus",
    "DamageRateUpPerToken",
    "ReviveDpRate",
    "IgnoreEShieldElement",
}


@dataclass
class Member:
    style: str
    card: dict
    lb: int
    skills: dict
    capacity: int
    flash: int
    omitted: list
    gauge: str | None
    mark: str | None
    reduction: int
    guard: int
    bonuses: tuple

    @property
    def char(self):
        return self.card["chara_label"]


@dataclass
class Kit:
    member: Member
    panel: dict
    support: str | None
    refs: list
    gear: list
    item_effects: list
    skills: dict
    resonance: Counter

    @property
    def profile(self):
        return self.member

    @property
    def loadout(self):
        return self.gear

    @property
    def style(self):
        return self.member.style


def traits(card, lb):
    gain = 0
    skipped = set()
    bonuses = []
    require(card["role"] != "Rider", "尚未模拟该风格的特殊指令")
    admiral = card["role"] == "Admiral"
    attribute = card["elements"][0] if len(card["elements"]) == 1 else None
    gauge = mark = None
    reduction = guard = 0
    for entry in passives(card, lb):
        require(entry.get("parts"), "尚未模拟自动追击")
        for part in entry["parts"]:
            kind = part["skill_type"]
            require(kind in OPTIONAL, "风格被动可能改变行动或费用")
            eligible = not any(
                entry.get(k) for k in ("condition", "activ_rate", "limit", "card_form")
            ) and not any(part.get(k) for k in ("cond", "hit_condition"))
            first = eligible and entry["timing"] == "OnFirstBattleStart"
            team = (
                first
                and part["target_type"] == "AllyAll"
                and part["effect"]["exitCond"] == "Eternal"
            )
            test = part.get("target_condition")
            if (
                kind == "BorderRefPDownByAdmiral"
                and eligible
                and admiral
                and attribute
                and card.get("roleabi")
                and entry["timing"] == "OnEnemyTurnStart"
                and part["target_type"] == "All"
                and test in (f"IsWeakElement({attribute})", f"IsWeakElement({attribute})==1")
                and part["effect"]["exitCond"] == "EnemyTurnEnd"
                and part["effect"]["exitVal"] == [1, 0]
            ):
                guard = whole(part["dv"], 1, 200)
                gauge = attribute
            elif (
                kind == "ReduceSp"
                and admiral
                and team
                and attribute
                and test == f"IsNatureElement({attribute})"
                and part["power"][0] == 1
            ):
                reduction = 1
            elif (
                kind == str(attribute) + "Mark"
                and team
                and attribute
                and test == f"IsNatureElement({attribute})"
                and part["power"][0] == 0.3
            ):
                mark = attribute
            elif (
                kind == "HealSp"
                and entry["timing"] == "OnEveryTurn"
                and entry["condition"] == "IsFront()"
                and not entry.get("activ_rate")
                and not entry.get("limit")
                and not entry.get("card_form")
                and part["target_type"] == "Self"
                and not any(part.get(k) for k in ("cond", "hit_condition", "target_condition"))
                and part["power"][0] == 1
                and part["effect"]["exitCond"] == "None"
            ):
                gain += 1
            elif kind in ("GiveDefenseDebuffUp", "GiveAttackBuffUp") and (
                eligible
                and not test
                and entry["timing"] == "OnPlayerTurnStart"
                and part["target_type"] == "Self"
                and not part["elements"]
                and part["effect"]["exitCond"] == "PlayerTurnEnd"
                and part["effect"]["exitVal"] == [1, 0]
                and part["effect"]["limitType"] == "None"
                and not part["diff_for_max"]
                and 0 < part["power"][0] <= 1
            ):
                bonuses.append((kind, part["power"][0], None, None, True, False))
            elif (
                kind in ("CriticalDamageUp", "AttackUp")
                and (
                    team
                    or (
                        entry["timing"] == "OnPlayerTurnStart"
                        and entry["condition"] == "IsFront()"
                        and not entry.get("activ_rate")
                        and not entry.get("limit")
                        and not entry.get("card_form")
                        and not part.get("cond")
                        and not part.get("hit_condition")
                        and part["target_type"] in ("Self", "AllyAll")
                        and part["effect"]["exitCond"] == "PlayerTurnEnd"
                        and part["effect"]["exitVal"] == [1, 0]
                    )
                )
                and (not test or (attribute and test == f"IsNatureElement({attribute})"))
                and (
                    part["effect"]["limitType"] == "None"
                    and not part["diff_for_max"]
                    and 0 < part["power"][0] <= 1
                )
            ):
                bonuses.append(
                    (
                        kind,
                        part["power"][0],
                        element(part),
                        attribute if test else None,
                        part["target_type"] == "Self",
                        not team,
                    )
                )
            else:
                skipped.add(kind)
    return gain, sorted(skipped), gauge, mark, reduction, guard, tuple(bonuses)


def books(arm):
    """Only confirmed held roots and unlocked orb skills. No inferred generalization."""
    c, save = arm.cat, arm.account
    owned = {
        k: v for k, v in save["styles"].items() if v["owned"] and v.get("breakthrough") is not None
    }
    pools = options(c, owned)
    memo, result = {}, {}
    excluded = Counter()
    for sid, pool in pools.items():
        card = c.styles[sid]
        lb = owned[sid]["breakthrough"]
        try:
            benefits = traits(card, lb)
        except ValueError as err:
            excluded[str(err)] += 1
            continue
        raw = [r for _, r in pool]
        # Include the style's own energy attacks and explicit additional-turn
        # conditions. bind() still checks every prerequisite and payment.
        for ref in card["skills"]:
            skill = c.skills[ref["label"]]
            if skill.get("consume_type") == "Ep" or any(
                p["skill_type"] in ("AdditionalTurn", "SkillCondition") for p in skill["parts"]
            ):
                raw.append(skill)
        for key, sources in arm.origins.items():
            if any(
                save.get("orb_activation", {}).get(card["chara_label"] + "|" + i) is True
                for i in sources
            ):
                raw.append(c.skills[key])
        skills = {}
        for r in raw:
            k = r["label"]
            if k not in memo:
                try:
                    memo[k] = bind(r)
                except ValueError as err:
                    memo[k] = None
                    excluded[str(err)] += 1
            if memo[k]:
                if memo[k].command and (
                    card["role"] != "Admiral"
                    or not any(ref["label"] == k for ref in card["skills"])
                ):
                    continue
                skills[k] = memo[k]
        if skills:
            result[sid] = Member(
                sid, card, lb, skills, slots(save, card) - int(card["role"] == "Admiral"), *benefits
            )
    return result, excluded


def weights(member, focus):
    """Favor the best usable attack of the chosen type, with no named party slots."""
    rows = [
        (k.attack["power"][0] * k.attack["multipliers"]["hp"], k.key, k.attack)
        for k in member.skills.values()
        if k.attack and (focus is None or focus == element(k.attack) or focus == k.attack["type"])
    ]
    if not rows:
        return {}
    return max(rows)[2]["parameters"]


def value(stat, fx, attack):
    bulk = stat["con"] + stat["spr"] + stat["dp"] / 12 + fx["DefenseUp"] * 200
    if attack:
        strength = sum(stat[k] * n for k, n in attack.items()) / sum(attack.values())
        bulk = 0.12 * bulk + strength + fx["AttackUp"] * 65 + fx["attack_hp"] * 25
        bulk += 55 * (fx["DamageRateUp"] + fx["DamageRateUpByHit"])
    else:
        bulk += stat["wis"] * 0.4
    return bulk + stat["sp"] * 120


def resonance(arm, main, sid):
    """Only unconditional, personal turn bonuses on eligible main styles."""
    key = arm.cat.styles[sid].get("resonance")
    if not key or main.card["tier"] != "SSR":
        return Counter()
    lb = arm.account["styles"][sid]["breakthrough"]
    rows = [row["passive"] for row in arm.resonance[key]["list"] if row["lb_lv"] == lb]
    require(len(rows) == 1, "无法确认支援突破效果")
    passive = rows[0]
    if passive["timing"] != "OnPlayerTurnStart" or any(
        passive.get(k) for k in ("condition", "activ_rate", "limit", "card_form")
    ):
        return Counter()
    if any(
        p["target_type"] != "Self"
        or p["elements"]
        or p["diff_for_max"]
        or p["skill_type"]
        not in ("AttackUp", "DamageRateUp", "GiveAttackBuffUp", "GiveDefenseDebuffUp")
        or p["effect"]["exitCond"] != "PlayerTurnEnd"
        or p["effect"]["exitVal"] != [1, 0]
        or p["effect"]["limitType"] != "None"
        for p in passive["parts"]
    ):
        return Counter()
    return effects(rows, None)


def choose(arm, party, focus):
    left = arm.stock.copy()
    people = {m.char for m in party}
    picks = []
    for m in party:
        attack = weights(m, focus)
        subs = []
        boosts = {p["skill_type"] for k in m.skills.values() for p in k.raw["parts"]}
        for sid, rec in arm.account["styles"].items():
            if not rec["owned"] or rec.get("breakthrough") is None:
                continue
            card = arm.cat.styles[sid]
            if (
                card["chara_label"] in people
                or card["tier"] not in ("SS", "SSR")
                or not support_elements_compatible(m.card, card)
            ):
                continue
            try:
                stats = support(m.style, sid, arm.naked(sid), styles=arm.cat.styles)["panel"]
                fx = resonance(arm, m, sid)
            except ValueError:
                continue
            score = value(add(zero(), stats), fx, attack)
            if "AttackUp" in boosts:
                score += 200 * fx["GiveAttackBuffUp"]
            if "DefenseDown" in boosts:
                score += 200 * fx["GiveDefenseDebuffUp"]
            subs.append((score, sid))
        sub = max(subs)[1] if subs else None
        if sub:
            people.add(arm.cat.styles[sub]["chara_label"])
        refs = []
        for slot in (
            "booster",
            "ring",
            "earring",
            "bracelet",
            "necklace",
            "soul",
            *("charm:" + k for k in SIX),
        ):
            pool = []
            for ref, n in left.items():
                if not n or arm.slots[ref] != slot:
                    continue
                spec = arm.samples[ref][1]
                if slot == "soul" and spec["id"] != "Acc.Soul." + m.style:
                    continue
                try:
                    stat, fx = arm.item_info(m, ref, focus)
                except ValueError:
                    continue
                score = value(stat, fx, attack)
                if slot == "booster":
                    score += arm.items[spec["id"]]["max_slot"] * 10
                pool.append((score, ref))
            if not pool:
                continue
            ref = max(pool)[1]
            refs.append(ref)
            left[ref] -= 1
            if slot == "booster":
                for _ in range(arm.items[arm.samples[ref][1]["id"]]["max_slot"]):
                    chips = []
                    for key, n in left.items():
                        if not n or arm.slots[key] != "chip":
                            continue
                        stats = zero()
                        for p in arm.items[arm.samples[key][1]["id"]]["effects"]:
                            if p["type"] in TYPES and not p.get("condition"):
                                stats[TYPES[p["type"]]] += p["value"][0]
                        chips.append((value(stats, Counter(), attack), key))
                    if not chips:
                        break
                    chip = max(chips)[1]
                    refs.append(chip)
                    left[chip] -= 1
        picks.append(dict(style=m.style, support=sub, items=refs))
    return picks


def build(arm, members, party, exceed):
    require(isinstance(party, list) and len(party) == 6, "需要六名主战")
    chosen = []
    for row in party:
        keys(row, "style support items")
        sid = label(row["style"])
        require(sid in members, "主战未持有、突破未知或未覆盖其技能机制")
        chosen.append(members[sid])
    people = {m.char for m in chosen}
    require(len(people) == 6, "主战角色重复")
    require(sum(m.card["role"] == "Admiral" for m in chosen) <= 1, "只能携带一名司令官")
    require(not exceed or any(m.gauge == exceed for m in chosen), "缺少对应属性的超越来源")
    used = Counter()
    kits = {}
    for m, row in zip(chosen, party, strict=True):
        if exceed:
            require(exceed in m.card["elements"], "只有六名同属性主战才可使用该超越")
        sub, refs = row["support"], row["items"]
        stats = arm.naked(m.style)
        if sub is not None:
            rec = arm.account["styles"].get(label(sub), {})
            require(rec.get("owned") and rec.get("breakthrough") is not None, "支援未确认")
            card = arm.cat.styles[sub]
            require(
                card["tier"] in ("SS", "SSR") and card["chara_label"] not in people,
                "支援不符或角色重复",
            )
            people.add(card["chara_label"])
            stats = add(
                stats, support(m.style, sub, arm.naked(sub), styles=arm.cat.styles)["panel"]
            )
        require(
            isinstance(refs, list) and len(refs) <= 40 and all(isinstance(r, str) for r in refs),
            "请检查实物装备",
        )
        used.update(refs)
        require(not used - arm.stock, "装备实例重复使用或库存不足")
        gear = equipment_from_catalog(
            m.style, [arm.samples[k][1] for k in refs], styles=arm.cat.styles, catalog=arm.items
        )
        panel = add(add(stats, gear["panel"]), event_bonus(m.card, arm.fight))
        require(0 <= panel["sp"] <= 18, "未知开场 SP")
        ids = [arm.samples[k][0]["item_id"] for k in refs]
        usable = m.skills.copy()
        for key, sources in arm.origins.items():
            if set(sources) & set(ids):
                try:
                    usable[key] = bind(arm.cat.skills[key])
                except ValueError:
                    pass
        fx = resonance(arm, m, sub) if sub else Counter()
        kits[m.style] = Kit(m, panel, sub, refs, ids, gear["battle_effects"], usable, fx)
    return kits
