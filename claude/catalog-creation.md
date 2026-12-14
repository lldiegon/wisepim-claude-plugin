2. Use `wisepim_preview_catalog_creates` with a `proposal` containing a short `summary` and 1 to 50 ordered `items`. Each item has a `resource`, a `data` object and an optional unique `ref`. Keep each data object within 64 KiB and the proposal within 512 KiB. If the request exceeds a limit, agree on a smaller scope before proceeding.

   | Resource | Common fields in `data` |
   | --- | --- |
   | `categories` | `name`, optional `parent` |
   | `attribute-groups` | `name`, `code` |
   | `value-code-sets` | `name`, `code` |
   | `code-set-values` | `code_set`, `code`, `labels` keyed by locale |
   | `attributes` | `code`, `label`, `attribute_type`, optional `attribute_group` and `value_code_set` |
   | `product-families` | `name`, `code`, optional `parent` |
   | `family-attributes` | `family`, `attribute`, optional `allowed_value_codes` |
   | `products` | Required `sku`, optional `name`, `family_id`, `category_ids` and `attributes` keyed by code |

3. Put dependencies first. Use an existing verified ID or a reference to an earlier item of the expected type in a relation field. For example, a category with `"ref": "shirts"` can be assigned to a later product with `"category_ids": [{"ref": "shirts"}]`. Use only supplied or verified values. Ask about ambiguous fields or conflicts. Never guess IDs.

4. A successful preview saves a proposal and creates no catalog records. Show the project, proposed records, field values and relationships. If validation fails, explain the affected item and field when available. Resolve the issue and preview again without silently dropping records. Stop after a preview unless the user requested execution.

5. Check the approval policy below before applying. Require the current proposal's `apply_tool` to equal `wisepim_apply_catalog_creates` and the operation to match the request. Stop on any mismatch. Call only that tool with the unchanged `change_id`. The batch succeeds or fails as a whole. If the outcome is uncertain, check the receipt and reuse the same change ID for any retry. Report created IDs from the receipt, read back accessible records and distinguish any results you cannot verify independently.
