# Git and deployment: dev → test → prod

How changes move from a developer's branch to the production workspace.

## Branches and CI

| Branch | Purpose | Connected Fabric workspace |
|---|---|---|
| `develop` | day-to-day work, feature branches merge here | `Marketplace Analytics [Dev]` |
| `main` | released code, changed only through pull requests | `Marketplace Analytics [Test]` → `[Prod]` |

Every push and pull request runs [`.github/workflows/ci.yml`](../.github/workflows/ci.yml): it builds bronze, silver and gold from the sample data and runs the data quality checks in [`tests/check_gold.py`](../tests/check_gold.py). A pull request into `main` cannot be merged while CI is red (GitHub branch protection: *Require status checks to pass*).

## Fabric Git integration

1. Dev workspace → **Workspace settings → Git integration** → connect to this GitHub repo, branch `develop`.
2. Notebooks, the pipeline and the semantic model are saved to Git as source files, so every change is reviewed in a pull request like normal code.
3. After merging, **Source control → Update all** in the workspace pulls the change in.

## Deployment pipeline

A Fabric deployment pipeline with three stages: **Dev → Test → Prod**.

| Setting | Dev | Test | Prod |
|---|---|---|---|
| Lakehouse | `marketplace_lh_dev` | `marketplace_lh_test` | `marketplace_lh` |
| Pipeline schedule | off (run by hand) | daily | daily, 06:00 IST |
| Who can edit | developers (Contributor) | developers (Viewer) | admins only |
| Report users | developers | business testers | managers, through the app |

**Deployment rules** point each stage's semantic model and notebooks at that stage's own Lakehouse, so a deploy never makes Prod read Dev data.

Release steps:

1. Merge `develop` into `main` through a pull request (CI must be green).
2. In the deployment pipeline, **Deploy** Dev → Test. Testers check the report, including **View as → City Manager** for row-level security.
3. **Deploy** Test → Prod. Compare stages first to see exactly which items changed.

## Security and governance

| Layer | Control |
|---|---|
| Workspace | Admin / Member / Contributor / Viewer roles; business users get no workspace role, only the app |
| Lakehouse | engineers read and write; the SQL analytics endpoint is read-only for analysts |
| Semantic model | row-level security role **City Manager**: a manager sees only the cities mapped to their e-mail in `security_user_city` (dynamic RLS with `USERPRINCIPALNAME()`) |
| Data | the security mapping is a normal table under version control, so access changes are reviewed in a pull request |
| Sensitivity | label the semantic model *Confidential* (client names and amounts) |

## Local Power BI file

The local `.pbip` reads CSV files through the `GoldFolder` parameter. To point it at another environment, change only that parameter (**Transform data → Edit parameters**); nothing else in the model changes.
