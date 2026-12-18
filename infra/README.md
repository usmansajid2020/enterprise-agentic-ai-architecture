# Infrastructure

`main.bicep` provisions supporting resources only: a user-assigned managed
identity, Key Vault (RBAC, soft delete, purge protection), Log Analytics
and Application Insights. It does not create a Microsoft Foundry project,
model deployments or role assignments — those depend on region, quota and
your landing-zone standards.

```bash
az group create --name rg-enterprise-agents --location westeurope
az deployment group what-if \
  --resource-group rg-enterprise-agents \
  --template-file infra/main.bicep \
  --parameters infra/main.parameters.example.json
```

Run `what-if` first, review the changes, then deploy. Validate the
template locally with `az bicep build --file infra/main.bicep`.
