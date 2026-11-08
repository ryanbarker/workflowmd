# Deploy

Deploys the application to the chosen environment.
Runs the test suite first unless run-tests is false.

## Definition

### Inputs

| Name | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `environment` | string | yes |  | Target environment to deploy to |
| `python-version` | string | no | `3.12` | Python version used for the build |
| `run-tests` | boolean | no | `true` | Run the test suite before deploying |

### Secrets

| Name | Required | Description |
| --- | --- | --- |
| `deploy-token` | yes | Token used to authenticate with the deploy target |
| `slack-webhook` | no | Webhook for deploy notifications |

### Outputs

| Name | Description |
| --- | --- |
| `deploy-url` | URL of the deployed application |

## Examples

### Deploy to staging

Skips tests for a quick staging deploy.

```yaml
jobs:
  deploy:
    uses: OWNER/REPO/.github/workflows/deploy.yaml@REF
    with:
      environment: staging
      run-tests: false
    secrets:
      deploy-token: ${{ secrets.STAGING_TOKEN }}
```

### Deploy to production

Runs the full test suite and sends a Slack notification.

```yaml
jobs:
  deploy:
    uses: OWNER/REPO/.github/workflows/deploy.yaml@REF
    with:
      environment: production
      python-version: '3.12'
    secrets:
      deploy-token: ${{ secrets.PROD_TOKEN }}
      slack-webhook: ${{ secrets.SLACK_WEBHOOK }}
```
