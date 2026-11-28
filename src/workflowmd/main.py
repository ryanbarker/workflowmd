from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import ValidationError

from workflowmd.exceptions import ExampleValueError, MetadataFileError, WorkflowFileError
from workflowmd.models import WorkflowDefinition, WorkflowMetadata

DEFAULT_TEMPLATE = Path(__file__).parent / "templates" / "workflow.md.j2"


def _trigger_names(triggers: object) -> list[str]:
    if isinstance(triggers, str):
        return [triggers]
    if isinstance(triggers, list):
        return [str(item) for item in triggers]
    if isinstance(triggers, dict):
        return [str(key) for key in triggers]
    return []


def _load_workflow(workflow_path: Path) -> WorkflowDefinition:
    try:
        raw = yaml.safe_load(workflow_path.read_text())
    except yaml.YAMLError as exc:
        raise WorkflowFileError(f"invalid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise WorkflowFileError(
            "expected a YAML mapping at the top level, like a GitHub workflow file"
        )
    # PyYAML follows YAML 1.1, so an unquoted `on` key is parsed as boolean True.
    if "on" not in raw and True not in raw:
        raise WorkflowFileError(
            "missing the 'on' key, so this doesn't look like a GitHub workflow file"
        )
    triggers = _trigger_names(raw.get("on", raw.get(True)))
    if "workflow_call" not in triggers:
        found = ", ".join(triggers) or "none"
        raise WorkflowFileError(
            "not a reusable workflow: 'on' must include 'workflow_call' "
            f"(found: {found}). Add it like:\n"
            "      on:\n"
            "        workflow_call:\n"
            "          inputs: ..."
        )
    try:
        return WorkflowDefinition.from_workflow(raw, workflow_path)
    except ValidationError as exc:
        raise WorkflowFileError("\n".join(_format_errors(exc))) from exc
    except ValueError as exc:
        raise WorkflowFileError(str(exc)) from exc


def _format_errors(exc: ValidationError) -> list[str]:
    return [
        f"{' -> '.join(str(part) for part in err['loc']) or '(top level)'}: {err['msg']}"
        for err in exc.errors()
    ]


def _load_metadata(
    metadata_path: Path, model: type[WorkflowMetadata] = WorkflowMetadata
) -> WorkflowMetadata:
    try:
        raw = yaml.safe_load(metadata_path.read_text()) or {}
    except yaml.YAMLError as exc:
        raise MetadataFileError([f"invalid YAML: {exc}"]) from exc
    return _validate_metadata(raw, model)


def _validate_metadata(raw: object, model: type[WorkflowMetadata]) -> WorkflowMetadata:
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        raise MetadataFileError(_format_errors(exc)) from exc


def _check_examples(docs: WorkflowMetadata, workflow: WorkflowDefinition) -> None:
    problems = []
    for index, example in enumerate(docs.examples):
        label = f"examples -> {index} ({example.title})"
        for kind, declared, given in (
            ("input", workflow.inputs, example.with_),
            ("secret", workflow.secrets, example.secrets),
        ):
            names = [spec.name for spec in declared]
            for key in given:
                if key not in names:
                    problems.append(
                        f"{label}: '{key}' is not a declared workflow {kind} "
                        f"(declared: {', '.join(names) or 'none'})"
                    )
            for spec in declared:
                if spec.required and spec.name not in given:
                    problems.append(f"{label}: required workflow {kind} '{spec.name}' is missing")
        for spec in workflow.inputs:
            if spec.name in example.with_ and not spec.accepts(example.with_[spec.name]):
                value = example.with_[spec.name]
                problems.append(
                    f"{label}: input '{spec.name}' expects {spec.type} but got "
                    f"{type(value).__name__} ({value!r})"
                )
    if problems:
        raise ExampleValueError(problems)


def render(
    workflow_path: Path,
    output_path: Path,
    metadata_path: Path | None = None,
    template_path: Path = DEFAULT_TEMPLATE,
    metadata_model: type[WorkflowMetadata] = WorkflowMetadata,
) -> None:
    workflow = _load_workflow(workflow_path)
    if metadata_path:
        docs = _load_metadata(metadata_path, metadata_model)
    else:
        docs = _validate_metadata({}, metadata_model)
    _check_examples(docs, workflow)
    env = Environment(
        loader=FileSystemLoader([template_path.parent, DEFAULT_TEMPLATE.parent]),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
    )
    template = env.get_template(template_path.name)
    output = template.render(workflow=workflow, docs=docs)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(output)
