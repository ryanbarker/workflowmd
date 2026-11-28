from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class InputSpec(BaseModel):
    name: str
    type: str = ""
    required: bool = False
    default: Any = None
    description: str = ""

    @property
    def formatted_default(self) -> str:
        if isinstance(self.default, bool):
            return str(self.default).lower()
        return "" if self.default is None else str(self.default)

    def accepts(self, value: Any) -> bool:
        # Expressions such as ${{ vars.X }} are resolved at runtime, so any type may be valid.
        if isinstance(value, str) and "${{" in value:
            return True
        if self.type == "boolean":
            return isinstance(value, bool)
        if self.type == "number":
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        if self.type == "string":
            return isinstance(value, str)
        return True


class SecretSpec(BaseModel):
    name: str
    required: bool = False
    description: str = ""


class OutputSpec(BaseModel):
    name: str
    description: str = ""


class WorkflowDefinition(BaseModel):
    name: str
    filename: str
    inputs: list[InputSpec] = Field(default_factory=list)
    secrets: list[SecretSpec] = Field(default_factory=list)
    outputs: list[OutputSpec] = Field(default_factory=list)

    @property
    def uses(self) -> str:
        return f"OWNER/REPO/.github/workflows/{self.filename}@REF"

    @classmethod
    def from_workflow(cls, raw: Any, path: Path) -> "WorkflowDefinition":
        raw = raw if isinstance(raw, dict) else {}
        # PyYAML follows YAML 1.1, so an unquoted `on` key is parsed as boolean True.
        triggers = raw.get("on", raw.get(True))
        call = triggers.get("workflow_call") if isinstance(triggers, dict) else None
        call = call or {}

        def build(model: type[BaseModel], section: str, items: Any) -> list[Any]:
            built = []
            for key, spec in (items or {}).items():
                if spec is not None and not isinstance(spec, dict):
                    raise ValueError(
                        f"{section} -> {key}: expected a mapping, got {type(spec).__name__}"
                    )
                try:
                    built.append(model(name=key, **(spec or {})))
                except ValidationError as exc:
                    raise ValueError(
                        "\n".join(
                            f"{section} -> {key} -> {err['loc'][0]}: {err['msg']}"
                            for err in exc.errors()
                        )
                    ) from exc
            return built

        return cls(
            name=raw.get("name") or path.stem,
            filename=path.name,
            inputs=build(InputSpec, "inputs", call.get("inputs")),
            secrets=build(SecretSpec, "secrets", call.get("secrets")),
            outputs=build(OutputSpec, "outputs", call.get("outputs")),
        )


def _clean_text(value: Any) -> Any:
    if value is None:
        return ""
    return value.strip() if isinstance(value, str) else value


class Example(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    title: str
    description: str = ""
    with_: dict[str, Any] = Field(default_factory=dict, alias="with")
    secrets: dict[str, str] = Field(default_factory=dict)

    _clean_description = field_validator("description", mode="before")(_clean_text)

    def caller_snippet(self, uses: str) -> str:
        job: dict[str, Any] = {"uses": uses}
        if self.with_:
            job["with"] = self.with_
        if self.secrets:
            job["secrets"] = self.secrets
        dumped = yaml.safe_dump({"jobs": {"deploy": job}}, sort_keys=False)
        return dumped.rstrip()


class WorkflowMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str = ""
    examples: list[Example] = Field(default_factory=list)

    _clean_description = field_validator("description", mode="before")(_clean_text)
