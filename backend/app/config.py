"""Application settings, loaded via Pydantic (pydantic-settings).

Values come from environment variables and an optional backend/.env file; Pydantic
handles parsing, coercion and validation.
"""

import logging
import os
from typing import List, Optional

from pydantic import AliasChoices, BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

WORK_SPACE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
logger = logging.getLogger(__name__)

_DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36 "
    "MicroMessenger/7.0.20.1781(0x6700143B) NetType/WIFI MiniProgramEnv/Windows "
    "WindowsWechat/WMPF WindowsWechat(0x63090a13) UnifiedPCWindowsWechat(0xf254210b) XWEB/26318"
)

# Two API generations run side by side on the fityun platform.
PROFILE_LEGACY = "legacy"
PROFILE_V3 = "v3"


class ResolvedOrg(BaseModel):
    """Per-organization upstream endpoint description."""

    orgid: str
    name: str = ""
    base: str
    appid: str
    mp_version: str
    language: str = ""
    profile: str = PROFILE_LEGACY

    @property
    def is_v3(self) -> bool:
        return self.profile == PROFILE_V3

    @property
    def referer(self) -> str:
        return "https://servicewechat.com/%s/%s/page-frame.html" % (
            self.appid,
            self.mp_version,
        )


class OrgOption(BaseModel):
    """A selectable organization; empty fields fall back to the global defaults."""

    orgid: str
    name: str
    base: str = ""
    appid: str = ""
    mp_version: str = ""
    language: str = ""
    profile: str = PROFILE_LEGACY

    def resolve(self, s: "Settings") -> ResolvedOrg:
        return ResolvedOrg(
            orgid=self.orgid,
            name=self.name,
            base=(self.base or s.fityun_base).rstrip("/"),
            appid=self.appid or s.appid,
            mp_version=self.mp_version or s.mp_version,
            language=self.language,
            profile=self.profile or PROFILE_LEGACY,
        )


class Settings(BaseSettings):
    redis_url: SecretStr = Field(..., min_length=1, validation_alias="REDIS_URL")

    @model_validator(mode="after")
    def validate_redis(self):
        from urllib.parse import urlsplit

        url = urlsplit(self.redis_url.get_secret_value())
        if url.scheme not in ("redis", "rediss") or not url.hostname:
            raise ValueError("REDIS_URL must be a redis:// or rediss:// connection URL")
        return self

    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = ""
    ai_model_call_limit: int = Field(8, ge=1, le=50)
    ai_tool_call_limit: int = Field(16, ge=1, le=100)

    @model_validator(mode="after")
    def validate_openai(self):
        if bool(self.openai_api_key.get_secret_value().strip()) != bool(
            self.openai_model.strip()
        ):
            raise ValueError(
                "OPENAI_API_KEY and OPENAI_MODEL must be configured together"
            )
        return self

    model_config = SettingsConfigDict(
        env_file=os.path.join(WORK_SPACE, ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Upstream mini-program API (fallback for organizations without an explicit base).
    fityun_base: str = Field(
        ..., validation_alias=AliasChoices("FITYUN_BASE", "fityun_base")
    )
    appid: str = Field(..., validation_alias=AliasChoices("FITYUN_APPID", "appid"))
    mp_version: str = Field(
        ..., validation_alias=AliasChoices("FITYUN_MP_VERSION", "mp_version")
    )
    default_orgid: str = Field(
        ..., validation_alias=AliasChoices("DEFAULT_ORG_ID", "default_orgid")
    )
    default_branchid: str = Field(
        ..., validation_alias=AliasChoices("DEFAULT_BRANCH_ID", "default_branchid")
    )
    request_timeout: float = Field(
        ..., gt=0, validation_alias=AliasChoices("REQUEST_TIMEOUT", "request_timeout")
    )
    user_agent: str = Field(
        ..., validation_alias=AliasChoices("FITYUN_USER_AGENT", "user_agent")
    )

    # Selectable organizations shown on the login page.
    # Override via env ORG_OPTIONS='[{"orgid":"...","name":"...","base":"...","profile":"v3"}]' (JSON).
    org_options: List[OrgOption] = Field(..., validation_alias="ORG_OPTIONS")

    # --- Scheduled bookings  ---
    # The trigger time is chosen by the user; the worker only fires at/after it.
    scheduler_enabled: bool = Field(..., validation_alias="SCHEDULER_ENABLED")
    task_poll_interval: float = Field(..., gt=0, validation_alias="TASK_POLL_INTERVAL")
    task_workers: int = Field(..., ge=1, le=32, validation_alias="TASK_WORKERS")
    task_max_attempts: int = Field(..., ge=1, validation_alias="TASK_MAX_ATTEMPTS")
    task_retry_seconds: float = Field(..., gt=0, validation_alias="TASK_RETRY_SECONDS")
    task_max_lead_days: int = Field(..., ge=1, validation_alias="TASK_MAX_LEAD_DAYS")
    # Server / CORS
    frontend_origin: str = Field(..., validation_alias="FRONTEND_ORIGIN")
    wechat_api_origin: str = Field(..., validation_alias="WECHAT_API_ORIGIN")
    # Session persistence
    session_backend: str = Field(..., validation_alias="SESSION_BACKEND")
    database_url: str = Field(..., validation_alias="DATABASE_URL")
    session_encryption_key: str = ""

    # --- TLS / certificate verification ---
    ssl_trust_store: bool = Field(..., validation_alias="SSL_TRUST_STORE")
    ssl_ca_bundle: str = Field("", validation_alias="SSL_CA_BUNDLE")
    ssl_verify: bool = Field(..., validation_alias="SSL_VERIFY")

    @property
    def referer(self) -> str:
        """Global fallback Referer; prefer ``org_config(orgid).referer``."""
        return "https://servicewechat.com/%s/%s/page-frame.html" % (
            self.appid,
            self.mp_version,
        )

    def org_option(self, orgid: Optional[str]) -> Optional[OrgOption]:
        oid = str(orgid or "").strip()
        if not oid:
            return None
        for opt in self.org_options:
            if str(opt.orgid) == oid:
                return opt
        return None

    def org_config(self, orgid: Optional[str] = None) -> ResolvedOrg:
        """Resolve host / appid / API generation for an organization."""
        oid = str(orgid or "").strip()
        opt = self.org_option(oid)
        if opt is None and not oid:
            opt = self.org_option(self.default_orgid)
        if opt is not None:
            return opt.resolve(self)
        logger.warning(
            "orgid=%s 未配置在 ORG_OPTIONS 中，将回退到默认 legacy 配置",
            oid,
        )
        return ResolvedOrg(
            orgid=str(orgid or self.default_orgid),
            base=self.fityun_base.rstrip("/"),
            appid=self.appid,
            mp_version=self.mp_version,
            profile=PROFILE_LEGACY,
        )

    @property
    def httpx_verify(self):
        """Value passed to httpx.Client(verify=...): path | ssl.SSLContext | bool."""
        if self.ssl_ca_bundle:
            return self.ssl_ca_bundle
        if not self.ssl_verify:
            return False
        if self.ssl_trust_store:
            try:
                import ssl

                import truststore

                return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            except Exception:
                logger.warning(
                    "SSL_TRUST_STORE=true but 'truststore' is not installed; "
                    "falling back to certifi verification. Run: pip install truststore"
                )
        return True


settings = Settings()
