"""Find a burst composition from owned skill effects, never from player IDs."""

from dataclasses import dataclass
from itertools import product

from .loadout import extra_unlock

# The strategy schedules capabilities, not card names. Unsupported mechanics
# (in particular a conditional free attack) do not qualify as unconditional.
JOBS = ("recruit", "critical", "field", "finish", "tempo", "rush")
MAIN = {
    "recruit": ("dance", "blast"),
    "critical": ("flare",),
    "field": ("wave", "zone"),
    "finish": ("eye", "execute"),
    "tempo": ("cheer", "focus", "order"),
    "rush": ("expose", "shred", "barrage"),
}
OTHER = {
    "recruit": ("invite", "brace"),
    "field": ("taunt", "recover", "armor"),
    "rush": ("warm",),
}
ORB = {"guard", "charge", "morale", "defend"}
CUSTOM = {
    "recruit": {"guard", "charge"},
    "critical": {"guard"},
    "finish": {"morale"},
    "tempo": {"guard"},
}
TRAITS = {
    "recruit": {"SpecialCommandCountUp", "BIYamawakiServant"},
    "critical": {"CriticalDamageUp", "BIYamawakiServant"},
    "field": {"DarkMark", "ZoneUpEternal", "GiveDefenseDebuffUp"},
    "finish": {"GiveDefenseDebuffUp", "AttackUp"},
    "tempo": {"BorderRefPDownByAdmiral"},
    "rush": {"ByakkoDoubleActionAttackSkill", "AdditionalHitOnExtraSkill", "HealSp"},
}


def parts(row, kind):
    return [p for p in row["parts"] if p["skill_type"] == kind]


def part(row, kind):
    candidates = parts(row, kind)
    if len(candidates) != 1:
        raise ValueError("缺少唯一效果 " + kind)
    return candidates[0]


def types(row):
    return tuple(p["skill_type"] for p in row["parts"])


def branches(row):
    if types(row) not in (("SkillSwitch",), ("SkillCondition",)):
        return []
    return [s for s in row["parts"][0]["strval"] if isinstance(s, dict)]


def in_element(row, element):
    return row["parts"] and row["parts"][0]["elements"] == [element]


def identify(row, element):
    """Only map effects with an implemented ordering and branch condition."""
    if row.get("is_strval") or row.get("consume_type") != "Sp" or row["sp_cost"] < 0:
        return None
    kinds = types(row)
    target = row["target_type"]
    if row.get("passive") is not None:
        if kinds == ("MemorySpirit",):
            return "master"
        if kinds == ("DefenseUp",) and not row["passive"].get("condition"):
            return "armor"
        return None
    if kinds == ("SkillSwitch",):
        choices = [s for s in branches(row) if in_element(s, element)]
        if len(choices) == 1 and types(choices[0]) == (
            "DamageRateChangeAttackSkill",
            "DefenseDown",
        ):
            p, d = choices[0]["parts"]
            if (
                p["cond"] == "IsHitWeak()"
                and p["multipliers"]["hp"] > 1
                and d["elements"] == [element]
            ):
                return "execute"
        return None
    if kinds == ("SkillCondition",):
        paths = branches(row)
        if not paths:
            return None
        test = row["parts"][0].get("cond", "")
        if test.replace(" ", "") == "PlayedSkillCount(" + row["label"] + ")==0" and len(paths) == 3:
            base = ("CriticalRateUp", "CriticalDamageUp")
            if [types(p) for p in paths] == [
                base,
                base + ("AttackUp",),
                base + ("AttackUp", "CriticalDamageUp"),
            ] and paths[-1]["parts"][3]["elements"] == [element]:
                return "flare"
        if test == "MoraleLevel()<=5" and len(paths) == 6 and in_element(paths[-1], element):
            if types(paths[-1]) == (
                "AttackSkill",
                "DefenseDown",
                "DefenseDown",
                "Zone",
                "DefenseDown",
                "DefenseDown",
            ):
                return "zone"
        return None
    if kinds == ("AttackSkill", "Funnel") and in_element(row, element):
        funnel = row["parts"][1]
        if (
            funnel["target_type"] == "Self"
            and "SpecialStatusCountByType(155)" in row["cond"]
            and row["cond"].endswith(">=6")
        ):
            return "blast"
        if (
            funnel["target_type"] == "AllyAll"
            and funnel["target_condition"] == f"IsNatureElement({element})==1"
            and not row["cond"]
        ):
            return "barrage"
        return None
    if (
        kinds == ("BIYamawakiServant", "HealSp", "AdditionalTurn")
        and target == "AllySingleWithoutSelf"
    ):
        return "dance"
    if row.get("cond"):
        return None
    if kinds == ("BIYamawakiServant",) and target == "AllySingle":
        return "invite"
    if kinds == ("AttackUp", "AdditionalTurn") and target == "AllyFront":
        return "cheer"
    if kinds == ("AttackSkill", "AttackUp", "MindEye") and in_element(row, element):
        return "focus"
    if kinds == ("AttackUpIncludeNormal",) and target == "AllyFront" and not row["sp_cost"]:
        return "order"
    if kinds == ("AttackSkill", "Fragile") and in_element(row, element):
        return "expose"
    if (
        kinds == ("AttackSkill", "DefenseDown")
        and in_element(row, element)
        and row["parts"][1]["effect"]["exitCond"] == "Eternal"
    ):
        return "shred"
    if kinds == ("Morale",):
        return {"AllyAll": "wave", "AllySingle": "warm", "Self": "morale"}.get(target)
    if target == "Self":
        return {
            ("DefenseUp", "Funnel"): "brace",
            ("DefenseUp", "TokenSet", "Provoke"): "taunt",
            ("MindEye",): "eye",
            ("DefenseUp",): "guard",
            ("HealSp",): "charge",
        }.get(kinds)
    if kinds == ("ReviveDp", "DefenseUp") and target == "AllyFront":
        return "recover"
    return None


def passives(card, lb):
    inherent = list(card["passives"])
    for step in card["limit_break"]["bonus_per_level"]:
        if step["step"] <= lb:
            inherent.extend(b for b in step["bonus"] if b.get("parts"))
    return inherent


@dataclass
class Profile:
    job: str
    style: str
    card: dict
    lb: int
    skills: dict
    traits: dict

    def power(self, effect, default=0):
        return self.traits[effect]["power"][0] if effect in self.traits else default


def accessory_skills(catalog, equipment, element):
    found = {}
    for item in equipment.values():
        for ref in item.get("skill") or []:
            row = catalog.skills[ref["label"]]
            tag = identify(row, element)
            if tag == "armor":
                tag = "defend"
            if tag in ORB:
                found.setdefault(tag, row)
    return found


def profiles(catalog, account, equipment, element):
    groups = {job: [] for job in JOBS}
    orbs = accessory_skills(catalog, equipment, element)
    roots = {}
    relatives = {}
    owned = {sid: v for sid, v in account["styles"].items() if v["owned"]}
    for sid in sorted(owned):
        card = catalog.styles[sid]
        roots[sid] = {}
        family = relatives.setdefault(card["chara_label"], {})
        for ref in card["skills"]:
            row = catalog.skills[ref["label"]]
            tag = identify(row, element)
            if tag:
                roots[sid][tag] = row
                if not row["is_restricted"]:
                    family.setdefault(tag, row)
    for sid in sorted(owned):
        card = catalog.styles[sid]
        lb = owned[sid].get("breakthrough")
        if lb is None or element not in card["elements"] or card["tier"] != "SSR":
            continue
        traits = {p["skill_type"]: p for t in passives(card, lb) for p in t["parts"]}
        for job in JOBS:
            if job == "recruit" and not {"OverDrivePointUp", "HealSp", "AttackUp"} <= traits.keys():
                continue
            if not TRAITS[job] <= traits.keys() or not set(MAIN[job]) <= roots[sid].keys():
                continue
            family = relatives[card["chara_label"]]
            if not set(OTHER.get(job, ())) <= family.keys():
                continue
            skills = {k: roots[sid][k] for k in MAIN[job]}
            skills.update({k: family[k] for k in OTHER.get(job, ())})
            skills.update(
                {k: orbs[k] for k in sorted(CUSTOM.get(job, set()) | {"defend"}) if k in orbs}
            )
            if "defend" not in skills:
                continue
            if job == "finish":
                unlock = extra_unlock(card, skills["eye"]["label"])
                if unlock is None or lb < unlock:
                    continue
                char = card["chara_label"]
                if account.get("skill_state", {}).get(char + "|master"):
                    for name, skill in catalog.skills.items():
                        if (
                            name.startswith(char + "Masterly")
                            and identify(skill, element) == "master"
                        ):
                            skills["master"] = skill
            if job == "recruit":
                special = traits["SpecialCommandCountUp"]
                refs = [v for v in special["strval"] if isinstance(v, dict)]
                if len(refs) != 1 or types(refs[0]) != ("PenetrationCriticalAttack", "FearOfDevil"):
                    continue
                skills["special"] = refs[0]
            groups[job].append(Profile(job, sid, card, lb, skills, traits))
    return groups


def parties(groups):
    for team in product(*(groups[job] for job in JOBS)):
        if len({p.card["chara_label"] for p in team}) == len(JOBS):
            yield {p.job: p for p in team}
