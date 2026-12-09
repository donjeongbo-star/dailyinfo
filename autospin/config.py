"""설정 로드 + 검증 (카테고리 중복, 시간 형식, 시크릿 존재 여부)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "accounts.yaml"
CHANNELS = ("wordpress", "blogger", "threads", "instagram", "naver")
BLOG_CHANNELS = ("wordpress", "blogger")


class ConfigError(Exception):
    pass


@dataclass
class Account:
    id: str
    name: str
    persona: str
    categories: list[str]
    posts_per_day: int
    coupang: bool
    channels: dict[str, dict] = field(default_factory=dict)
    data_region: str = ""          # "전국" 또는 "서울" 등 → 오늘의 돈정보 데이터로 글 작성

    def enabled_channels(self) -> dict[str, dict]:
        return {k: v for k, v in self.channels.items() if v and v.get("enabled", True)}

    def blog_channel(self) -> str | None:
        for ch in BLOG_CHANNELS:
            if ch in self.enabled_channels():
                return ch
        return None


@dataclass
class Config:
    settings: dict
    accounts: list[Account]

    def account(self, account_id: str) -> Account:
        for a in self.accounts:
            if a.id == account_id:
                return a
        raise ConfigError(f"계정 '{account_id}' 를 찾을 수 없습니다")


def secret(name: str | None, required: bool = True) -> str:
    """GitHub Secrets(환경변수)에서 값 읽기."""
    if not name:
        if required:
            raise ConfigError("시크릿 이름이 비어 있습니다")
        return ""
    val = os.environ.get(name, "")
    if required and not val:
        raise ConfigError(f"GitHub Secret '{name}' 이(가) 설정되지 않았습니다")
    return val


def load(path: Path = CONFIG_PATH) -> Config:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    settings = raw.get("settings", {})
    accounts = []
    for a in raw.get("accounts", []):
        accounts.append(Account(
            id=str(a["id"]),
            name=a.get("name", a["id"]),
            persona=a.get("persona", ""),
            categories=[str(c) for c in a.get("categories", [])],
            posts_per_day=int(a.get("posts_per_day", 1)),
            coupang=bool(a.get("coupang", False)),
            channels=a.get("channels", {}) or {},
            data_region=str(a.get("data_region", "") or ""),
        ))
    cfg = Config(settings=settings, accounts=accounts)
    validate(cfg)
    return cfg


def validate(cfg: Config, check_secrets: bool = False) -> list[str]:
    """문제가 있으면 ConfigError. check_secrets=True면 누락 시크릿 목록 반환."""
    errors: list[str] = []
    seen_ids: set[str] = set()
    cat_owner: dict[str, str] = {}
    cred_owner: dict[str, str] = {}

    for a in cfg.accounts:
        if not re.fullmatch(r"[a-z0-9_-]+", a.id):
            errors.append(f"계정 id '{a.id}' 는 영어 소문자/숫자/-/_ 만 가능합니다")
        if a.id in seen_ids:
            errors.append(f"계정 id '{a.id}' 가 중복됩니다")
        seen_ids.add(a.id)
        if not a.categories:
            errors.append(f"[{a.id}] 카테고리가 비어 있습니다")
        for c in a.categories:
            key = c.strip().lower()
            if key in cat_owner:
                errors.append(f"카테고리 '{c}' 가 '{cat_owner[key]}' 와 '{a.id}' 에 겹칩니다")
            cat_owner[key] = a.id
        if not 1 <= a.posts_per_day <= 3:
            errors.append(f"[{a.id}] posts_per_day 는 1~3 사이로 하세요 (스팸 판정 방지)")
        for ch, conf in a.enabled_channels().items():
            if ch not in CHANNELS:
                errors.append(f"[{a.id}] 알 수 없는 채널 '{ch}'")
                continue
            t = str(conf.get("time", ""))
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t):
                errors.append(f"[{a.id}/{ch}] time '{t}' 은 HH:MM 형식이어야 합니다")
            # 한 SNS 계정(토큰)을 두 오토스핀 계정이 같이 쓰면 카테고리가 섞임
            for k, v in conf.items():
                if k.endswith("_env") and k not in ("client_id_env", "client_secret_env"):
                    if (ch, v) in cred_owner and cred_owner[(ch, v)] != a.id:
                        errors.append(f"[{ch}] 시크릿 '{v}' 를 '{cred_owner[(ch, v)]}' 와 '{a.id}' 가 같이 씁니다")
                    cred_owner[(ch, v)] = a.id
        if ("instagram" in a.enabled_channels() and "wordpress" not in a.enabled_channels()
                and not os.environ.get("IMAGE_BASE_URL") and not os.environ.get("AUTOSPIN_DRY_RUN")
                and not (ROOT / "config.yaml").exists()):  # 돈정보 사이트가 있으면 사이트가 이미지 호스팅
            errors.append(f"[{a.id}] 인스타그램 이미지를 올릴 공개 주소가 필요합니다: 같은 계정에 wordpress 채널을 켜거나,"
                          " 저장소를 public으로 두고 IMAGE_BASE_URL 변수를 설정하세요")

    if errors:
        raise ConfigError("설정 오류:\n - " + "\n - ".join(errors))

    missing: list[str] = []
    if check_secrets:
        for a in cfg.accounts:
            for ch, conf in a.enabled_channels().items():
                for k, v in conf.items():
                    if k.endswith("_env") and v and not os.environ.get(v):
                        missing.append(f"{a.id}/{ch}: {v}")
    return missing
