from pathlib import Path

import pytest

from workflowmd import cli
from workflowmd.main import DEFAULT_TEMPLATE


class TestBuildParser:
    def test_defaults(self):
        # Given
        argv = ["wf.yaml", "-o", "out.md"]

        # When
        args = cli.build_parser().parse_args(argv)

        # Then
        assert args.workflow == Path("wf.yaml")
        assert args.output == Path("out.md")
        assert args.template == DEFAULT_TEMPLATE
        assert args.metadata is None

    @pytest.mark.parametrize("flag", ["-m", "--metadata"])
    def test_metadata_flag(self, flag):
        # Given
        argv = ["wf.yaml", flag, "meta.yaml", "-o", "out.md"]

        # When
        args = cli.build_parser().parse_args(argv)

        # Then
        assert args.metadata == Path("meta.yaml")

    @pytest.mark.parametrize("flag", ["-t", "--template"])
    def test_template_flag(self, flag):
        # Given
        argv = ["wf.yaml", flag, "t.j2", "-o", "out.md"]

        # When
        args = cli.build_parser().parse_args(argv)

        # Then
        assert args.template == Path("t.j2")

    def test_output_is_required(self):
        # Given
        argv = ["wf.yaml"]

        # When
        with pytest.raises(SystemExit) as excinfo:
            cli.build_parser().parse_args(argv)

        # Then
        assert excinfo.value.code == 2


class TestMain:
    @staticmethod
    def run(monkeypatch, *argv: str) -> None:
        monkeypatch.setattr("sys.argv", ["workflowmd", *argv])
        cli.main()

    def test_success(self, monkeypatch, workflow_file, metadata_file, tmp_path):
        # Given
        output = tmp_path / "out.md"

        # When
        self.run(monkeypatch, str(workflow_file), "-m", str(metadata_file), "-o", str(output))

        # Then
        assert output.read_text().startswith("# Deploy")

    def test_workflow_error_is_reported(self, monkeypatch, write, tmp_path):
        # Given
        workflow = write("ci.yaml", "on: push\n")

        # When
        with pytest.raises(SystemExit) as excinfo:
            self.run(monkeypatch, str(workflow), "-o", str(tmp_path / "out.md"))

        # Then
        message = str(excinfo.value.code)
        assert message.startswith(f"error: invalid workflow file {workflow}:")
        assert "  - not a reusable workflow" in message

    def test_metadata_error_is_reported(self, monkeypatch, workflow_file, write, tmp_path):
        # Given
        metadata = write("m.yaml", "bogus: 1\n")

        # When
        with pytest.raises(SystemExit) as excinfo:
            self.run(
                monkeypatch, str(workflow_file), "-m", str(metadata), "-o", str(tmp_path / "o.md")
            )

        # Then
        message = str(excinfo.value.code)
        assert message.startswith(f"error: invalid metadata file {metadata}:")
        assert "  - bogus: Extra inputs are not permitted" in message

    def test_example_value_error_is_reported(self, monkeypatch, workflow_file, write, tmp_path):
        # Given
        metadata = write("m.yaml", "examples:\n  - title: T\n    with: {colour: red}\n")

        # When
        with pytest.raises(SystemExit) as excinfo:
            self.run(
                monkeypatch, str(workflow_file), "-m", str(metadata), "-o", str(tmp_path / "o.md")
            )

        # Then
        message = str(excinfo.value.code)
        assert message.startswith(f"error: invalid examples in {metadata}:")
        assert "  - examples -> 0 (T): 'colour' is not a declared workflow input" in message
        assert "  - examples -> 0 (T): required workflow input 'environment' is missing" in message

    def test_missing_file_is_reported(self, monkeypatch, tmp_path):
        # Given
        missing = tmp_path / "nope.yaml"

        # When
        with pytest.raises(SystemExit) as excinfo:
            self.run(monkeypatch, str(missing), "-o", str(tmp_path / "out.md"))

        # Then
        assert str(excinfo.value.code) == f"error: file not found: {missing}"

    def test_failed_validation_writes_no_output(self, monkeypatch, write, tmp_path):
        # Given
        workflow = write("ci.yaml", "on: push\n")
        output = tmp_path / "out.md"

        # When
        with pytest.raises(SystemExit):
            self.run(monkeypatch, str(workflow), "-o", str(output))

        # Then
        assert not output.exists()
