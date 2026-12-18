# Azure / Microsoft Foundry deployment

How this reference maps onto Microsoft Azure. Platform capabilities move
fast — verify service names, availability and retirement dates on Microsoft
Learn before committing to a design.

## Mapping

| Reference component | Azure / Foundry equivalent |
| --- | --- |
| Specialist agents | Foundry agents, or Microsoft Agent Framework agents hosted in Foundry |
| Orchestration (`workflow.py`) | Agent Framework workflow (sequential/concurrent builders) or your own service calling agents |
| Policy gate | Your own service/function — keep it deterministic and outside the model |
| Human approval | Approval queue in your application (e.g. Teams/Outlook actionable messages, or a review UI) with Entra ID sign-in |
| Identity | Managed identities per workload; Entra ID for humans |
| Secrets | Azure Key Vault |
| Tracing | Application Insights + Log Analytics (OpenTelemetry) |
| Evaluation | This dataset in CI, plus Foundry evaluation for model-backed agents |
| Supporting resources | `infra/main.bicep` (identity, Key Vault, monitoring) |

## Steps

1. **Create the Foundry project** and deploy a model. Note the project
   endpoint and deployment name; they become configuration, not code:

   ```bash
   export AZURE_AI_PROJECT_ENDPOINT="https://<resource>.services.ai.azure.com/api/projects/<project>"
   export AZURE_AI_MODEL_DEPLOYMENT="<deployment-name>"
   ```

   `enterprise_agents.foundry.FoundryConfig.from_env()` validates these
   before any call is made.

2. **Provision supporting resources** (review first; adjust names, region
   and SKUs to your landing zone):

   ```bash
   az group create --name rg-enterprise-agents --location westeurope
   az deployment group create \
     --resource-group rg-enterprise-agents \
     --template-file infra/main.bicep \
     --parameters infra/main.parameters.example.json
   ```

3. **Define agents as data.** Build definitions with
   `enterprise_agents.foundry.agent_definition(...)`, review them in pull
   requests, and create/update the hosted agents from CI so the portal is
   never the source of truth.

4. **Wire identity.** Assign the managed identity only the roles it needs
   (Foundry project access, Key Vault secret read, monitoring publish).
   Developers use their own Entra ID sign-in locally (`az login`).

5. **Connect telemetry.** Attach Application Insights to the Foundry
   project and export your service spans to the same resource so one trace
   covers application, agents and policy gate.

6. **Gate releases.** CI runs unit tests and `evals/cases.jsonl`; model or
   instruction changes additionally run Foundry evaluation against a
   held-out dataset before promotion.

## Cost and reliability notes

- Concurrent assessment multiplies model calls; budget tokens per request
  and alert on spend.
- Set timeouts and retries per agent; a slow specialist must degrade to
  human routing, not hang the workflow.
- Pin model deployments per environment; promote by changing configuration,
  with evaluation evidence attached to the change.
