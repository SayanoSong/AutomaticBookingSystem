from functools import lru_cache
from pathlib import Path
from typing import Any
import yaml

@lru_cache(maxsize=4)
def _load(locale: str = "zh-CN") -> dict[str, Any]:
    with (Path(__file__).with_name(f"{locale}.yaml")).open(encoding="utf-8") as file:
        return yaml.safe_load(file) or {}

def t(key: str, locale: str = "zh-CN", **values: Any) -> str:
    value: Any = _load(locale)
    for part in key.split("."):
        value = value[part]
    return str(value).format(**values)
