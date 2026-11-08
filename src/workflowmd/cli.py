import argparse
import sys
from pathlib import Path

from workflowmd.exceptions import ExampleValueError, MetadataFileError, WorkflowFileError
from workflowmd.main import DEFAULT_TEMPLATE, render


def _bullets(problems: list[str]) -> str:
    return "\n".join(f"  - {problem}" for problem in problems)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="workflowmd",
        description="Render a GitHub workflow file to Markdown.",
    )
    parser.add_argument("workflow", type=Path, help="path to the workflow YAML file")
    parser.add_argument(
        "-m",
        "--metadata",
        type=Path,
        help="path to an optional metadata YAML file with a description and examples",
    )
    parser.add_argument(
        "-t",
        "--template",
        type=Path,
        default=DEFAULT_TEMPLATE,
        help="path to a Jinja2 template (default: built-in template)",
    )
    parser.add_argument(
        "-o", "--output", type=Path, required=True, help="path of the Markdown file to write"
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    try:
        render(args.workflow, args.template, args.output, args.metadata)
    except WorkflowFileError as exc:
        sys.exit(f"error: invalid workflow file {args.workflow}:\n  - {exc}")
    except MetadataFileError as exc:
        sys.exit(f"error: invalid metadata file {args.metadata}:\n{_bullets(exc.problems)}")
    except ExampleValueError as exc:
        sys.exit(f"error: invalid examples in {args.metadata}:\n{_bullets(exc.problems)}")
    except FileNotFoundError as exc:
        sys.exit(f"error: file not found: {exc.filename}")
