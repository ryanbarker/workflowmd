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
        # When
        names = _trigger_names(triggers)

        # Then
        assert names == expected


class TestLoadWorkflow:
    def test_loads_fixture(self, workflow_file: Path):
        # When
        workflow = _load_workflow(workflow_file)

        # Then
        assert workflow.name == "Deploy"

    @pytest.mark.parametrize(
        "content",
        ["on: workflow_call\n", "on: [push, workflow_call]\n", "on:\n  workflow_call:\n  push:\n"],
    )
    def test_accepted_forms_of_on(self, write, content):
        # Given
        path = write("w.yaml", content)

        # When
        workflow = _load_workflow(path)

        # Then
        assert workflow.filename == "w.yaml"

    def test_not_reusable_lists_found_triggers(self, write):
        # Given
        path = write("ci.yaml", "name: CI\non:\n  push:\n  pull_request:\n")

        # When
        with pytest.raises(WorkflowFileError) as excinfo:
            _load_workflow(path)

        # Then
        message = str(excinfo.value)
        assert "not a reusable workflow" in message
        assert "found: push, pull_request" in message

    def test_string_trigger_without_workflow_call(self, write):
        # Given
        path = write("w.yaml", "on: push\n")

        # When
        with pytest.raises(WorkflowFileError) as excinfo:
            _load_workflow(path)

        # Then
        assert "found: push" in str(excinfo.value)

    def test_missing_on_key(self, write):
        # Given
        path = write("w.yaml", "name: X\njobs: {}\n")

        # When
        with pytest.raises(WorkflowFileError) as excinfo:
            _load_workflow(path)

        # Then
        assert "missing the 'on' key" in str(excinfo.value)

    @pytest.mark.parametrize("content", ["- a\n- b\n", "", "just a string\n"])
    def test_top_level_must_be_mapping(self, write, content):
        # Given
        path = write("w.yaml", content)

        # When
        with pytest.raises(WorkflowFileError) as excinfo:
            _load_workflow(path)

        # Then
        assert "YAML mapping" in str(excinfo.value)

    def test_invalid_yaml(self, write):
        # Given
        path = write("w.yaml", "on: [unclosed\n")

        # When
        with pytest.raises(WorkflowFileError) as excinfo:
            _load_workflow(path)

        # Then
        assert "invalid YAML" in str(excinfo.value)

    def test_malformed_input_reports_location(self, write):
        # Given
        path = write("w.yaml", "on:\n  workflow_call:\n    inputs:\n      a:\n        type: 5\n")

        # When
        with pytest.raises(WorkflowFileError) as excinfo:
            _load_workflow(path)

        # Then
        assert "inputs -> a -> type" in str(excinfo.value)


class TestLoadMetadata:
    def test_loads_fixture(self, metadata_file: Path):
        # When
        metadata = _load_metadata(metadata_file)

        # Then
        assert len(metadata.examples) == 2

    def test_empty_file_gives_defaults(self, write):
        # Given
        path = write("m.yaml", "")

        # When
        metadata = _load_metadata(path)

        # Then
        assert metadata.examples == []

    def test_invalid_yaml(self, write):
        # Given
        path = write("m.yaml", "examples: [unclosed\n")

        # When
        with pytest.raises(MetadataFileError) as excinfo:
            _load_metadata(path)

        # Then
        assert "invalid YAML" in str(excinfo.value)

    def test_structure_errors_are_all_reported(self, write):
        # Given
        path = write(
            "m.yaml",
            "descripton: typo\nexamples:\n  - description: no title\n  - title: T\n    with: [a]\n",
        )

        # When
        with pytest.raises(MetadataFileError) as excinfo:
            _load_metadata(path)

        # Then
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
        # Given
        metadata = self.metadata(
            **{"with": {"env": "prod", "debug": True, "count": 2}, "secrets": {"token": "x"}}
        )

        # When
        _check_examples(metadata, workflow)

        # Then
        assert metadata.examples[0].with_["env"] == "prod"

    def test_no_examples_passes(self, workflow):
        # Given
        metadata = WorkflowMetadata()

        # When
        _check_examples(metadata, workflow)

        # Then
        assert metadata.examples == []

    def test_unknown_input_lists_declared(self, workflow):
        # Given
        example = {"with": {"env": "p", "colour": "red"}, "secrets": {"token": "x"}}

        # When
        problems = self.problems(workflow, **example)

        # Then
        assert problems == [
            "examples -> 0 (T): 'colour' is not a declared workflow input "
            "(declared: env, debug, count)"
        ]

    def test_unknown_secret(self, workflow):
        # Given
        example = {"with": {"env": "p"}, "secrets": {"token": "x", "nope": "y"}}

        # When
        problems = self.problems(workflow, **example)

        # Then
        assert any("'nope' is not a declared workflow secret" in p for p in problems)

    def test_missing_required_input_and_secret(self, workflow):
        # When
        problems = self.problems(workflow)

        # Then
        assert "examples -> 0 (T): required workflow input 'env' is missing" in problems
        assert "examples -> 0 (T): required workflow secret 'token' is missing" in problems

    def test_wrong_types_are_reported(self, workflow):
        # Given
        example = {"with": {"env": 5, "debug": "yes", "count": "3"}, "secrets": {"token": "x"}}

        # When
        problems = self.problems(workflow, **example)

        # Then
        assert "input 'env' expects string but got int (5)" in problems[0]
        assert "input 'debug' expects boolean but got str ('yes')" in problems[1]
        assert "input 'count' expects number but got str ('3')" in problems[2]

    def test_expressions_pass_type_checks(self, workflow):
        # Given
        metadata = self.metadata(
            **{
                "with": {"env": "${{ vars.E }}", "debug": "${{ inputs.d }}"},
                "secrets": {"token": "${{ secrets.T }}"},
            }
        )

        # When
        _check_examples(metadata, workflow)

        # Then
        assert metadata.examples[0].with_["debug"] == "${{ inputs.d }}"

    def test_all_problems_are_collected(self, workflow):
        # Given
        example = {"with": {"colour": "red", "debug": "yes"}}

        # When
        problems = self.problems(workflow, **example)

        # Then
        assert len(problems) == 4


class TestRender:
    def test_full_render(self, workflow_file: Path, metadata_file: Path, tmp_path: Path):
        # Given
        output = tmp_path / "deploy.md"

        # When
        render(workflow_file, DEFAULT_TEMPLATE, output, metadata_file)

        # Then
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
        # Given
        output = tmp_path / "deploy.md"

        # When
        render(workflow_file, DEFAULT_TEMPLATE, output)

        # Then
        text = output.read_text()
        assert text.startswith("# Deploy\n\n## Definition\n")
        assert text.endswith("## Examples\n\nNo examples provided\n")
        assert "\n\n\n" not in text

    def test_empty_sections_render_none(self, write, tmp_path: Path):
        # Given
        workflow = write("bare.yaml", "name: Bare\non:\n  workflow_call:\n")
        output = tmp_path / "bare.md"

        # When
        render(workflow, DEFAULT_TEMPLATE, output)

        # Then
        assert output.read_text().count("_None_") == 3

    def test_creates_output_directories(self, workflow_file: Path, tmp_path: Path):
        # Given
        output = tmp_path / "nested" / "dir" / "deploy.md"

        # When
        render(workflow_file, DEFAULT_TEMPLATE, output)

        # Then
        assert output.exists()

    def test_custom_template_can_include_builtin_partials(
        self, workflow_file: Path, write, tmp_path: Path
    ):
        # Given
        template = write(
            "custom.md.j2",
            '# Custom: {{ workflow.name }}\n\n{% include "partials/secrets.md.j2" %}\n',
        )
        output = tmp_path / "out.md"

        # When
        render(workflow_file, template, output)

        # Then
        text = output.read_text()
        assert text.startswith("# Custom: Deploy\n")
        assert "| `deploy-token` | yes |" in text
        assert "Inputs" not in text

    def test_custom_template_can_override_a_partial(self, workflow_file: Path, tmp_path: Path):
        # Given
        templates = tmp_path / "templates"
        (templates / "partials").mkdir(parents=True)
        (templates / "partials" / "secrets.md.j2").write_text("OVERRIDDEN\n")
        (templates / "main.md.j2").write_text('{% include "partials/secrets.md.j2" %}')
        output = tmp_path / "out.md"

        # When
        render(workflow_file, templates / "main.md.j2", output)

        # Then
        assert output.read_text() == "OVERRIDDEN\n"

    def test_template_cannot_use_undefined_variables(self, workflow_file: Path, write, tmp_path):
        # Given
        template = write("bad.md.j2", "{{ name }}")

        # When
        with pytest.raises(Exception) as excinfo:
            render(workflow_file, template, tmp_path / "out.md")

        # Then
        assert "name" in str(excinfo.value)

    def test_invalid_workflow_raises(self, write, tmp_path: Path):
        # Given
        workflow = write("ci.yaml", "on: push\n")

        # When
        with pytest.raises(WorkflowFileError) as excinfo:
            render(workflow, DEFAULT_TEMPLATE, tmp_path / "o.md")

        # Then
        assert "not a reusable workflow" in str(excinfo.value)

    def test_example_not_matching_workflow_raises(self, workflow_file: Path, write, tmp_path: Path):
        # Given
        metadata = write("m.yaml", "examples:\n  - title: T\n    with: {colour: red}\n")

        # When
        with pytest.raises(ExampleValueError) as excinfo:
            render(workflow_file, DEFAULT_TEMPLATE, tmp_path / "o.md", metadata)

        # Then
        assert any("colour" in p for p in excinfo.value.problems)


class TestCustomMetadataModel:
    class TeamMetadata(WorkflowMetadata):
        owner: str
        tags: list[str] = []

    def test_custom_fields_are_available_to_the_template(
        self, workflow_file: Path, write, tmp_path: Path
    ):
        # Given
        metadata = write("m.yaml", "owner: platform\ntags: [ci, deploy]\n")
        template = write("t.md.j2", "{{ docs.owner }}: {{ docs.tags | join(',') }}\n")
        output = tmp_path / "out.md"

        # When
        render(workflow_file, template, output, metadata, metadata_model=self.TeamMetadata)

        # Then
        assert output.read_text() == "platform: ci,deploy\n"

    def test_inherited_fields_are_optional(self, workflow_file: Path, write, tmp_path: Path):
        # Given
        metadata = write("m.yaml", "owner: platform\n")
        output = tmp_path / "out.md"

        # When
        render(workflow_file, DEFAULT_TEMPLATE, output, metadata, metadata_model=self.TeamMetadata)

        # Then
        assert "No examples provided" in output.read_text()

    def test_examples_are_still_cross_checked(self, workflow_file: Path, write, tmp_path: Path):
        # Given
        metadata = write("m.yaml", "owner: x\nexamples:\n  - title: T\n    with: {colour: red}\n")

        # When
        with pytest.raises(ExampleValueError) as excinfo:
            render(
                workflow_file,
                DEFAULT_TEMPLATE,
                tmp_path / "o.md",
                metadata,
                metadata_model=self.TeamMetadata,
            )

        # Then
        assert any("colour" in p for p in excinfo.value.problems)

    def test_missing_custom_field_is_reported(self, workflow_file: Path, write, tmp_path: Path):
        # Given
        metadata = write("m.yaml", "tags: [a]\n")

        # When
        with pytest.raises(MetadataFileError) as excinfo:
            render(
                workflow_file,
                DEFAULT_TEMPLATE,
                tmp_path / "o.md",
                metadata,
                metadata_model=self.TeamMetadata,
            )

        # Then
        assert excinfo.value.problems == ["owner: Field required"]

    def test_required_custom_field_without_metadata_file(self, workflow_file: Path, tmp_path: Path):
        # When
        with pytest.raises(MetadataFileError) as excinfo:
            render(
                workflow_file,
                DEFAULT_TEMPLATE,
                tmp_path / "o.md",
                metadata_model=self.TeamMetadata,
            )

        # Then
        assert excinfo.value.problems == ["owner: Field required"]

    def test_unknown_keys_are_still_rejected(self, workflow_file: Path, write, tmp_path: Path):
        # Given
        metadata = write("m.yaml", "owner: x\nbogus: 1\n")

        # When
        with pytest.raises(MetadataFileError) as excinfo:
            render(
                workflow_file,
                DEFAULT_TEMPLATE,
                tmp_path / "o.md",
                metadata,
                metadata_model=self.TeamMetadata,
            )

        # Then
        assert excinfo.value.problems == ["bogus: Extra inputs are not permitted"]
