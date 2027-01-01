"""Turn-independent hit resolution shared by EX strategies."""

from math import exp, floor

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
        self,
        idx,
        actor,
        skill,
        unit,
        gain,
        hp_bonus,
        dr_bonus,
        extra,
        *,
        exceeded,
        dp_bonus=0,
        defense=(1, 1)
    ):
        if self.hp <= 0:
            raise ValueError("敌人已倒下，不能再攻击")
        p = skill["parts"][0]
        n = skill["hit_count"]
        if type(n) is not int or n <= 0:
            raise ValueError("技能段数与分配比例不匹配")
        weights = [h["power_ratio"] for h in skill["hits"] if h["type"] == "Main"] or [1 / n] * n
        if len(weights) != n or min(weights) <= 0 or abs(sum(weights) - 1) > 0.00001:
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
                    * defense[0 if self.dp else 1]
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


def stat_value(panel, weights):
    return sum(panel[k] * v for k, v in weights.items()) / sum(weights.values())


def finish(fight, rule, target, windows):
    """Only score executed damage through the first kill, never a requested threshold."""
    best = max(w["damage"] for w in windows)
    win = target.hp <= 0
    score = calculator(fight, windows[-1]["turn"], rule)
    return dict(
        score=score.evaluate(best)["score"] if win else 0,
        killed=win,
        peak=best,
        peak_row=next(w["row"] for w in windows if w["damage"] == best),
        last_row=windows[-1]["row"],
        break_at=target.broken,
        windows=windows,
    )
