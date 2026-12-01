# Power BI, Tableau and Excel

Switchboard can be a data source for your reports. It combines customers, invoices and deals from every connected system into one set of tables, plus your agents' runs and approvals.

## Connect

1. In the app, go to **Settings → Power BI and Tableau** (admins only).
2. Create a **feed key**. Copy it straight away: it is shown once.
3. Connect your tool with the feed URL `https://<your-switchboard>/api/feed/odata`, user name `feed` and the key as password.

| Tool | Steps |
|---|---|
| **Power BI Desktop** | Get data → **OData feed** → paste the URL → **Basic**, user `feed`, password = key → tick the tables → Load. Refresh pulls new data. |
| **Tableau Desktop** | Connect → To a Server → More… → **OData** → server = the URL → Username and Password → Sign in. Tableau imports OData as an extract; refresh the extract to update. |
| **Tableau Prep** | Download the CSV files from the same settings page (your browser asks for `feed` and the key), then Connect → **Text file**. |
| **Excel** | Data → Get Data → **From OData Feed**, or open a CSV. |

CSV files are at `https://<your-switchboard>/api/feed/csv/<Table>.csv`, for example `Invoices.csv`. They are UTF-8 with a byte-order mark so Excel shows æ, ø and å correctly.

## Tables

| Table | Columns |
|---|---|
| `Customers` | `Id`, `Source`, `ExternalId`, `Name`, `Email`, `OrganizationNumber` |
| `Invoices` | `Id`, `Source`, `ExternalId`, `InvoiceNumber`, `CustomerName`, `IssueDate`, `DueDate`, `Amount`, `Outstanding`, `Currency`, `Paid` |
| `Deals` | `Id`, `Source`, `ExternalId`, `Name`, `Amount`, `Stage`, `CloseDate` |
| `Runs` | `Id`, `Agent`, `Status`, `Model`, `IsDemo`, `CreatedAt`, `FinishedAt`, `DurationSeconds`, `InputTokens`, `OutputTokens`, `ToolCalls`, `Approvals`, `Rejections` |
| `Approvals` | `Id`, `RunId`, `Agent`, `Tool`, `Approved`, `By`, `At` |
| `Sources` | `Id`, `Name`, `Status` (`ok` or `error`), `Rows`, `Error`, `FetchedAt` |

- `Id` is `<Source>:<ExternalId>`, so it stays unique when two systems use the same numbers.
- `Source` says which system a row came from: `Tripletex`, `Fiken`, `PowerOffice`, `Visma`, `Unimicro`, `HubSpot` or `Demo`.
- Amounts are in the invoice's currency with two decimals. Fiken's øre are converted to kroner.
- `Paid` is true when nothing is outstanding.

Ideas for a first report: unpaid invoices by customer and due date, revenue per month per system, and how many agent actions were approved versus rejected.

## How it behaves

- **Cached for 10 minutes** per organisation, so a dashboard refresh doesn't hit your accounting system's rate limits. Connecting or disconnecting a system clears the cache.
- **One broken system doesn't break the feed.** It shows up in `Sources` with `Status = error` and the reason; the other tables still load.
- **Demo data never mixes with real data.** Until you connect a real accounting or CRM system, `Customers` and `Invoices` contain the 120 sample invoices labelled `Source = Demo`. After that, the demo rows disappear.
- **Limits:** up to 100 000 rows per table, 120 requests per minute per key. OData supports `$top`, `$skip` and `$count=true`.

## Security

- Only admins can create or revoke feed keys; both are recorded in the audit log.
- A key is shown once and stored as a SHA-256 hash. The list shows its first characters and when it was last used.
- A key reads one organisation's data and nothing else, and cannot change anything.
- Being signed in to the app is not enough to read the feed; a key is always required.
- Text that starts with `=`, `+`, `-` or `@` gets a leading `'` in CSV files, so data from other systems can't run as a formula in Excel.

Revoke a key as soon as a report or person no longer needs it. Reports using it stop refreshing.
