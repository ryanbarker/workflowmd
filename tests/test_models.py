from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from workflowmd.models import (
    Example,
    InputSpec,
    WorkflowDefinition,
    WorkflowMetadata,
)


class TestInputSpecFormattedDefault:
    @pytest.mark.parametrize(
        ("default", "expected"),
        [(True, "true"), (False, "false"), (None, ""), ("3.12", "3.12"), (5, "5")],
    )
    def test_formats_default(self, default, expected):
        # Given
        spec = InputSpec(name="x", default=default)

        # When
        formatted = spec.formatted_default

        # Then
        assert formatted == expected


class TestInputSpecAccepts:
    @pytest.mark.parametrize(
        ("type_", "value", "expected"),
        [
            ("string", "a", True),
            ("string", 3.12, False),
            ("string", 5, False),
            ("boolean", True, True),
            ("boolean", "yes", False),
            ("number", 5, True),
            ("number", 1.5, True),
            ("number", True, False),
            ("number", "5", False),
            ("", object(), True),
            ("choice", "anything", True),
        ],
    )
    def test_type_checks(self, type_, value, expected):
        # Given
        spec = InputSpec(name="x", type=type_)

        # When
        accepted = spec.accepts(value)

        # Then
        assert accepted is expected

    @pytest.mark.parametrize("type_", ["string", "boolean", "number"])
    def test_expressions_are_always_accepted(self, type_):
        # Given
        spec = InputSpec(name="x", type=type_)

        # When
        accepted = spec.accepts("${{ vars.THING }}")

        # Then
        assert accepted


class TestWorkflowDefinition:
    def test_parses_fixture(self, workflow_file: Path):
        # Given
        raw = yaml.safe_load(workflow_file.read_text())

        # When
        workflow = WorkflowDefinition.from_workflow(raw, workflow_file)

        # Then
        assert workflow.name == "Deploy"
        assert workflow.filename == "deploy.yaml"
        assert [i.name for i in workflow.inputs] == ["environment", "python-version", "run-tests"]
        assert [s.name for s in workflow.secrets] == ["deploy-token", "slack-webhook"]
        assert [o.name for o in workflow.outputs] == ["deploy-url"]

    def test_input_details(self, workflow_file: Path):
        # Given
        raw = yaml.safe_load(workflow_file.read_text())

        # When
        workflow = WorkflowDefinition.from_workflow(raw, workflow_file)

        # Then
        environment, python_version, run_tests = workflow.inputs
        assert (environment.type, environment.required, environment.default) == (
            "string",
            True,
            None,
        )
        assert (python_version.required, python_version.default) == (False, "3.12")
        assert (run_tests.type, run_tests.default) == ("boolean", True)
        assert workflow.secrets[0].required is True
        assert workflow.secrets[1].required is False

    def test_name_falls_back_to_file_stem(self):
        # Given
        raw = {"on": {"workflow_call": None}}

        # When
        workflow = WorkflowDefinition.from_workflow(raw, Path("build.yaml"))

        # Then
        assert workflow.name == "build"

    def test_workflow_call_without_sections(self):
        # Given
        raw = {"name": "Bare", "on": {"workflow_call": None}}

        # When
        workflow = WorkflowDefinition.from_workflow(raw, Path("bare.yaml"))

        # Then
        assert workflow.inputs == []
        assert workflow.secrets == []
        assert workflow.outputs == []

    def test_on_key_parsed_as_boolean_true(self):
        # Given
        raw = yaml.safe_load("on:\n  workflow_call:\n    inputs:\n      a: {type: string}\n")
        assert True in raw

        # When
        workflow = WorkflowDefinition.from_workflow(raw, Path("w.yaml"))

        # Then
        assert [i.name for i in workflow.inputs] == ["a"]

    def test_null_input_spec_is_allowed(self):
        # Given
        raw = {"on": {"workflow_call": {"inputs": {"a": None}}}}

        # When
        workflow = WorkflowDefinition.from_workflow(raw, Path("w.yaml"))

        # Then
        assert workflow.inputs[0].name == "a"

    def test_uses_placeholder(self):
        # Given
        workflow = WorkflowDefinition(name="x", filename="deploy.yaml")

        # When
        uses = workflow.uses

        # Then
        assert uses == "OWNER/REPO/.github/workflows/deploy.yaml@REF"

    def test_invalid_field_reports_location(self):
        # Given
        raw = {"on": {"workflow_call": {"inputs": {"a": {"type": 5}}}}}

        # When
        with pytest.raises(ValueError) as excinfo:
            WorkflowDefinition.from_workflow(raw, Path("w.yaml"))

        # Then
        assert "inputs -> a -> type" in str(excinfo.value)

    def test_non_mapping_spec_is_rejected(self):
        # Given
        raw = {"on": {"workflow_call": {"inputs": {"a": 7}}}}

        # When
        with pytest.raises(ValueError) as excinfo:
            WorkflowDefinition.from_workflow(raw, Path("w.yaml"))

        # Then
        assert "inputs -> a: expected a mapping" in str(excinfo.value)


class TestExample:
    def test_with_alias(self):
        # Given
        raw = {"title": "T", "with": {"a": 1}}

        # When
        example = Example.model_validate(raw)

        # Then
        assert example.with_ == {"a": 1}

    def test_title_is_required(self):
        # Given
        raw = {"description": "no title"}

        # When
        with pytest.raises(ValidationError) as excinfo:
            Example.model_validate(raw)

        # Then
        assert "title" in str(excinfo.value)

    def test_unknown_keys_are_rejected(self):
        # Given
        raw = {"title": "T", "bogus": 1}

        # When
        with pytest.raises(ValidationError) as excinfo:
            Example.model_validate(raw)

        # Then
        assert "bogus" in str(excinfo.value)

    def test_description_is_stripped_and_none_becomes_empty(self):
        # When
        stripped = Example(title="T", description="  hi \n")
        empty = Example(title="T", description=None)

        # Then
        assert stripped.description == "hi"
        assert empty.description == ""

    def test_caller_snippet(self):
        # Given
        example = Example.model_validate(
            {
                "title": "T",
                "with": {"environment": "staging", "run-tests": False},
                "secrets": {"deploy-token": "${{ secrets.TOKEN }}"},
            }
        )

        # When
        snippet = yaml.safe_load(example.caller_snippet("OWNER/REPO/.github/workflows/d.yaml@REF"))

        # Then
        assert snippet == {
            "jobs": {
                "deploy": {
                    "uses": "OWNER/REPO/.github/workflows/d.yaml@REF",
                    "with": {"environment": "staging", "run-tests": False},
                    "secrets": {"deploy-token": "${{ secrets.TOKEN }}"},
                }
            }
        }

    def test_caller_snippet_omits_empty_sections(self):
        # Given
        example = Example(title="T")

        # When
        snippet = example.caller_snippet("x@REF")

        # Then
        assert "with" not in snippet
        assert "secrets" not in snippet


class TestWorkflowMetadata:
    def test_defaults(self):
        # When
        metadata = WorkflowMetadata()

        # Then
        assert metadata.description == ""
        assert metadata.examples == []

    def test_parses_fixture(self, metadata_file: Path):
        # Given
        raw = yaml.safe_load(metadata_file.read_text())

        # When
        metadata = WorkflowMetadata.model_validate(raw)

        # Then
        assert metadata.description.startswith("Deploys the application")
        assert [e.title for e in metadata.examples] == ["Deploy to staging", "Deploy to production"]

    def test_unknown_top_level_key_is_rejected(self):
        # Given
        raw = {"descripton": "typo"}

        # When
        with pytest.raises(ValidationError) as excinfo:
            WorkflowMetadata.model_validate(raw)

        # Then
        assert "descripton" in str(excinfo.value)
