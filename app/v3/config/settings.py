"""V3-only environment parsing. Configuration never opens connections."""

from ipaddress import IPv4Address, IPv4Network, ip_address
from typing import Annotated, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator


_PRIVATE_LAN_RANGES = tuple(IPv4Network(value) for value in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"
))


class V3Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    environment: Literal["MOCK"] = "MOCK"
    allow_lan: bool = False
    allowed_networks: tuple[IPv4Network, ...] = ()
    allowed_hosts: tuple[str, ...] = ()
    storage_enabled: bool = False
    agent_enabled: bool = False
    banking_provider: Literal["local_mock", "omidbank"] = "local_mock"
    omidbank_base_url: str = "http://192.168.250.199:7060"
    omidbank_api_key: SecretStr | None = None
    omidbank_demo_users: SecretStr | None = None
    omidbank_public_key: str | None = None
    default_demo_user: str = "demo2"
    mock_banking_enabled: bool = False
    financial_workflows_enabled: bool = False
    workflow_first_enabled: bool = False
    interaction_fast_path_enabled: bool = False
    narration_enabled: bool = True
    narration_mode: Literal["disabled", "adaptive", "always"] = "adaptive"
    narration_max_tokens: int = Field(default=256, ge=32, le=1024)
    narration_timeout_seconds: int = Field(default=10, ge=1, le=60)
    narration_temperature: float = Field(default=0.3, ge=0, le=1)
    capture: bool = False
    intelligence_provider: Literal["ollama", "vllm", "mock"] = "ollama"
    ollama_url: str = "http://127.0.0.1:11434"
    vllm_url: str | None = None
    vllm_api_key: SecretStr | None = None
    database_url: SecretStr | None = None
    redis_url: SecretStr | None = None
    redis_namespace: str = Field(default="niusha:v3", pattern=r"^niusha:v3(?::[A-Za-z0-9_-]+)?$")
    storage_timeout_seconds: int = Field(default=5, ge=1, le=30)
    max_storage_connections: int = Field(default=8, ge=1, le=32)
    demo_identity_days: int = Field(default=30, ge=1, le=90)
    # Approved starting values, not benchmark results. Used by later milestones.
    model: Annotated[str, Field(min_length=1, max_length=200)] = "qwen4:35b-a3b-q4_K_M"
    llm_thinking: bool = False
    llm_streaming: bool = True
    num_ctx: int = Field(default=16384, ge=1024, le=1048576)
    max_output_tokens: int = Field(default=2048, ge=1, le=1048575)
    max_iterations: int = Field(default=8, ge=1, le=100)
    max_tool_calls: int = Field(default=20, ge=1, le=1000)
    max_concurrent_inferences: int = Field(default=1, ge=1, le=32)
    max_parallel_read_tools: int = Field(default=4, ge=1, le=32)
    compute_timeout_seconds: int = Field(default=5, ge=1, le=30)
    read_tool_timeout_seconds: int = Field(default=10, ge=1, le=120)
    inference_timeout_seconds: int = Field(default=180, ge=1, le=3600)
    run_timeout_seconds: int = Field(default=300, ge=1, le=86400)
    queue_timeout_seconds: int = Field(default=120, ge=1, le=3600)
    context_profile: Literal["chronological_adaptive", "state_first", "goal_first", "minimal"] = "chronological_adaptive"
    transaction_window_months: int = Field(default=3, ge=1, le=3)
    query_default_page_size: int = Field(default=20, ge=1, le=100)
    query_max_page_size: int = Field(default=100, ge=1, le=100)
    query_inline_rows: int = Field(default=10, ge=1, le=10)
    # Full is the comparison baseline; hybrid enables progressive discovery.
    tool_catalog_mode: Literal["full", "hybrid"] = "full"
    observability_level: Literal["MINIMAL", "STANDARD", "DEBUG"] = "DEBUG"

    @field_validator("database_url", "redis_url", "vllm_url", "vllm_api_key", mode="before")
    @classmethod
    def empty_optional_dsn(cls, value):
        return None if value == "" else value

    @field_validator("allow_lan", "storage_enabled", "agent_enabled", "mock_banking_enabled", "financial_workflows_enabled", "workflow_first_enabled", "interaction_fast_path_enabled", "capture", "llm_thinking", "llm_streaming", mode="before")
    @classmethod
    def parse_lan_flag(cls, value):
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in {"true", "false"}:
            return value.strip().lower() == "true"
        raise ValueError("Invalid V3 enable flag")

    @field_validator("allowed_hosts", mode="before")
    @classmethod
    def parse_csv(cls, value):
        if isinstance(value, str):
            return tuple(part.strip() for part in value.split(",")) if value.strip() else ()
        return value

    @field_validator("allowed_networks", mode="before")
    @classmethod
    def validate_networks(cls, value):
        if isinstance(value, str):
            value = tuple(part.strip() for part in value.split(",")) if value.strip() else ()
        if not isinstance(value, (tuple, list)):
            raise ValueError("LAN networks must be a list of explicit CIDRs")
        networks = []
        for part in value:
            if not isinstance(part, (str, IPv4Network)):
                raise ValueError("Invalid LAN network")
            text = str(part)
            if "/" not in text or not text.rsplit("/", 1)[1].isascii() or not text.rsplit("/", 1)[1].isdecimal():
                raise ValueError("LAN networks require explicit CIDR prefixes")
            network = IPv4Network(text, strict=True)
            if not any(network.subnet_of(private) for private in _PRIVATE_LAN_RANGES):
                raise ValueError("LAN networks must be RFC1918 private IPv4 networks")
            networks.append(network)
        return tuple(networks)

    @field_validator("allowed_hosts")
    @classmethod
    def validate_hosts(cls, values):
        for host in values:
            if host == "localhost":
                continue
            address = ip_address(host)
            if host != str(address) or not (address.is_loopback or (
                    isinstance(address, IPv4Address) and any(address in network for network in _PRIVATE_LAN_RANGES))):
                raise ValueError("LAN hosts must be explicit private IPv4 or loopback addresses")
        return values

    @model_validator(mode="after")
    def validate_budget(self):
        if self.banking_provider == 'omidbank':
            from ..banking.omidbank.identity import identities
            if not self.omidbank_api_key or not self.omidbank_demo_users or not self.mock_banking_enabled:
                raise ValueError('OmidBank requires demo credentials and banking enabled')
            if self.financial_workflows_enabled and not self.workflow_first_enabled:
                raise ValueError('OmidBank financial workflows require workflow-first mode')
            from ..banking.omidbank.crypto import public_key
            from pathlib import Path
            public_key(self.omidbank_public_key or Path(__file__).parents[1]/'banking/omidbank/simulator-public.pem')
            if self.default_demo_user not in identities(self): raise ValueError('Unknown default demo user')
            from urllib.parse import urlsplit
            u=urlsplit(self.omidbank_base_url)
            if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ('','/') or not ip_address(u.hostname).is_private:
                raise ValueError('OmidBank requires private simulator URL')
        if self.query_default_page_size > self.query_max_page_size:
            raise ValueError("Default query page exceeds maximum")
        if self.allow_lan and (not self.allowed_networks or not any(
                host != "localhost" and not ip_address(host).is_loopback for host in self.allowed_hosts)):
            raise ValueError("LAN access requires explicit private networks and server IP addresses")
        if self.storage_enabled and (not self.database_url or not self.database_url.get_secret_value().startswith(("postgresql://", "postgres://"))):
            raise ValueError("V3 storage requires an explicit PostgreSQL DSN")
        if self.redis_url and not self.redis_url.get_secret_value().startswith(("redis://", "rediss://")):
            raise ValueError("Invalid Redis DSN")
        if self.workflow_first_enabled and (not self.mock_banking_enabled or self.tool_catalog_mode != "hybrid"):
            raise ValueError("Workflow-first requires MOCK banking and hybrid catalog")
        if self.financial_workflows_enabled and not self.mock_banking_enabled:
            raise ValueError("Financial workflows require MOCK banking")
        if self.mock_banking_enabled and not self.agent_enabled:
            raise ValueError("Mock banking requires the V3 agent")
        if self.agent_enabled and not self.storage_enabled:
            raise ValueError("Agent requires storage")
        from urllib.parse import urlsplit
        url = urlsplit(self.ollama_url)
        import re
        if (url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password
                or url.query or url.fragment or url.path not in {"", "/"}
                or (url.port is not None and not 1 <= url.port <= 65535)):
            raise ValueError("Invalid Ollama base URL")
        host = ip_address(url.hostname)
        if not (host.is_loopback or (isinstance(host, IPv4Address) and any(host in net for net in _PRIVATE_LAN_RANGES))):
            raise ValueError("Ollama requires a literal loopback or approved private IP")
        if self.agent_enabled and self.intelligence_provider == "ollama" and (
                not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*:[A-Za-z0-9][A-Za-z0-9_.-]*", self.model)
                or re.search(r"(?i)(?:^|[.:-])cloud(?:$|[.:-])", self.model)):
            raise ValueError("Use an explicit locally installed Ollama model tag")
        if self.intelligence_provider == "vllm":
            if not self.vllm_url:
                raise ValueError("vLLM requires an explicit private base URL")
            url = urlsplit(self.vllm_url)
            if (url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password
                    or url.query or url.fragment or url.path not in {"", "/", "/v1", "/v1/"}
                    or (url.port is not None and not 1 <= url.port <= 65535)):
                raise ValueError("Invalid vLLM base URL")
            host = ip_address(url.hostname)
            if not (host.is_loopback or (isinstance(host, IPv4Address) and any(host in net for net in _PRIVATE_LAN_RANGES))):
                raise ValueError("vLLM requires a literal loopback or approved private IP")
        if not self.model.strip():
            raise ValueError("Model name must not be blank")
        if self.max_output_tokens >= self.num_ctx:
            raise ValueError("Output reserve must be smaller than context capacity")
        return self

    @classmethod
    def from_environment(cls, environment: Mapping[str, str | None]) -> "V3Settings":
        # Do not parse unrelated settings, and do not let an invalid dormant
        # option break startup when V3 is explicitly disabled.
        enabled = environment.get("NIUSHA_V3_ENABLED", "true")
        if not isinstance(enabled, str) or enabled.strip().lower() not in {"true", "false"}:
            raise ValueError("Invalid V3 enable flag")
        if enabled.strip().lower() == "false":
            return cls()
        values = {name: environment[f"NIUSHA_V3_{name.upper()}"]
                  for name in cls.model_fields if name != "enabled"
                  and f"NIUSHA_V3_{name.upper()}" in environment}
        # Hybrid MOCK runtime is workflow-first by default. Keep the explicit
        # false switch for deliberate legacy A/B benchmarking, not silent opt-out.
        if ("workflow_first_enabled" not in values
                and str(values.get("mock_banking_enabled", "false")).strip().lower() == "true"
                and values.get("tool_catalog_mode") == "hybrid"):
            values["workflow_first_enabled"] = True
        return cls.model_validate({"enabled": True, **values})
