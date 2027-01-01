"""An opt-in, fixed-origin download. No account is read in this command."""

import re
import time
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .files import decode, digest, pretty, write
from .score import find_event

BASE = "https://master.hbr.quest/v1/"
TABLES = (
    "styles",
    "skills",
    "characters",
    "zhTW",
    "boosters",
    "chips",
    "accessories",
    "battle_config",
    "support_skills",
    "latent_abilities",
    "define_values",
)
LIMIT = 48 * 1024**2


class DirectOnly(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("来源发生重定向，请手动核实后在本地导入")


def download(key):
    if not re.fullmatch(r"(?:enemies/)?[A-Za-z0-9_][A-Za-z0-9_.-]{0,113}", key) or ".." in key:
        raise ValueError("文件名无效")
    request = Request(
        BASE + key + ".json", headers={"Accept": "application/json", "User-Agent": "HBR-Planner/1.0"}
    )
    with build_opener(DirectOnly()).open(request, timeout=40) as response:
        if response.geturl() != request.full_url or response.status != 200:
            raise ValueError("来源不一致或未返回完整内容")
        raw = response.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("资料超出大小限制")
    return raw


def fetch(number, out, *, reader=download, pause=time.sleep, missions=False, difficulty=40):
    """Fetch one edition and its two selected encounters serially, without retries."""
    out = Path(out)
    if out.exists():
        raise ValueError("目标已存在，请选择一个新目录")
    manifest = {}
    saved = {}

    def get(key):
        if manifest:
            pause(1)
        raw = reader(key)
        obj = decode(raw)
        if not isinstance(obj, (dict, list)) or not obj:
            raise ValueError("资料为空或格式不符")
        name = key.split("/")[-1]
        if name in saved:
            raise ValueError("资料文件名冲突")
        manifest[name] = {"url": BASE + key + ".json", "sha256": digest(raw)}
        saved[name] = raw
        return obj

    event = find_event(get("score_attack"), number)
    foes = set()
    matches = [row for row in event["battles"] if row["d"] == difficulty]
    if len(matches) != 1 or not matches[0]["b"]:
        raise ValueError("请检查下载时选择的普通战难度")
    foes.update(matches[0]["b"])
    if event.get("ex"):
        foes.update(event["ex"]["battle"]["b"])
    if not 1 <= len(foes) <= 6:
        raise ValueError("敌方数量超出支持范围，请手动导入")
    for name in sorted(foes):
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,113}", name) or ".." in name:
            raise ValueError("敌方标识无效")
        if get("enemies/" + name).get("label") != name:
            raise ValueError("敌方标识不一致")
    for name in TABLES:
        get(name)
    if missions:
        for name in ("missions", "dimension_battle"):
            if not isinstance(get(name), list):
                raise ValueError("部队任务或恒星战原表格式不符")
    out.mkdir(mode=0o700, parents=True)
    for name, raw in saved.items():
        write(out / (name + ".json"), raw)
    write(out / "sources.json", pretty(manifest))
    return {"folder": str(out), "downloaded": len(saved), "edition": number}
