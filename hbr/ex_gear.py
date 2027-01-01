"""Allocate compatible supports and individual items from a local inventory."""

from collections import Counter
from dataclasses import dataclass

from .account import review_account
from .catalog import indexed
from .ex_roles import JOBS, ORB
from .panel import (
    SIX,
    TYPES,
    add,
    charm_slot,
    equipment_from_catalog,
    estimate,
    item_slot,
    support,
    support_elements_compatible,
    zero,
)


def selection(item, saved):
    key, _, amount = saved["item_id"].partition("@")
    rolls = saved.get("rolls", [])
    if amount:
        if item_slot(item) != "charm":
            raise ValueError("只有吊饰可指定实际属性")
        charm_slot(item, amount)
        if item["rng_eff"]:
            rolls = [[r["value"][0] for r in item["rng_eff"][0]].index(int(amount))]
    options = [
        dict(stat=v["stat"], value=v["value"])
        for v in saved.get("options", [])
        if v["state"] == "open"
    ]
    return dict(id=key, rolls=rolls, soul_level=saved.get("soul_level", 0), gems=options)


def effects(rows, element, *, allow_half_dp=False):
    result = Counter()
    for row in rows:
        gate = row.get("condition") == "DpRate()>=0.5"
        if row.get("activ_rate") or (
            row.get("condition") not in (None, "") and not (gate and allow_half_dp)
        ):
            continue
        for p in row["parts"]:
            if p.get("elements") and element not in p["elements"]:
                continue
            if p.get("target_condition") or p.get("cond") or p.get("hit_condition"):
                continue
            # Use the floor of hit-dependent earring curves.
            kind = p["skill_type"]
            if gate and kind != "GiveAttackBuffUp":
                raise ValueError("只支持半盾时增强攻击增益的支援")
            value = min(p["power"]) if kind.endswith("ByHit") else p["power"][0]
            if kind == "AttackUpRangeByHit":
                # Break and attack earrings share a type but target different layers.
                scale = p.get("multipliers", {})
                if (scale.get("dp"), scale.get("hp")) not in ((1, 0), (0, 1)):
                    raise ValueError("耳环对盾或对 HP 的加成范围不明确")
                kind = "attack_dp" if scale["dp"] else "attack_hp"
            result[kind] += value
    return result


def event_bonus(card, fight):
    candidates = [
        r for r in fight["bonus"] if r["type"] in card["elements"] or r["type"] == card["type"]
    ]
    if not candidates:
        return zero()
    top = max(candidates, key=lambda r: r["priority"])
    return dict.fromkeys(SIX, top["status"]) | dict(dp=top["dp"])


@dataclass
class Build:
    profile: object
    panel: dict
    sub: str
    resonance: Counter
    half_dp: bool
    gear: Counter
    loadout: list
    refs: list
    note: str
    orb_complete: bool | None
    support_lb: int

    @property
    def initial_dp(self):
        return int(self.panel["dp"] * max(1, self.resonance["HealDpRate"]))


def short_effect(slot, stat, fx):
    if slot.startswith("charm:"):
        return stat[slot[6:]]
    return 0


def utility(job, slot, stat, fx):
    """Rank real rolls, not just accessory labels. Never pool options."""
    if slot == "necklace" and stat["sp"] < 3:
        return -1
    if slot.startswith("charm:"):
        return (
            short_effect(slot, stat, fx)
            if (slot != "charm:wis" or job == "tempo")
            else min(15, short_effect(slot, stat, fx)) - 0.01 * stat[slot[6:]]
        )
    bulk = stat["con"] + 1.3 * stat["spr"] + stat["dp"] / 15 + fx["DefenseUp"] * 200
    if job in ("finish", "recruit"):
        pair = stat["str"] * (2 if job == "finish" else 1) + stat["dex"]
        match = fx["attack_hp"] if job == "finish" else fx["DamageRateUpByHit"]
        return pair + bulk * 0.018 + 110 * fx["AttackUp"] + 40 * match
    if job == "rush":
        return 200 * fx["DamageRateUp"] + 300 * fx["DamageRateUpByHit"] + bulk * 0.1
    return bulk + stat["wis"] * (0.6 if job == "tempo" else 0.12)


RESONANCE = {
    "recruit": "Morale",
    "finish": "AttackUp",
    "rush": "DamageRateUp",
    "critical": "HealDpRate",
    "field": "GiveDefenseDebuffUp",
    "tempo": "GiveAttackBuffUp",
}


class Armory:
    def __init__(self, catalog, account, fight):
        self.cat = catalog
        self.account = account
        self.fight = fight
        self.items = catalog.gear()
        self.characters = indexed(catalog.read("characters"))
        self.resonance = indexed(catalog.read("support_skills"))
        self.samples = {}
        self.origins = {}
        for k, item in self.items.items():
            for sk in item.get("skill") or []:
                self.origins.setdefault(sk["label"], []).append(k)
        self.stock = Counter()
        self.slots = {}
        self.cache = {}
        self.stats = {}
        self.errors = []
        review_account(account, catalog.styles)
        for group, items in account.get("equipment", {}).items():
            for n, item in enumerate(items):
                if not item["quantity"] or item.get("count_status") == "unknown":
                    continue
                ref = f"{group}/{n+1}"
                name, _, amount = item["item_id"].partition("@")
                if name not in self.items:
                    self.errors.append(ref + " 缺少原表")
                    continue
                raw = self.items[name]
                slot = item_slot(raw)
                if group != slot and not (group == "module" and slot in ("booster", "chip")):
                    raise ValueError(ref + " 装备类别不匹配")
                if slot == "charm":
                    slot = charm_slot(raw, amount or None)
                try:
                    specs = selection(raw, item)
                except (ValueError, KeyError, IndexError) as err:
                    self.errors.append(f"{ref} 词条未核实 · {err}")
                    continue
                self.samples[ref] = (item, specs)
                self.slots[ref] = slot
                self.stock[ref] = item["quantity"]

    def naked(self, sid):
        if sid not in self.stats:
            cid = self.cat.styles[sid]["chara_label"]
            if cid not in self.characters or cid not in self.account.get("characters", {}):
                raise ValueError("请核对角色资料与等级")
            self.stats[sid] = estimate(
                sid, self.account, self.cat.styles, self.characters, all_nodes=True
            )["panel"]
        return self.stats[sid]

    def item_info(self, profile, ref, element):
        key = profile.style, ref, element
        if key not in self.cache:
            result = equipment_from_catalog(
                profile.style, [self.samples[ref][1]], styles=self.cat.styles, catalog=self.items
            )
            self.cache[key] = result["panel"], effects(result["battle_effects"], element)
        return self.cache[key]

    def sub_stats(self, main, sid, element):
        rec = self.account["styles"].get(sid, {})
        if not rec.get("owned") or rec.get("breakthrough") is None:
            raise ValueError("支援未持有或突破数未知")
        v = self.cat.styles[sid]
        stats = support(main.style, sid, self.naked(sid), styles=self.cat.styles)["panel"]
        passive = Counter()
        gate = False
        key = v.get("resonance")
        if key:
            records = [s for s in self.resonance[key]["list"] if s["lb_lv"] == rec["breakthrough"]]
            if len(records) != 1:
                raise ValueError("支援突破效果不唯一")
            raw = records[0]["passive"]
            gate = raw["condition"] == "DpRate()>=0.5"
            if raw["condition"] and not gate:
                raise ValueError("不支持的支援触发条件")
            if raw["timing"] not in ("OnPlayerTurnStart", "OnFirstBattleStart", "OnBattleStart"):
                raise ValueError("不支持的支援时机")
            if gate and (main.job != "tempo" or raw["timing"] != "OnPlayerTurnStart"):
                raise ValueError("半盾增幅只能用于逐动核对的增益位")
            passive = effects([raw], element, allow_half_dp=gate)
            if set(passive) - set(RESONANCE.values()) or (
                gate and set(passive) != {"GiveAttackBuffUp"}
            ):
                raise ValueError("不支持的支援被动")
        return stats, passive, gate

    def choose_subs(self, team, element):
        chosen = {}
        used = {m.card["chara_label"] for m in team.values()}
        for job in ("rush", "recruit", "tempo", "field", "finish", "critical"):
            main = team[job]
            pool = []
            for sid, rec in self.account["styles"].items():
                v = self.cat.styles[sid]
                if (
                    not rec["owned"]
                    or v["tier"] not in ("SS", "SSR")
                    or v["chara_label"] in used
                    or not support_elements_compatible(main.card, v)
                ):
                    continue
                try:
                    stats, passive, gate = self.sub_stats(main, sid, element)
                except (ValueError, KeyError):
                    continue
                relevant = passive[RESONANCE[job]]
                if relevant:
                    score = utility(job, "sub", {**zero(), **stats}, Counter())
                    pool.append((relevant, score, sid))
            if not pool:
                raise ValueError(f"缺少符合属性、成长与效果的支援 · {RESONANCE[job]}")
            chosen[job] = max(pool)[-1]
            used.add(self.cat.styles[chosen[job]]["chara_label"])
        return chosen

    def needed_orbs(self, profile):
        learned = self.account.get("orb_activation", {})
        required = set()
        for tag in sorted(ORB & profile.skills.keys()):
            skill = profile.skills[tag]["label"]
            origins = self.origins.get(skill, [])
            if not any(learned.get(profile.card["chara_label"] + "|" + key) for key in origins):
                if len(origins) != 1:
                    raise ValueError("未确认宝玉来源 " + skill)
                required.add(origins[0])
        if len(required) > 1:
            raise ValueError(
                profile.style
                + " 需要先确认宝玉技能习得情况 · "
                + "、".join(self.cat.title("accessory", self.items[k]) for k in sorted(required))
            )
        return required

    def choose(self, team, element):
        subs = self.choose_subs(team, element)
        left = self.stock.copy()
        picks = {job: [] for job in team}
        # Allocate high-value offensive rolls first. Reserve one necklace per member.
        for job in ("recruit", "finish", "field", "critical", "tempo", "rush"):
            m = team[job]
            needed = self.needed_orbs(m)
            for slot in (
                "booster",
                "ring",
                "earring",
                "necklace",
                "bracelet",
                "soul",
                "orb",
                *("charm:" + k for k in SIX),
            ):
                pool = []
                for ref, n in left.items():
                    if not n or self.slots[ref] != slot:
                        continue
                    item, spec = self.samples[ref]
                    if slot == "soul" and spec["id"] != "Acc.Soul." + m.style:
                        continue
                    if slot == "orb":
                        ids = needed or {"Acc.COrb." + m.card["chara_label"] + "01"}
                        if spec["id"] not in ids:
                            continue
                    try:
                        stat, fx = self.item_info(m, ref, element)
                    except ValueError:
                        continue
                    score = utility(job, slot, stat, fx)
                    if slot == "booster":
                        score += self.items[spec["id"]]["max_slot"] * (
                            12 if job not in ("finish", "recruit") else 10
                        )
                    if score >= 0:
                        pool.append((score, ref))
                if not pool:
                    if slot in ("booster", "necklace") or (slot == "orb" and needed):
                        raise ValueError(f"{m.style} 缺少可用装备 {slot}")
                    continue
                # Keep STR-weighted options for the attacker who scales most
                # strongly with STR when flat STR+DEX totals tie.
                if job == "recruit" and slot != "booster":
                    ref = max(
                        pool,
                        key=lambda pair: (
                            pair[0],
                            self.item_info(m, pair[1], element)[0]["dex"],
                            pair[1],
                        ),
                    )[-1]
                else:
                    ref = max(pool)[-1]
                picks[job].append(ref)
                left[ref] -= 1
                if slot == "booster":
                    count = self.items[self.samples[ref][1]["id"]]["max_slot"]
                    for _ in range(count):
                        chips = []
                        for k, n in left.items():
                            if not n or self.slots[k] != "chip":
                                continue
                            raw = self.items[self.samples[k][1]["id"]]
                            stat = zero()
                            for effect in raw["effects"]:
                                if effect["type"] in TYPES and not effect.get("condition"):
                                    stat[TYPES[effect["type"]]] += effect["value"][0]
                            score = utility(job, "chip", stat, Counter())
                            if score > 0:
                                chips.append((score, k))
                        if chips:
                            chip = max(chips)[-1]
                            picks[job].append(chip)
                            left[chip] -= 1
        return {j: dict(style=m.style, support=subs[j], items=picks[j]) for j, m in team.items()}

    def build(self, team, element, picks):
        if not isinstance(picks, dict) or set(picks) != set(JOBS):
            raise ValueError("席位缺失")
        used = Counter()
        people = {p.card["chara_label"] for p in team.values()}
        builds = {}
        for job, p in team.items():
            pick = picks[job]
            if (
                not isinstance(pick, dict)
                or set(pick) != {"style", "support", "items"}
                or not isinstance(pick["style"], str)
                or pick["style"] != p.style
            ):
                raise ValueError("编队与技能来源不一致")
            sub = pick["support"]
            if not isinstance(sub, str) or not sub:
                raise ValueError("支援需要风格标识符")
            refs = pick["items"]
            if (
                not isinstance(refs, list)
                or len(refs) > 40
                or any(not isinstance(k, str) or not k for k in refs)
            ):
                raise ValueError("装备列表异常")
            stat, passive, gate = self.sub_stats(p, sub, element)
            ch = self.cat.styles[sub]["chara_label"]
            if ch in people:
                raise ValueError("支援角色重复")
            people.add(ch)
            used.update(refs)
            if used - self.stock:
                raise ValueError("装备实例重复使用或库存不足")
            gear = equipment_from_catalog(
                p.style,
                [self.samples[k][1] for k in refs],
                styles=self.cat.styles,
                catalog=self.items,
            )
            items = [self.samples[k][0]["item_id"] for k in refs]
            if not self.needed_orbs(p) <= set(items):
                raise ValueError("未激活或未装备宝玉")
            stats = add(
                add(self.naked(p.style), stat), add(gear["panel"], event_bonus(p.card, self.fight))
            )
            if stats["sp"] != 3:
                raise ValueError(p.style + " 需要开场 SP +3")
            gear_fx = effects(gear["battle_effects"], element)
            effect = RESONANCE[job]
            if passive[effect] <= 0:
                raise ValueError("此战术需要支援效果 " + effect)
            note = ", ".join(
                self.describe(k) + (f" ×{n}" if n > 1 else "") for k, n in Counter(refs).items()
            )
            builds[job] = Build(
                p,
                stats,
                sub,
                passive,
                gate,
                gear_fx,
                items,
                refs,
                note,
                self.account["styles"][p.style].get("orb_complete"),
                self.account["styles"][sub]["breakthrough"],
            )
        return builds

    def describe(self, ref):
        saved, spec = self.samples[ref]
        item = self.items[spec["id"]]
        name = self.cat.title("seraphbooster" if item["kind"] == "boosters" else "accessory", item)
        stats = {"str": "力", "dex": "巧", "con": "体", "spr": "精", "wis": "智", "luk": "运"}
        suffix = ""
        if "@" in saved["item_id"]:
            name += "+" + saved["item_id"].split("@")[1]
        if spec["soul_level"]:
            name += f' Lv.{spec["soul_level"]}'
        opts = Counter()
        for x in spec["gems"]:
            opts[x["stat"]] += x["value"]
        for key, num in opts.items():
            suffix += stats.get(key, key) + "+" + str(num)
        if self.slots[ref] == "ring":
            fields = []
            for effect in item["effects"]:
                kind = TYPES.get(effect["type"])
                if kind in SIX and not effect.get("condition"):
                    fields.append(f'{stats[kind]}{effect["value"][0]}')
            if fields:
                suffix = " ".join(fields) + ("，词条" + suffix if suffix else "")
        return name + ("（" + suffix + "）" if suffix else "")
