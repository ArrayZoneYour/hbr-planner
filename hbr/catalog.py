"""Resolve local JP tables. No game login, service client or global data directory."""

from collections import defaultdict
from pathlib import Path

from .account import review_account
from .files import decode, digest, label, pretty, write
from .score import encounter, find_event


def indexed(rows):
    result = {}
    for row in rows:
        key = label(row["label"])
        if key in result:
            raise ValueError(f"重复资料 {key}")
        result[key] = row
    return result


PRESENTATION = {"team", "role", "chara", "style", "image"}


def skill_rows(node):
    if isinstance(node, list):
        for item in node:
            yield from skill_rows(item)
    if isinstance(node, dict):
        if {"id", "label", "parts", "sp_cost"} <= node.keys():
            yield node
        for item in node.values():
            if isinstance(item, (dict, list)):
                yield from skill_rows(item)


def skill_index(styles, skills):
    """Keep the playable root ahead of an embedded conditional reference."""
    variants = {}
    for row in skill_rows([skills, styles]):
        key = row["label"], bool(row.get("is_strval"))
        raw = {k: v for k, v in row.items() if k not in PRESENTATION}
        if variants.setdefault(key, raw) != raw:
            raise ValueError(f"Conflicting skill definitions for {key}")
    return {label: variants.get((label, False), raw) for (label, _), raw in variants.items()}


class Catalog:
    def __init__(self, path):
        self.root = Path(path)
        self.hashes = {}
        self.absent = set()
        self.styles = indexed(self.read("styles"))
        skills = self.read("skills")
        direct = indexed(skills)
        self.skills = skill_index(list(self.styles.values()), skills)
        self.zh = self.read("zhTW", optional=True) or {}
        self.owners = defaultdict(list)
        for sid, row in self.styles.items():
            for skill in row.get("skills", []):
                self.owners[skill["label"]].append(sid)
                if direct.get(skill["label"], {}).get("id") != skill["id"]:
                    raise ValueError(f"{sid} 引用的技能与主表不符")

    def _bytes(self, key, optional=False):
        path = self.root / (label(key) + ".json")
        if optional and not path.exists() and not path.is_symlink():
            return None
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"缺少本机表 {path.name}，需要普通 JSON 文件")
        if path.stat().st_size > 48 * 1024**2:
            raise ValueError(f"文件过大 {path.name}")
        return path.read_bytes()

    def read(self, key, optional=False):
        raw = self._bytes(key, optional)
        if raw is None:
            self.absent.add(key)
            return None
        data = decode(raw)
        self.hashes[key] = digest(raw)
        return data

    def check_snapshot(self, expected):
        """A long search must not silently publish a mixture of two table versions."""
        if (self.hashes != expected or
                any(self._bytes(k, optional=True) is not None for k in self.absent) or
                any(digest(self._bytes(k)) != sha for k, sha in expected.items())):
            raise ValueError("排轴期间资料发生变化，请用同一份资料重算")

    def title(self, group, row):
        return self.zh.get(group, {}).get("name", {}).get(row["label"]) or row["name"]

    def char_name(self, row):
        char = row["chara_label"]
        names = self.zh.get("character", {})
        name = "".join(
            names.get(k, {}).get(char, "") or "" for k in ("lastname", "middlename", "firstname")
        )
        return name or row["chara"].split("—")[0].strip()

    def style(self, sid):
        r = self.styles[sid]
        return {
            "id": sid,
            "character": r["chara_label"],
            "name": self.char_name(r),
            "style": self.title("card", r),
            "team": r["team"],
            "tier": r["tier"],
            "role": r["role"],
            "elements": r["elements"],
            "skills": [sk["label"] for sk in r["skills"]],
        }

    def skill(self, key):
        r = self.skills[key]
        return {
            "id": key,
            "name": self.title("skill", r),
            "owners": list(self.owners[key]),
            **{
                k: r.get(k)
                for k in (
                    "sp_cost",
                    "consume_type",
                    "is_restricted",
                    "use_count",
                    "interval_turn",
                    "hit_count",
                    "target_type",
                    "cond",
                    "max_level",
                    "desc",
                )
            },
            "parts": [p["skill_type"] for p in r.get("parts", [])],
        }

    def search(self, query, account=None):
        if not query.strip():
            raise ValueError("请输入角色名、风格 ID、属性或技能名")
        if account is not None:
            review_account(account, self.styles)
        q = query.casefold()
        result = []
        for sid, r in self.styles.items():
            if account is not None and not account["styles"].get(sid, {}).get("owned"):
                continue
            style = self.style(sid)
            skills = [self.skill(k) for k in style["skills"]]
            if (
                q
                in str(
                    [style, r.get("name"), r.get("chara"), [(s["id"], s["name"]) for s in skills]]
                ).casefold()
            ):
                result.append(dict(style, skills=skills))
        return result

    def event(self, number):
        raw = self.read("score_attack", optional=True)
        return find_event(raw if raw is not None else self.read("event"), number)

    def gear(self):
        result = {}
        for group in ("accessories", "boosters", "chips"):
            for key, item in indexed(self.read(group)).items():
                if key in result:
                    raise ValueError(f"重复的装备标识 {key}")
                result[key] = dict(item, kind=group)
        return result

    def facts(self, account, event_number, at, difficulty=40):
        """Build compact facts, never include account provenance or source paths."""
        review_account(account, self.styles)
        event = self.event(event_number)
        fights = {}
        enemies = {}
        for mode in ("normal", "ex"):
            if mode == "ex" and not event.get("ex"):
                continue
            f = encounter(event, mode, at, difficulty)
            fights[mode] = f
            for enemy in f["battle"]["b"]:
                if enemy in enemies:
                    continue
                raw = self.read(enemy)
                if raw["label"] != enemy:
                    raise ValueError(f"敌方文件与 {enemy} 不一致")
                enemies[enemy] = {
                    k: raw.get(k)
                    for k in ("label", "name", "base_param", "resistances", "skills", "pattern", "bars")
                }
        owned = {s: self.style(s) for s, v in account["styles"].items() if v["owned"]}
        if len({s["character"] for s in owned.values()}) < 6:
            raise ValueError("请至少登记六名不同角色的持有风格")
        abilities = {k: self.skill(k) for v in owned.values() for k in v["skills"]}
        cfg = self.read("battle_config")["asset"]
        battle = {k: v for k, v in cfg.items() if k.startswith(("sp_", "over_drive_", "critical_"))}
        return {
            "schema": "hbr-facts-1",
            "account": account,
            "styles": owned,
            "skills": abilities,
            "fights": fights,
            "enemies": enemies,
            "battle": battle,
            "table_sha256": dict(self.hashes),
            "limits": [
                "技能简表只描述基础费用和效果类型，条件及倍率需回查原表。",
                "未填技能与战斗状态不能假设已解锁。",
                "没有包含答案或战绩。反馈请单独保存。",
            ],
        }


def prepare(catalog, account, number, at, difficulty, out):
    facts = catalog.facts(account, number, at, difficulty)
    out = Path(out)
    if out.exists():
        raise ValueError("输出目录已存在，请另选目录")
    out.mkdir(parents=True, mode=0o700)
    for name in ("account", "styles", "skills", "fights", "enemies", "battle"):
        write(out / (name + ".json"), pretty(facts.pop(name)))
    facts["input_sha256"] = {p.name: digest(p.read_bytes()) for p in sorted(out.glob("*.json"))}
    write(out / "manifest.json", pretty(facts))
    ex = facts_question(number, at, difficulty)
    write(out / "question.txt", ex + "\n")
    return {"saved": str(out), "files": list(facts["input_sha256"]) + ["manifest.json", "question.txt"]}


def facts_question(number, at, difficulty):
    return f"""按我的持有角色和装备，帮我排《绯染天空》日服第 {number} 期普通和 EX 的轴。
按 {at} 的规则。普通难度 {difficulty} 先解锁 EX，EX 拿齐单次奖励，分数能高尽量高。
请先查同目录中的库存、技能、敌人和规则。列出缺项，别假定我有没填的风格。
给一条按前左、前中、前右、后左、后中、后右写的路线。自然、追加、OD 每动分开。
算清技能目标、SP 与 OD、敌方异常和承伤。列出达标所需的单动伤害、证据和不确定项。
先保存原稿，再按 docs/plan.md 在本地检查、记录修订。不能把计算通过当成实战达标。"""
