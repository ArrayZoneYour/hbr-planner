"""Small, strict local file helpers for independently supplied JSON."""

import hashlib
import json
import math
import os
import re
from pathlib import Path


def unique_pairs(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"重复的 JSON 字段 {key!r}")
        obj[key] = value
    return obj


def finite(value):
    n = float(value)
    if not math.isfinite(n):
        raise ValueError("不允许非有限数字")
    return n


def decode(raw):
    return json.loads(
        raw.decode("utf-8-sig"),
        object_pairs_hook=unique_pairs,
        parse_constant=finite,
        parse_float=finite,
    )


def load(path, limit=48 * 1024**2):
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"找不到文件 {path}")
    if path.stat().st_size > limit:
        raise ValueError(f"文件过大 {path.name}")
    return decode(path.read_bytes())


def pretty(data):
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def write(path, contents):
    """Never overwrite an earlier player draft."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "xb", opener=lambda f, flags: os.open(f, flags, 0o600)) as out:
        out.write(contents if isinstance(contents, bytes) else contents.encode("utf-8"))


def digest(value):
    return hashlib.sha256(value).hexdigest()


def label(value):
    if (
        not isinstance(value, str)
        or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.@-]{0,115}", value)
        or ".." in value
    ):
        raise ValueError("需填写游戏内的英文标识符")
    return value


def integer(value, name, low=0, high=10**14):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} 需为 {low}–{high} 的整数")
    return value


def text(value, name, limit=180):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or not value.isprintable():
        raise ValueError(f"请核对 {name}（最多 {limit} 个可打印字符）")
    return value


def keys(data, required, optional=""):
    if not isinstance(data, dict):
        raise ValueError("此处需要 JSON 对象")
    missed = set(required.split()) - data.keys()
    extra = data.keys() - set(required.split()) - set(optional.split())
    if missed:
        raise ValueError("缺少字段 " + ", ".join(sorted(missed)))
    if extra:
        raise ValueError("不支持的字段 " + ", ".join(sorted(extra)))
