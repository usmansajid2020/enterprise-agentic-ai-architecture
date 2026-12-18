# Security policy

## Reporting

Please report vulnerabilities privately through GitHub Security Advisories
for this repository ("Report a vulnerability" under the Security tab)
rather than opening a public issue. Include reproduction steps and impact.

## Scope notes

- The local workflow makes no network calls and stores no data.
- Example requests and evaluation cases contain fictional data only.
- The Bicep template creates supporting Azure resources; review identity,
  network and retention settings against your own standards before use.
- Never commit real endpoints with credentials, API keys or personal data.
  Configuration belongs in environment variables or Key Vault.
