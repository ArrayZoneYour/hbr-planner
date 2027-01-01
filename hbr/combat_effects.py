"""Duration, stacking, element matching and attack calculations for the ordinary model."""

from collections import defaultdict
from dataclasses import dataclass, replace

from .abilities import ATTACK_BUFFS, COMMAND, DEBUFFS, element, require
from .combat import stat_value
from .ex_gear import effects
from .mechanics import buff, skill_power


@dataclass(frozen=True)
class Effect:
    kind: str
    attr: str | None
    value: float
    end: str
    turns: int
    only: bool
    layers: tuple = (1, 1)
    hits: tuple = ()


def effect(part, rank, wisdom, amp, jewel):
    """Resolve timed buffs at application. Below-border debuffs use the table minimum."""
    key = part["skill_type"]
    v = part["power"][0]
    extra = ()
    if key == "Funnel":
        extra = (part["value"][0],) * int(v)
        v = sum(extra)
    elif key in DEBUFFS:
        v *= (1 + jewel * 0.02) * (1 + amp)
    elif key == "Zone":
        v -= 1
    elif key == "DefenseUp":
        if part["diff_for_max"] and wisdom >= part["diff_for_max"]:
            v = part["power"][1]
    elif key in ATTACK_BUFFS:
        if part["diff_for_max"]:
            v = buff(part, rank, wisdom, jewel if key == "AttackUp" else 0)
        if key == "AttackUp":
            v *= 1 + amp
    layers = (1, 1)
    if key == "DefenseDown":
        layers = tuple(part["multipliers"][s] for s in ("dp", "hp"))
    fx = part["effect"]
    return Effect(
        key,
        element(part),
        v,
        fx["exitCond"],
        fx["exitVal"][0],
        fx["limitType"] == "Only",
        layers,
        extra,
    )


def tick(store, end):
    return tuple(
        e if e.end != end else replace(e, turns=e.turns - 1)
        for e in store
        if e.end != end or e.turns > 1
    )


def selected(store, attr=None, *, weak=True):
    """Best two ordinary effects compete with the strongest single-only grant."""
    buckets = defaultdict(list)
    for i, e in enumerate(store):
        if (e.attr and e.attr != attr) or (not weak and e.kind in ("MindEye", "Fragile")):
            continue
        buckets[e.kind, e.attr, e.end == "Eternal", e.layers].append(i)
    for group in buckets.values():
        single = max(
            (i for i in group if store[i].only), key=lambda i: store[i].value, default=None
        )
        pair = sorted((i for i in group if not store[i].only), key=lambda i: -store[i].value)[:2]
        if single is not None and store[single].value > sum(store[i].value for i in pair):
            yield single
        else:
            yield from pair


def consume(store, attr, weak):
    bonuses = defaultdict(float)
    extra = []
    consumed = set()
    for i in selected(store, attr, weak=weak):
        e = store[i]
        if e.kind == COMMAND:
            bonuses[COMMAND] = max(bonuses[COMMAND], e.value)
        if e.kind not in ATTACK_BUFFS:
            continue
        if e.end == "Count":
            consumed.add(i)
        if e.kind == "Funnel":
            extra.extend(e.hits)
        else:
            key = "elemental_critical" if e.kind == "CriticalDamageUp" and e.attr else e.kind
            bonuses[key] += e.value
    return bonuses, extra, tuple(e for i, e in enumerate(store) if i not in consumed)


def vulnerabilities(debuffs, attr, weak):
    vals = [1.0, 1.0]
    for i in selected(debuffs, attr, weak=weak):
        e = debuffs[i]
        for n in (0, 1):
            vals[n] += e.value * e.layers[n]
    return tuple(vals)


def weakness(resists, attack):
    attr = element(attack)
    active = [k for k in (attack["type"], attr) if k and resists.get(k, 0)]
    require(len(active) <= 1, "不推断武器与属性同时修正的倍率")
    rate = 1 - resists[active[0]] / 100 if active else 1.0
    require(rate >= 1, "未覆盖抗性或吸收下的攻击回收")
    return rate


class Damage:
    def __init__(self, battle):
        self.battle = battle
        self.gear = {}
        self.attacks = {}
        self.auras = {}
        for a, kit in battle.kits.items():
            self.gear[a] = {}
            for skill in kit.skills.values():
                p = skill.attack
                if not p:
                    continue
                attr = element(p)
                if attr not in self.gear[a]:
                    self.gear[a][attr] = effects(kit.item_effects, attr)
                    self.auras[a, attr] = [
                        (kind, value, src if in_front else None)
                        for src, other in battle.kits.items()
                        for kind, value, affinity, style, own, in_front in other.member.bonuses
                        if kind in ("AttackUp", "CriticalDamageUp")
                        and (not own or a == src)
                        and (not affinity or attr == affinity)
                        and (not style or style in kit.member.card["elements"])
                    ]
                try:
                    rate = weakness(battle.resists, p)
                except ValueError:
                    continue
                factor, raw = 1, skill.raw
                if p["skill_type"] == "DamageRateChangeAttackSkill" and rate > 1:
                    dr, factor = p["value"]
                    p = p | {"multipliers": p["multipliers"] | {"dr": dr}}
                    raw = raw | {"parts": [p, *raw["parts"][1:]]}
                self.attacks[a, skill.key] = raw, attr, rate, factor

    def hit(self, state, actor, skill, scenario, idx):
        b = self.battle
        kit = b.kits[actor]
        require((actor, skill.key) in self.attacks, "当前攻击的抗性或回收未覆盖")
        raw, attr, resistance, factor = self.attacks[actor, skill.key]
        p = raw["parts"][0]
        gear = self.gear[actor][attr]
        weak = resistance > 1
        boost, extra, state.buff[actor] = consume(state.buff[actor], attr, weak)
        defense = vulnerabilities(state.debuff, attr, weak)
        passive_crit = 0
        for kind, amount, src in self.auras[actor, attr]:
            if src and src not in state.front:
                continue
            if kind == "AttackUp":
                boost[kind] += amount
            else:
                passive_crit += amount
        marks = b.marks[actor]
        full = state.exceed == 100
        burst = full and attr == b.exceed
        critical = burst or boost["CriticalRateUp"] + marks["rate"] >= 1 or scenario.criticals
        cap = b.border - (b.cfg["critical_ref_param_down"] if critical else 0)
        morale = state.morale[actor]
        stat = stat_value(kit.panel, p["parameters"]) + 5 * morale
        jewel = b.jewel(actor, "AttackUp") if scenario.jewels else 0
        power = skill_power(p, skill.rank, stat, jewel, cap) * factor
        gain = (
            1
            + boost["AttackUp"]
            + boost["MindEye"]
            + boost[COMMAND]
            + boost["BuffCharge"]
            + gear["AttackUp"]
            + kit.resonance["AttackUp"]
            + b.gauge["MAX_ATTACK_UP"] * full
            + marks["attack"]
            + b.defines["MORALE_ATTACK_UP"] * morale / 10000
        )
        if state.field and state.field[0].attr == attr:
            gain += state.field[0].value
        crit = 1
        if critical:
            crit = (
                b.cfg["critical_damage_rate"]
                + marks["critical"]
                + passive_crit
                + max(boost["CriticalDamageUp"], b.gauge["FULL_CRITICAL_DAMAGE_UP"] * burst)
                + boost["elemental_critical"]
            )
        od = 1 + (
            b.cfg["over_drive_damage_up_rate_level5"][state.level - 1] / 10000 if state.level else 0
        )
        dr = (
            gear["DamageRateUp"]
            + gear["DamageRateUpByHit"]
            + boost["DamageRateUp"]
            + b.gauge["MAX_DAMAGE_RATE_UP"] * full
            + marks["dr"]
            + kit.resonance["DamageRateUp"]
        )
        unit = power * resistance * crit * od * scenario.roll
        receipt = state.target.strike(
            idx,
            actor,
            raw,
            unit,
            gain,
            gear["attack_hp"],
            dr,
            extra,
            exceeded=burst,
            dp_bonus=gear["attack_dp"],
            defense=defense,
        )
        receipt.update(
            stat=round(stat, 2),
            border=cap,
            base=power,
            crit=round(crit, 4),
            multiplier=round(gain, 5),
            defense_dp=round(defense[0], 5),
            defense_hp=round(defense[1], 5),
            od=od,
            critical=critical,
            weakness=resistance,
            level=skill.rank,
        )
        return receipt
