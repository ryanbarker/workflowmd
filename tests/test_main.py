from pathlib import Path

import pytest

from workflowmd.exceptions import ExampleValueError, MetadataFileError, WorkflowFileError
from workflowmd.main import (
    DEFAULT_TEMPLATE,
    _check_examples,
    _load_metadata,
    _load_workflow,
    _trigger_names,
    render,
)
from workflowmd.models import Example, InputSpec, SecretSpec, WorkflowDefinition, WorkflowMetadata


class TestTriggerNames:
    @pytest.mark.parametrize(
        ("triggers", "expected"),
        [
            ("push", ["push"]),
            (["push", "workflow_call"], ["push", "workflow_call"]),
            ({"push": None, "workflow_call": {}}, ["push", "workflow_call"]),
            (None, []),
            (5, []),
        ],
    )
    def test_trigger_names(self, triggers, expected):
        assert _trigger_names(triggers) == expected


class TestLoadWorkflow:
    def test_loads_fixture(self, workflow_file: Path):
        assert _load_workflow(workflow_file).name == "Deploy"

    @pytest.mark.parametrize(
        "content",
        ["on: workflow_call\n", "on: [push, workflow_call]\n", "on:\n  workflow_call:\n  push:\n"],
    )
    def test_accepted_forms_of_on(self, write, content):
        assert _load_workflow(write("w.yaml", content)).filename == "w.yaml"

    def test_not_reusable_lists_found_triggers(self, write):
        path = write("ci.yaml", "name: CI\non:\n  push:\n  pull_request:\n")

        with pytest.raises(WorkflowFileError) as excinfo:
            _load_workflow(path)

        message = str(excinfo.value)
        assert "not a reusable workflow" in message
        assert "found: push, pull_request" in message

    def test_string_trigger_without_workflow_call(self, write):
        with pytest.raises(WorkflowFileError, match="found: push"):
            _load_workflow(write("w.yaml", "on: push\n"))

    def test_missing_on_key(self, write):
        with pytest.raises(WorkflowFileError, match="missing the 'on' key"):
            _load_workflow(write("w.yaml", "name: X\njobs: {}\n"))

    @pytest.mark.parametrize("content", ["- a\n- b\n", "", "just a string\n"])
    def test_top_level_must_be_mapping(self, write, content):
        with pytest.raises(WorkflowFileError, match="YAML mapping"):
            _load_workflow(write("w.yaml", content))

    def test_invalid_yaml(self, write):
        with pytest.raises(WorkflowFileError, match="invalid YAML"):
            _load_workflow(write("w.yaml", "on: [unclosed\n"))

    def test_malformed_input_reports_location(self, write):
        path = write("w.yaml", "on:\n  workflow_call:\n    inputs:\n      a:\n        type: 5\n")

        with pytest.raises(WorkflowFileError, match=r"inputs -> a -> type"):
            _load_workflow(path)


class TestLoadMetadata:
    def test_loads_fixture(self, metadata_file: Path):
        assert len(_load_metadata(metadata_file).examples) == 2

    def test_empty_file_gives_defaults(self, write):
        assert _load_metadata(write("m.yaml", "")).examples == []

    def test_invalid_yaml(self, write):
        with pytest.raises(MetadataFileError, match="invalid YAML"):
            _load_metadata(write("m.yaml", "examples: [unclosed\n"))

    def test_structure_errors_are_all_reported(self, write):
        path = write(
            "m.yaml",
            "descripton: typo\nexamples:\n  - description: no title\n  - title: T\n    with: [a]\n",
        )

        with pytest.raises(MetadataFileError) as excinfo:
            _load_metadata(path)

        problems = "\n".join(excinfo.value.problems)
        assert "examples -> 0 -> title: Field required" in problems
        assert "examples -> 1 -> with" in problems
        assert "descripton: Extra inputs are not permitted" in problems


class TestCheckExamples:
    @pytest.fixture
    def workflow(self) -> WorkflowDefinition:
        return WorkflowDefinition(
            name="W",
            filename="w.yaml",
            inputs=[
                InputSpec(name="env", type="string", required=True),
                InputSpec(name="debug", type="boolean"),
                InputSpec(name="count", type="number"),
            ],
            secrets=[SecretSpec(name="token", required=True), SecretSpec(name="hook")],
        )

    @staticmethod
    def metadata(**example) -> WorkflowMetadata:
        return WorkflowMetadata(examples=[Example.model_validate({"title": "T", **example})])

    def problems(self, workflow, **example) -> list[str]:
        with pytest.raises(ExampleValueError) as excinfo:
            _check_examples(self.metadata(**example), workflow)
        return excinfo.value.problems

    def test_valid_example_passes(self, workflow):
        metadata = self.metadata(
            **{"with": {"env": "prod", "debug": True, "count": 2}, "secrets": {"token": "x"}}
        )

        _check_examples(metadata, workflow)

    def test_no_examples_passes(self, workflow):
        _check_examples(WorkflowMetadata(), workflow)

    def test_unknown_input_lists_declared(self, workflow):
        problems = self.problems(
            workflow, **{"with": {"env": "p", "colour": "red"}, "secrets": {"token": "x"}}
        )

        assert problems == [
            "examples -> 0 (T): 'colour' is not a declared workflow input (declared: env, debug, count)"
        ]

    def test_unknown_secret(self, workflow):
        problems = self.problems(
            workflow, **{"with": {"env": "p"}, "secrets": {"token": "x", "nope": "y"}}
        )

        assert any("'nope' is not a declared workflow secret" in p for p in problems)

    def test_missing_required_input_and_secret(self, workflow):
        problems = self.problems(workflow)

        assert "examples -> 0 (T): required workflow input 'env' is missing" in problems
        assert "examples -> 0 (T): required workflow secret 'token' is missing" in problems

    def test_wrong_types_are_reported(self, workflow):
        problems = self.problems(
            workflow,
            **{"with": {"env": 5, "debug": "yes", "count": "3"}, "secrets": {"token": "x"}},
        )

        assert "input 'env' expects string but got int (5)" in problems[0]
        assert "input 'debug' expects boolean but got str ('yes')" in problems[1]
        assert "input 'count' expects number but got str ('3')" in problems[2]

    def test_expressions_pass_type_checks(self, workflow):
        metadata = self.metadata(
            **{
                "with": {"env": "${{ vars.E }}", "debug": "${{ inputs.d }}"},
                "secrets": {"token": "${{ secrets.T }}"},
            }
        )

        _check_examples(metadata, workflow)

    def test_all_problems_are_collected(self, workflow):
        problems = self.problems(workflow, **{"with": {"colour": "red", "debug": "yes"}})

        assert len(problems) == 4


class TestRender:
    def test_full_render(self, workflow_file: Path, metadata_file: Path, tmp_path: Path):
        output = tmp_path / "deploy.md"

        render(workflow_file, DEFAULT_TEMPLATE, output, metadata_file)

        text = output.read_text()
        assert text.startswith("# Deploy\n\nDeploys the application to the chosen environment.\n")
        assert text.index("## Definition") < text.index("### Inputs")
        assert text.index("### Inputs") < text.index("### Secrets") < text.index("### Outputs")
        assert text.index("### Outputs") < text.index("## Examples")
        assert "| `environment` | string | yes |  | Target environment to deploy to |" in text
        assert "| `python-version` | string | no | `3.12` |" in text
        assert "| `run-tests` | boolean | no | `true` |" in text
        assert "| `deploy-token` | yes |" in text
        assert "| `slack-webhook` | no |" in text
        assert "| `deploy-url` | URL of the deployed application |" in text
        assert "### Deploy to staging" in text
        assert "### Deploy to production" in text
        assert "uses: OWNER/REPO/.github/workflows/deploy.yaml@REF" in text
        assert "No examples provided" not in text
        assert text.endswith("```\n")
        assert "\n\n\n" not in text

    def test_render_without_metadata(self, workflow_file: Path, tmp_path: Path):
        output = tmp_path / "deploy.md"

        render(workflow_file, DEFAULT_TEMPLATE, output)

        text = output.read_text()
        assert text.startswith("# Deploy\n\n## Definition\n")
        assert text.endswith("## Examples\n\nNo examples provided\n")
        assert "\n\n\n" not in text

    def test_empty_sections_render_none(self, write, tmp_path: Path):
        workflow = write("bare.yaml", "name: Bare\non:\n  workflow_call:\n")
        output = tmp_path / "bare.md"

        render(workflow, DEFAULT_TEMPLATE, output)

        assert output.read_text().count("_None_") == 3

    def test_creates_output_directories(self, workflow_file: Path, tmp_path: Path):
        output = tmp_path / "nested" / "dir" / "deploy.md"

        render(workflow_file, DEFAULT_TEMPLATE, output)

        assert output.exists()

    def test_custom_template_can_include_builtin_partials(
        self, workflow_file: Path, write, tmp_path: Path
    ):
        template = write(
            "custom.md.j2",
            '# Custom: {{ workflow.name }}\n\n{% include "partials/secrets.md.j2" %}\n',
        )
        output = tmp_path / "out.md"

        render(workflow_file, template, output)

        text = output.read_text()
        assert text.startswith("# Custom: Deploy\n")
        assert "| `deploy-token` | yes |" in text
        assert "Inputs" not in text

    def test_custom_template_can_override_a_partial(
        self, workflow_file: Path, tmp_path: Path
    ):
        templates = tmp_path / "templates"
        (templates / "partials").mkdir(parents=True)
        (templates / "partials" / "secrets.md.j2").write_text("OVERRIDDEN\n")
        (templates / "main.md.j2").write_text('{% include "partials/secrets.md.j2" %}')
        output = tmp_path / "out.md"

        render(workflow_file, templates / "main.md.j2", output)

        assert output.read_text() == "OVERRIDDEN\n"

    def test_template_cannot_use_undefined_variables(self, workflow_file: Path, write, tmp_path):
        template = write("bad.md.j2", "{{ name }}")

        with pytest.raises(Exception, match="name"):
            render(workflow_file, template, tmp_path / "out.md")

    def test_invalid_workflow_raises(self, write, tmp_path: Path):
        with pytest.raises(WorkflowFileError):
            render(write("ci.yaml", "on: push\n"), DEFAULT_TEMPLATE, tmp_path / "o.md")

    def test_example_not_matching_workflow_raises(
        self, workflow_file: Path, write, tmp_path: Path
    ):
        metadata = write("m.yaml", "examples:\n  - title: T\n    with: {colour: red}\n")

        with pytest.raises(ExampleValueError):
            render(workflow_file, DEFAULT_TEMPLATE, tmp_path / "o.md", metadata)
