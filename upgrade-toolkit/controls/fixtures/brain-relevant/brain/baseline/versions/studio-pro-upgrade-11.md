# Studio Pro 11 upgrade notes (synthetic control fixture, R370-1: upgrade_relevant flags in ../../releasenotes/sp-changes.jsonl)

| version | date | type | area | change | affected | source |
|---|---|---|---|---|---|---|
| 11.18.0 | Dec 1 | known-issue | maia-ai | Fixture target known issue, not flagged upgrade relevant (kept: a known issue of the target). | Maia | [notes](https://docs.mendix.com/releasenotes/studio-pro/11.18/#11180) |
| 11.18.0 | Dec 1 | known-issue | odata-rest | REST, OData, Web Services and all other features using client certificate authentication fail because the client certificate is not sent; do not upgrade if you use client certificate authentication until a fixed version is released. | client certificate authentication, REST, OData, Web Services | [notes](https://docs.mendix.com/releasenotes/studio-pro/11.18/#11180) |
| 11.18.0 | Dec 1 | fix | security | Existing Send email actions using STARTTLS or SSL/TLS are set to Check server identity Yes on upgrade, even if explicitly No; for self-signed or private-CA mail servers add the CA to CACertificates or set it back to No. | Send email, Check server identity | [notes](https://docs.mendix.com/releasenotes/studio-pro/11.18/#11180) |
| 11.18.0 | Dec 1 | fix | studio-pro-ide | Fixture unrelated fix, flagged not upgrade relevant (excluded by default). | Toolbox | [notes](https://docs.mendix.com/releasenotes/studio-pro/11.18/#11180) |
| 11.17.0 | Nov 1 | known-issue | maia-ai | Fixture known issue of a version below the target (excluded by default). | Maia | [notes](https://docs.mendix.com/releasenotes/studio-pro/11.17/#11170) |
| 11.17.0 | Nov 1 | deprecation | runtime | Fixture deprecation in 11.17 (a default type). | Runtime | [notes](https://docs.mendix.com/releasenotes/studio-pro/11.17/#11170) |
| 11.16.1 | Oct 1 | known-issue | odata-rest | Fixture known issue at the from version (excluded by range). | Runtime | [notes](https://docs.mendix.com/releasenotes/studio-pro/11.16/#11161) |
