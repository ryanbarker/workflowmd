# WorkflowMD

## Usage

```sh
workflowmd tests/fixtures/deploy.yaml -m tests/fixtures/deploy.docs.yaml -o output/deploy.md
```

This reads the reusable workflow `deploy.yaml` and the optional metadata file `deploy.docs.yaml`, and writes the Markdown to `output/deploy.md`.

### Options

| Flag | Description |
| --- | --- |
| `workflow` | Path to the reusable workflow (`on: workflow_call`) |
| `-m`, `--metadata` | Optional metadata file with a description and examples |
| `-t`, `--template` | Optional custom Jinja2 template |
| `-o`, `--output` | Output Markdown file (required) |

### Output

The generated Markdown has the workflow name as the title, then the description, then a Definition section with Inputs, Secrets and Outputs tables, then an Examples section with a caller snippet for each example.

## Advanced: custom metadata model

From Python, you can define your own metadata model with extra fields and pass it to `render`. It must subclass `WorkflowMetadata`, so `description` and `examples` are inherited and stay optional.

```python
from pathlib import Path

from workflowmd import WorkflowMetadata, render


class TeamMetadata(WorkflowMetadata):
    owner: str
    tags: list[str] = []


render(
    Path("deploy.yaml"),
    Path("output/deploy.md"),
    metadata_path=Path("deploy.docs.yaml"),
    template_path=Path("my_template.md.j2"),  # optional
    metadata_model=TeamMetadata,
)
```

The extra fields go in the metadata file:

```yaml
owner: platform
tags: [ci, deploy]
examples: []
```

They are available on `docs` in your template, for example `{{ docs.owner }}`. Unknown keys and missing required fields are reported as a `MetadataFileError`.
