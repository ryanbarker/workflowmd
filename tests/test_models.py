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
        assert InputSpec(name="x", default=default).formatted_default == expected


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
        assert InputSpec(name="x", type=type_).accepts(value) is expected

    @pytest.mark.parametrize("type_", ["string", "boolean", "number"])
    def test_expressions_are_always_accepted(self, type_):
        assert InputSpec(name="x", type=type_).accepts("${{ vars.THING }}")


class TestWorkflowDefinition:
    def test_parses_fixture(self, workflow_file: Path):
        raw = yaml.safe_load(workflow_file.read_text())

        workflow = WorkflowDefinition.from_workflow(raw, workflow_file)

        assert workflow.name == "Deploy"
        assert workflow.filename == "deploy.yaml"
        assert [i.name for i in workflow.inputs] == ["environment", "python-version", "run-tests"]
        assert [s.name for s in workflow.secrets] == ["deploy-token", "slack-webhook"]
        assert [o.name for o in workflow.outputs] == ["deploy-url"]

    def test_input_details(self, workflow_file: Path):
        raw = yaml.safe_load(workflow_file.read_text())

        workflow = WorkflowDefinition.from_workflow(raw, workflow_file)
        environment, python_version, run_tests = workflow.inputs

        assert (environment.type, environment.required, environment.default) == ("string", True, None)
        assert (python_version.required, python_version.default) == (False, "3.12")
        assert (run_tests.type, run_tests.default) == ("boolean", True)
        assert workflow.secrets[0].required is True
        assert workflow.secrets[1].required is False

    def test_name_falls_back_to_file_stem(self):
        raw = {"on": {"workflow_call": None}}

        workflow = WorkflowDefinition.from_workflow(raw, Path("build.yaml"))

        assert workflow.name == "build"

    def test_workflow_call_without_sections(self):
        raw = {"name": "Bare", "on": {"workflow_call": None}}

        workflow = WorkflowDefinition.from_workflow(raw, Path("bare.yaml"))

        assert workflow.inputs == workflow.secrets == workflow.outputs == []

    def test_on_key_parsed_as_boolean_true(self):
        raw = yaml.safe_load("on:\n  workflow_call:\n    inputs:\n      a: {type: string}\n")
        assert True in raw

        workflow = WorkflowDefinition.from_workflow(raw, Path("w.yaml"))

        assert [i.name for i in workflow.inputs] == ["a"]

    def test_null_input_spec_is_allowed(self):
        raw = {"on": {"workflow_call": {"inputs": {"a": None}}}}

        workflow = WorkflowDefinition.from_workflow(raw, Path("w.yaml"))

        assert workflow.inputs[0].name == "a"

    def test_uses_placeholder(self):
        workflow = WorkflowDefinition(name="x", filename="deploy.yaml")

        assert workflow.uses == "OWNER/REPO/.github/workflows/deploy.yaml@REF"

    def test_invalid_field_reports_location(self):
        raw = {"on": {"workflow_call": {"inputs": {"a": {"type": 5}}}}}

        with pytest.raises(ValueError, match=r"inputs -> a -> type"):
            WorkflowDefinition.from_workflow(raw, Path("w.yaml"))

    def test_non_mapping_spec_is_rejected(self):
        raw = {"on": {"workflow_call": {"inputs": {"a": 7}}}}

        with pytest.raises(ValueError, match=r"inputs -> a: expected a mapping"):
            WorkflowDefinition.from_workflow(raw, Path("w.yaml"))


class TestExample:
    def test_with_alias(self):
        example = Example.model_validate({"title": "T", "with": {"a": 1}})

        assert example.with_ == {"a": 1}

    def test_title_is_required(self):
        with pytest.raises(ValidationError):
            Example.model_validate({"description": "no title"})

    def test_unknown_keys_are_rejected(self):
        with pytest.raises(ValidationError):
            Example.model_validate({"title": "T", "bogus": 1})

    def test_description_is_stripped_and_none_becomes_empty(self):
        assert Example(title="T", description="  hi \n").description == "hi"
        assert Example(title="T", description=None).description == ""

    def test_caller_snippet(self):
        example = Example.model_validate(
            {
                "title": "T",
                "with": {"environment": "staging", "run-tests": False},
                "secrets": {"deploy-token": "${{ secrets.TOKEN }}"},
            }
        )

        snippet = yaml.safe_load(example.caller_snippet("OWNER/REPO/.github/workflows/d.yaml@REF"))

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
        snippet = Example(title="T").caller_snippet("x@REF")

        assert "with" not in snippet
        assert "secrets" not in snippet


class TestWorkflowMetadata:
    def test_defaults(self):
        metadata = WorkflowMetadata()

        assert metadata.description == ""
        assert metadata.examples == []

    def test_parses_fixture(self, metadata_file: Path):
        metadata = WorkflowMetadata.model_validate(yaml.safe_load(metadata_file.read_text()))

        assert metadata.description.startswith("Deploys the application")
        assert [e.title for e in metadata.examples] == ["Deploy to staging", "Deploy to production"]

    def test_unknown_top_level_key_is_rejected(self):
        with pytest.raises(ValidationError, match="descripton"):
            WorkflowMetadata.model_validate({"descripton": "typo"})
