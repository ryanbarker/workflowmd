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
