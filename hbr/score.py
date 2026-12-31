"""Score Attack arithmetic. An input is one action window after damage caps."""

import math
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction

from .files import integer


def when(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.utcoffset() is None:
        raise ValueError("日期需要时区，例如 2026-12-28T20:00+09:00")
    return dt


def active(entry, instant):
    return when(entry["in_date"]) <= instant <= when(entry["out_date"])


def find_event(raw, number):
    integer(number, "期数", 1, 99999)
    events = raw if isinstance(raw, list) else [raw]
    matches = [ev for ev in events if ev["label"] == f"scoreAttack{number}"]
    if len(matches) != 1:
        raise ValueError("缺少对应期数或期数重复")
    return matches[0]


def encounter(event, mode, at, difficulty=40):
    """Resolve rule letters inside the active period only."""
    if mode not in ("normal", "ex"):
        raise ValueError("mode 应为 normal 或 ex")
    instant = when(at)
    if not active(event, instant):
        raise ValueError("所选时间不在本期内")
    section = event.get("ex") if mode == "ex" else event
    if not section or not active(section, instant):
        raise ValueError("该时间没有此模式")
    if mode == "normal":
        rows = [b for b in section["battles"] if b["d"] == integer(difficulty, "难度", 1, 999)]
        if len(rows) != 1:
            raise ValueError("请检查普通难度")
        battle = rows[0]
    else:
        battle = section["battle"]
    rules = [r for r in section["rules"] if active(r, instant)]
    if len(rules) > 26:
        raise ValueError("规则条数不支持")
    goals = [r["score"] for r in section["highscore"] if r["loop"] == 0]
    return {
        "event": event["label"],
        "mode": mode,
        "at": at,
        "battle": battle,
        "rules": {chr(65 + i): r for i, r in enumerate(rules)},
        "bonus": [r for r in section.get("bonus", []) if active(r, instant)],
        "calc": section["score_calc"],
        "od_desc": section.get("od_desc", ""),
        "unlock_ex": (event.get("ex") or {}).get("unlock"),
        "highest_single": max(goals, default=None),
    }


@dataclass(frozen=True)
class Score:
    mode: str
    base: int
    factor: int
    grade: int
    cap: int
    coefficient: float
    norm: float = 1

    def evaluate(self, damage):
        integer(damage, "单动伤害")
        scaled = damage
        scale = 10000 if self.mode == "ex" else 1
        if self.cap and damage > self.cap:
            if self.mode == "ex":
                base = self.norm * 2.7183 / 10000
                if base <= 1:
                    raise ValueError("EX 压缩参数未支持")
                scaled = self.cap * math.log(damage / self.cap * base, base)
            else:
                scaled = self.cap * (1 + math.log(damage / self.cap))
        if scaled == damage:
            bonus = math.floor(damage * Fraction(str(self.coefficient)) / scale)
        else:
            bonus = math.floor(scaled * self.coefficient / scale)
        return {
            "damage": damage,
            "bonus": bonus,
            "base": self.base,
            "grade": self.grade,
            "turn_factor": self.factor / 10000,
            "score": (self.base + bonus) * self.factor * (100 + self.grade) // 1000000,
        }

    def threshold(self, target):
        integer(target, "目标分数", 1)
        lo, hi = 0, 10**14
        if self.evaluate(hi)["score"] < target:
            raise ValueError("计算范围内达不到目标")
        while lo < hi:
            mid = (lo + hi) // 2
            if self.evaluate(mid)["score"] >= target:
                hi = mid
            else:
                lo = mid + 1
        return dict(
            self.evaluate(lo), target=target, previous=self.evaluate(lo - 1)["score"] if lo else None
        )


def calculator(facts, turn, rule, no_break=False):
    """Only one optional rule. The grade changes points, not assumed damage."""
    mode = facts["mode"]
    c, b = facts["calc"], facts["battle"]
    integer(turn, "自然回合", 1, 999)
    if rule == "none":
        r = {}
    elif rule in facts["rules"]:
        r = facts["rules"][rule]
    else:
        raise ValueError("这个半期没有指定的规则")
    if r.get("type") == "LimitTurnCount" and turn > r["arg"]:
        raise ValueError("超过挑战回合上限")
    grade = integer(r.get("grade", 0), "规则系数", 0, 10000)
    if mode == "ex":
        if no_break:
            raise ValueError("EX 不适用无破盾奖励")
        turns = list(zip(c["rtl"], c["tsbl"], strict=True))
        if not turns or sorted(set(c["rtl"])) != c["rtl"] or turn > turns[-1][0]:
            raise ValueError("EX 回合不适用")
        factor = next(v for end, v in turns if turn <= end)
        return Score(mode, c["csb"], factor, grade, c["db"], c["tmdc"], c["dbnc"])
    if mode != "normal" or c.get("calc_ver") != 2 or b.get("dbnc", 1) != 1:
        raise ValueError("普通计分版本不支持")
    pivot = c["btcfr"]
    integer(turn, "本局回合", 1, b["tl"])
    if not 1 < pivot <= b["tl"]:
        raise ValueError("回合倍率分段不支持")
    if turn <= pivot:
        rate = c["btr"] + Fraction((pivot - turn) * (c["max_tr"] - c["btr"]), pivot - 1)
    else:
        rate = c["min_tr"] + Fraction((b["tl"] - turn) * (c["btr"] - c["min_tr"]), b["tl"] - pivot)
    factor = math.floor(rate / 100 + Fraction(1, 2)) * 100
    return Score(mode, b["ds"] + (b["nbb"] if no_break else 0), factor, grade, b["db"], c["tmdc"])
