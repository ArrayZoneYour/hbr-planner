"""Compute skill hits, gated HP damage and the largest *executed* window."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from math import exp, floor

from .ex_flow import ATTACK
from .ex_roles import JOBS, branches, in_element, part, parts, passives
from .mechanics import buff, skill_power
from .score import calculator


def decay(total, constants):
    if total <= constants["damage_decay_threshold"]:
        return total
    return floor(
        constants["damage_decay_parameter_a"]
        - constants["damage_decay_parameter_b"]
        * exp(-constants["damage_decay_parameter_c"] * total)
    )


class Target:
    def __init__(self, battle, constants, dr_increment):
        self.dr_increment = dr_increment
        self.constants = constants
        self.dp = battle["dl"][0]
        self.hp = battle["hl"][0]
        self.initial_dp = self.dp
        self.step, self.bound = battle["bn"][0]["d"]
        self.dr = constants["initial_damage_rate"]
        self.broken = None

    def strike(
        self, idx, actor, skill, unit, gain, hp_bonus, dr_bonus, extra, *, exceeded, dp_bonus=0
    ):
        p = skill["parts"][0]
        n = skill["hit_count"]
        weights = [h["power_ratio"] for h in skill["hits"] if h["type"] == "Main"] or [1 / n] * n
        if n <= 0 or len(weights) != n or min(weights) <= 0 or abs(sum(weights) - 1) > 0.00001:
            raise ValueError("技能段数与分配比例不匹配")
        scale = p["multipliers"]
        total = 0
        shield = self.dp
        before = self.hp
        dr = self.dr
        for ix, weight in enumerate(weights + extra):
            layer = "dp" if self.dp else "hp"
            damage = max(
                1,
                floor(
                    unit
                    * weight
                    * (gain + (dp_bonus if self.dp else hp_bonus))
                    * scale[layer]
                    * self.dr
                    / 100
                ),
            )
            total += damage
            if self.dp:
                self.dp = max(0, self.dp - damage)
                if not self.dp:
                    self.broken = dict(row=idx, actor=actor, hit=ix + 1)
                # Neither spill damage nor destruction for a hit absorbed by the shield.
                continue
            self.hp -= damage
            growth = self.step * scale["dr"] * (1 + dr_bonus) * (1 / n if ix < n else weight)
            self.dr = max(self.dr, min(self.dr + growth, self.bound + self.dr_increment * exceeded))
        credited = decay(total, self.constants)
        if not shield:
            self.hp = before - credited
        elif credited != total:
            raise ValueError("未支持跨盾的高额伤害衰减")
        return dict(
            actor=actor,
            skill=skill["label"],
            hits=n + len(extra),
            raw=total,
            damage=credited,
            dp_before=shield,
            dp=self.dp,
            hp_before=before,
            hp=self.hp,
            dr_before=round(dr, 2),
            dr=round(self.dr, 2),
        )


@dataclass(frozen=True)
class Scenario:
    early: float = 1.0
    last: float = 1.0
    late_funnel: bool = False
    mastery: bool = False
    level_loss: int = 0
    jewels: bool = True
    setup_crits: bool = False
    high_training: bool = False


def stat_value(panel, weights):
    return sum(panel[k] * v for k, v in weights.items()) / sum(weights.values())


def flat_status(row, key, condition):
    return sum(
        p["power"][0]
        for f in passives(row.card, row.lb)
        if f["condition"] == condition
        for p in parts(f, key)
        if p["target_type"] == "Self"
    )


class Combat:
    def __init__(self, flow, scenario):
        self.flow = flow
        self.kits = flow.kits
        self.sc = scenario
        self.b = flow.fight["battle"]
        self.cfg = flow.config["asset"]
        self.target = Target(
            self.b,
            flow.config["constants"],
            flow.defines["ELEMENT_GAUGE_FULL_DAMAGE_RATE_LIMIT_UP"],
        )
        self.weak = 1 - dict(self.b["bn"][0]["r"])[flow.element] / 100
        if self.weak <= 1:
            raise ValueError("所选属性没有命中弱点")
        self.buff = defaultdict(dict)
        self.debuff = defaultdict(list)
        self.used = Counter()
        self.zone = 0
        self.fear = 0
        self.smile = []
        self.personal_eye = 0

    def jewelry(self, a, kind):
        kit = self.kits[a]
        return (
            5
            if self.sc.jewels
            and kit.orb_complete is not False
            and kit.profile.card["growth_abi"]["l"] == kind
            else 0
        )

    def boost(self, a, row, tag, p):
        wisdom = self.kits[a].panel["wis"] + 5 * row["morale"][a]
        rank = self.flow.skills[a][tag]["max_level"]
        if p["skill_type"] == "MindEye":
            return buff(p, rank, wisdom)
        amp = 1 + self.kits[a].resonance["GiveAttackBuffUp"]
        if row["exceed"] == 100:
            amp += self.flow.exceed_bonus["MAX_BUFF_UP"]
        return buff(p, rank, wisdom, self.jewelry(a, "BuffUp")) * amp

    def give(self, row, p, key, value):
        duration = p["effect"]["exitVal"][0]
        if p["effect"]["exitCond"] != "PlayerTurnEnd" or not duration:
            raise ValueError("未覆盖增益持续条件")
        for actor in (row["front"] if p["target_type"] == "AllyFront" else JOBS):
            if p["skill_type"] == "AttackUp":
                # Only the strongest active effect counts. A stronger short
                # grant must not extend itself to the lifetime of a weaker one.
                active = self.buff[actor].setdefault(key, {})
                active[duration] = max(value, active.get(duration, 0))
            else:
                self.buff[actor][key] = {duration: value}

    def get(self, a, key):
        return max(self.buff[a].get(key, {}).values(), default=0)

    def tick(self, actors):
        for a in actors:
            for k, active in list(self.buff[a].items()):
                remaining = {n - 1: v for n, v in active.items() if n > 1}
                if remaining:
                    self.buff[a][k] = remaining
                else:
                    del self.buff[a][k]

    def lower(self, actor, skill, tag):
        kit = self.kits[actor]
        tier = self.jewelry(actor, "DebuffUp")
        amp = 1 + self.flow.exceed_bonus["MAX_DEBUFF_UP"] + kit.resonance["GiveDefenseDebuffUp"]
        if tag == "zone" or tag == "execute" and (self.get(actor, "eye") or self.personal_eye):
            amp += kit.profile.power("GiveDefenseDebuffUp")
        for p in parts(skill, "DefenseDown") + parts(skill, "Fragile"):
            key = (
                "fragile"
                if p["skill_type"] == "Fragile"
                else ("element" if p["elements"] else p["effect"]["exitCond"])
            )
            if p["elements"] and p["elements"] != [self.flow.element]:
                raise ValueError("降防属性不匹配")
            # Use the below-border minimum and the matching jewel's floor.
            # The gauge amplification is distinct from the flat jewel contribution.
            value = p["power"][0] * (1 + tier * 0.02) * amp
            group = self.debuff[key]
            group.append(value)
            group.sort(reverse=True)
            del group[2:]

    def apply(self, row, actor, tag):
        raw = self.flow.skills[actor][tag]
        self.used[tag] += 1
        attack = self.flow.attacks.get((actor, tag))
        skill = attack.skill if attack else raw
        if tag == "zone":
            if row["morale"][actor] != 10:
                raise ValueError("士气未满")
            field = part(skill, "Zone")
            self.zone = field["power"][0] - 1 + self.kits[actor].profile.power("ZoneUpEternal")
        elif tag == "flare":
            seq = branches(raw)
            skill = seq[min(len(seq), self.used[tag]) - 1]
        elif tag == "special":
            # Do not bank a personal pursuit through a special attack.
            self.smile = []
            self.fear = part(raw, "FearOfDevil")["dv"]
        elif tag == "brace":
            self.smile = funnel(part(raw, "Funnel"))
        elif tag == "eye":
            self.personal_eye = self.boost(actor, row, tag, part(raw, "MindEye"))
        if attack and attack.debuff_at == "Before":
            self.lower(actor, skill, tag)
        if tag in ("cheer", "focus", "flare", "barrage"):
            for p in skill["parts"]:
                kind = p["skill_type"]
                if kind == "AttackUp":
                    self.give(
                        row,
                        p,
                        "element_attack" if p["elements"] else "attack",
                        self.boost(actor, row, tag, p),
                    )
                elif kind == "MindEye":
                    self.give(row, p, "eye", self.boost(actor, row, tag, p))
                elif kind == "CriticalRateUp":
                    self.give(row, p, "critical_rate", p["power"][0])
                elif kind == "CriticalDamageUp":
                    self.give(row, p, "element_crit" if p["elements"] else "crit", p["power"][0])
                elif kind == "Funnel":
                    self.give(row, p, "funnel", funnel(p))
        return skill

    def hit(self, row, actor, tag, skill, roll, late):
        kit = self.kits[actor]
        p = skill["parts"][0]
        special = tag == "special"
        dark = in_element(skill, self.flow.element)
        if not dark and not special:
            raise ValueError("攻击属性变化")
        active = dark and row["exceed"] == 100
        if not active and not special:
            raise ValueError("本战术仅在超越充满后攻击")
        critical = special or self.get(actor, "critical_rate") >= 1 or self.sc.setup_crits
        limit = max(self.fear, self.cfg["critical_ref_param_down"] if critical else 0)
        border = self.flow.border - limit
        stat = stat_value(kit.panel, p["parameters"]) + 5 * row["morale"][actor]
        if actor == "finish" and self.sc.mastery and "master" in kit.profile.skills:
            stat += part(kit.profile.skills["master"], "MemorySpirit")["dv"]
        # Hold attack levels of the setup/debuff skills at Lv.1. Sweep the
        # two actual finishers separately, one level below maximum by default
        # on a zero-cost summon. Levels are preparation conditions.
        rank = skill["max_level"] if self.sc.high_training else 1
        if tag in ("execute", "blast"):
            rank = max(
                1,
                skill["max_level"]
                - int(tag == "blast" and not self.sc.high_training)
                - self.sc.level_loss,
            )
        jewel = 0 if special else self.jewelry(actor, "AttackUp")
        power = skill_power(p, rank, stat, jewel, border)
        crit = self.cfg["critical_damage_rate"]
        if special:
            gain = 1.0
            weakness = 1 + p["value"][0]
            dr = hp = dp = 0
            extra = []
            defense = factor = 1.0
        else:
            weakness = self.weak
            factor = (
                1 + self.cfg["over_drive_damage_up_rate_level5"][row["level"] - 1] / 10000
                if row["level"]
                else 1.0
            )
            defense = 1 + sum(sum(s) for s in self.debuff.values())
            eye = max(self.get(actor, "eye"), self.personal_eye if actor == "finish" else 0)
            gauge = self.flow.exceed_bonus
            defines = self.flow.defines
            gain = (
                1
                + gauge["MAX_ATTACK_UP"]
                + defines["MORALE_ATTACK_UP"] / 10000 * row["morale"][actor]
                + self.zone
            )
            gain += self.get(actor, "attack") + eye + self.get(actor, "element_attack")
            gain += self.kits["field"].profile.power("DarkMark")
            gain += self.kits["recruit"].profile.power("BIYamawakiServant") * int(
                actor in row["servants"]
            )
            gain += kit.gear["AttackUp"] + kit.resonance["AttackUp"]
            if row["costs"][actor] <= 8:
                gain += self.kits["recruit"].profile.power("AttackUp")
            if tag == "execute":
                gain += flat_status(kit.profile, "AttackUp", "IsFront()")
                if eye:
                    gain += flat_status(
                        kit.profile, "AttackUp", "SpecialStatusCountByType(78)>0 && IsFront()"
                    )
                power *= p["value"][1]
            crit += max(gauge["FULL_CRITICAL_DAMAGE_UP"], self.get(actor, "crit")) + self.get(
                actor, "element_crit"
            )
            crit += (
                sum(self.kits[j].profile.power("CriticalDamageUp") for j in ("critical", "tempo"))
                + defines["FIRE_MARK_CRITICAL_DAMAGE_UP"] / 10000
            )
            if not critical:
                crit = 1.0
            dr = (
                gauge["MAX_DAMAGE_RATE_UP"]
                + defines["FIRE_MARK_DAMAGE_RATE_UP"] / 10000
                + kit.gear["DamageRateUp"]
                + kit.gear["DamageRateUpByHit"]
                + kit.resonance["DamageRateUp"]
            )
            dp = kit.gear["attack_dp"]
            hp = kit.gear["attack_hp"]
            local = funnel(part(skill, "Funnel")) + self.smile if tag == "blast" else []
            team = self.get(actor, "funnel") or []
            extra = [] if late else max([local, team], key=sum)
        unit = power * crit * weakness * factor * defense * roll
        receipt = self.target.strike(
            row["idx"], actor, skill, unit, gain, hp, dr, extra, exceeded=active, dp_bonus=dp
        )
        receipt.update(
            stat=round(stat, 2),
            border=border,
            base=power,
            crit=round(crit, 4),
            multiplier=round(gain, 5),
            defense=round(defense, 5),
            od=factor,
            critical=bool(critical),
        )
        return receipt

    def run(self, rows):
        best = 0
        windows = []
        for row in rows:
            idx = row["idx"]
            roll = self.sc.last if idx == len(rows) else self.sc.early
            records = []
            moves = [("recruit", "special", None, 0)] * (
                self.flow.ride_count if row["special"] else 0
            ) + row["moves"]
            for a, tag, _, _ in moves:
                if self.target.hp <= 0:
                    break
                sk = self.apply(row, a, tag)
                if tag not in ATTACK | {"special"}:
                    continue
                for cast in range(2 if a == "rush" else 1):
                    if self.target.hp <= 0:
                        break
                    delayed = (
                        self.sc.late_funnel
                        and tag == "barrage"
                        and self.used[tag] == 1
                        and not cast
                    )
                    records.append(self.hit(row, a, tag, sk, roll, delayed))
                    if self.flow.attacks[a, tag].debuff_at == "Main":
                        self.lower(a, sk, tag)
                if tag == "execute":
                    self.personal_eye = 0
                if tag == "blast":
                    self.smile = []
            dealt = sum(r["damage"] for r in records)
            best = max(best, dealt)
            if row["enemy"]:
                if not self.target.dp:
                    raise ValueError("破盾后仍交给敌方行动，超出本战术范围")
                self.target.dp = min(
                    self.target.initial_dp,
                    self.target.dp
                    + floor(self.target.initial_dp * self.flow.enemy[row["turn"] - 1].shield),
                )
                self.fear = 0
                if self.debuff or self.zone:
                    raise ValueError("不能跨自然回合保留爆发减益")
            windows.append(
                dict(
                    row=idx,
                    turn=row["turn"],
                    casts=records,
                    damage=dealt,
                    dp=self.target.dp,
                    hp=self.target.hp,
                    dr=round(self.target.dr, 2),
                )
            )
            if self.target.hp <= 0:
                break
            self.tick(row["costs"] if row["phase"] == "extra" else JOBS)
        win = self.target.hp <= 0
        score = calculator(self.flow.fight, windows[-1]["turn"], self.flow.rule)
        return dict(
            score=score.evaluate(best)["score"] if win else 0,
            killed=win,
            peak=best,
            peak_row=next(w["row"] for w in windows if w["damage"] == best),
            last_row=windows[-1]["row"],
            break_at=self.target.broken,
            windows=windows,
        )


def funnel(effect):
    return [effect["value"][0]] * int(effect["power"][0])
