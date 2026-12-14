# WISEPIM for Claude

Start with a catalog question. Ask Claude to find products missing descriptions,
check supplier details or spot gaps in a translation. Choose the products and
fields you want to improve, then review the proposed scope and estimated
credits before starting work in WISEPIM.

You can also create products, categories and attributes together. WISEPIM
checks up to 50 related records in a single proposal and applies your
connection’s approval rules.

## Getting started

You need a WISEPIM account and access to a project to read or change products.
If you're new, open [WISEPIM onboarding](https://wisepim.com/onboarding) to
create an account and choose your catalog languages. You can ask Claude for
setup guidance before connecting.

When Claude offers to connect to WISEPIM, sign in with WISEPIM, select the
intended project and grant only the permissions you need. Keep sign-in details
out of chat. Ask Claude to confirm the project before working with products.

## Try these requests

- “Which WISEPIM project am I connected to, and what setup steps are left?”
- “Find ten products missing descriptions. Show their SKUs and quality scores.
  Leave my catalog unchanged.”
- “Check the first two products for missing specifications and show me any
  conflicting sources.”
- “Find two products with English descriptions and no Dutch translation.
  Preview translating those descriptions into Dutch. Show the estimated
  credits, then stop.”
- “Which of these products lack images? Show the evidence for each finding.”
- “Preview a new Shirts category and a product with SKU SHIRT-001 in that
  category. Check for duplicates first and stop after the preview.”

## Add products and catalog records

You can create products, categories, attribute groups, attributes, option lists
and values, product families and their attribute assignments. For example,
a new product can use a category added earlier in the same proposal.

Creating records requires separate `catalog:create` permission and a project
role that allows each requested change. Reconnect and grant that permission
if your existing connection lacks it. WISEPIM validates the batch and saves
the proposal for review. When you ask to proceed and the approval policy
allows it, WISEPIM creates all the records together or none of them. This
workflow leaves existing records unchanged and does not publish to a store.

## Changes and costs

An audit leaves the catalog unchanged. A preview records a proposed action,
its selection and any credit estimate. It does not start the work. Review the
products, languages and overwrite rules before asking Claude to proceed.
Research, enrichment, translation and catalog jobs may consume WISEPIM credits.
A job estimate does not cap the final cost.

New connections default to approval off. With that policy, a request to
execute a change can proceed from a valid preview without a second confirmation.
An account owner can require approval in WISEPIM Connected Apps. In that case,
review the exact proposal in WISEPIM before execution. Existing connections
keep their saved policy. Project permissions and field rules still apply.

Ask Claude to check the task and read back saved products before relying on
the results. Image workflows assess or retrieve existing images. Channel
reviews identify gaps. Neither workflow publishes products to a store.

## Troubleshooting

- **Wrong project or missing access.** Check the project and your role in
  WISEPIM. Reconnect for the intended project if needed. Access to analytics,
  prompts and actions depends on the permissions granted.
- **Sign-in expired.** Start a fresh connection from Claude. If you just
  created a project, refresh the project list before trying to create it again.
- **Preview expired or products changed.** Request a new preview and check
  the selection again. If a task may already have started, check its status
  before repeating the request.

## Data handling and support

The plugin communicates with WISEPIM over its remote MCP connection. Claude
and WISEPIM exchange the request parameters and project data needed for your
task. Research, enrichment and translation may send selected product content
and prompts to the AI or search providers used by that workflow.

WISEPIM stores account, catalog, proposal, approval and task records. These
records may be retained for more than 30 days. Revoking access stops the
connection and leaves stored records in place. See the
[privacy policy and subprocessors](https://wisepim.com/privacy) for data
processing, retention and deletion details.

Contact [WISEPIM support](https://wisepim.com/contact) for account, product
or security concerns. The plugin and skills use the MIT license. The hosted
service is subject to the [WISEPIM terms](https://wisepim.com/terms).
