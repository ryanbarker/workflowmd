from pathlib import Path

import pytest

from workflowmd import cli
from workflowmd.main import DEFAULT_TEMPLATE


class TestBuildParser:
    def test_defaults(self):
        args = cli.build_parser().parse_args(["wf.yaml", "-o", "out.md"])

        assert args.workflow == Path("wf.yaml")
        assert args.output == Path("out.md")
        assert args.template == DEFAULT_TEMPLATE
        assert args.metadata is None

    @pytest.mark.parametrize("flag", ["-m", "--metadata"])
    def test_metadata_flag(self, flag):
        args = cli.build_parser().parse_args(["wf.yaml", flag, "meta.yaml", "-o", "out.md"])

        assert args.metadata == Path("meta.yaml")

    @pytest.mark.parametrize("flag", ["-t", "--template"])
    def test_template_flag(self, flag):
        args = cli.build_parser().parse_args(["wf.yaml", flag, "t.j2", "-o", "out.md"])

        assert args.template == Path("t.j2")

    def test_output_is_required(self):
        with pytest.raises(SystemExit) as excinfo:
            cli.build_parser().parse_args(["wf.yaml"])

        assert excinfo.value.code == 2


class TestMain:
    @staticmethod
    def run(monkeypatch, *argv: str) -> None:
        monkeypatch.setattr("sys.argv", ["workflowmd", *argv])
        cli.main()

    def test_success(self, monkeypatch, workflow_file, metadata_file, tmp_path):
        output = tmp_path / "out.md"

        self.run(monkeypatch, str(workflow_file), "-m", str(metadata_file), "-o", str(output))

        assert output.read_text().startswith("# Deploy")

    def test_workflow_error_is_reported(self, monkeypatch, write, tmp_path):
        workflow = write("ci.yaml", "on: push\n")

        with pytest.raises(SystemExit) as excinfo:
            self.run(monkeypatch, str(workflow), "-o", str(tmp_path / "out.md"))

        message = str(excinfo.value.code)
        assert message.startswith(f"error: invalid workflow file {workflow}:")
        assert "  - not a reusable workflow" in message

    def test_metadata_error_is_reported(self, monkeypatch, workflow_file, write, tmp_path):
        metadata = write("m.yaml", "bogus: 1\n")

        with pytest.raises(SystemExit) as excinfo:
            self.run(
                monkeypatch, str(workflow_file), "-m", str(metadata), "-o", str(tmp_path / "o.md")
            )

        message = str(excinfo.value.code)
        assert message.startswith(f"error: invalid metadata file {metadata}:")
        assert "  - bogus: Extra inputs are not permitted" in message

    def test_example_value_error_is_reported(self, monkeypatch, workflow_file, write, tmp_path):
        metadata = write("m.yaml", "examples:\n  - title: T\n    with: {colour: red}\n")

        with pytest.raises(SystemExit) as excinfo:
            self.run(
                monkeypatch, str(workflow_file), "-m", str(metadata), "-o", str(tmp_path / "o.md")
            )

        message = str(excinfo.value.code)
        assert message.startswith(f"error: invalid examples in {metadata}:")
        assert "  - examples -> 0 (T): 'colour' is not a declared workflow input" in message
        assert "  - examples -> 0 (T): required workflow input 'environment' is missing" in message

    def test_missing_file_is_reported(self, monkeypatch, tmp_path):
        missing = tmp_path / "nope.yaml"

        with pytest.raises(SystemExit) as excinfo:
            self.run(monkeypatch, str(missing), "-o", str(tmp_path / "out.md"))

        assert str(excinfo.value.code) == f"error: file not found: {missing}"

    def test_failed_validation_writes_no_output(self, monkeypatch, write, tmp_path):
        output = tmp_path / "out.md"

        with pytest.raises(SystemExit):
            self.run(monkeypatch, str(write("ci.yaml", "on: push\n")), "-o", str(output))

        assert not output.exists()
