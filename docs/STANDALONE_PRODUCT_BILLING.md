# Standalone KriyoHealth and KriyoCRM billing

KriyoHealth (`healthcare`) and KriyoCRM (`kriyocrm`) have independent plan catalogs and subscriptions. Their checkout, trial grants, feature access, and reporting do not depend on the tenant's KriyoConnect subscription.

## SuperAdmin pages

- `/admin-console/healthcare-dashboard`
- `/admin-console/crm-dashboard`

Each page shows subscription counts, monthly recurring revenue, current-month collections, searchable and filterable subscribers, and per-company payment history. SuperAdmins can configure product plans and their included features, activate or disable checkout, and grant an audited trial to a workspace.

New catalogs are inactive and contain no prices. Configure at least one active plan with a positive price for a billing cycle before enabling checkout or granting trials. Prices are entered in rupees in the UI and stored in paise. Existing payments and subscriptions retain their price and feature snapshots when a catalog is edited.

## API

`{product}` is `healthcare` or `kriyocrm`.

| Method | Path | Access |
| --- | --- | --- |
| `GET` | `/api/v1/admin/products/{product}/pricing` | SuperAdmin |
| `PATCH` | `/api/v1/admin/products/{product}/pricing` | SuperAdmin; requires a change reason |
| `POST` | `/api/v1/admin/companies/{tenant_id}/products/{product}/trial` | SuperAdmin; requires an active plan, trial duration, and reason |
| `GET` | `/api/v1/admin/analytics/products/{product}/dashboard` | SuperAdmin |
| `GET` | `/api/v1/admin/analytics/products/{product}/subscriptions/{subscription_id}/payments` | SuperAdmin |
| `GET` | `/api/v1/standalone-products/{product}/billing` | Workspace owner or finance member |
| `POST` | `/api/v1/standalone-products/{product}/billing/create-order` | Workspace owner or finance member |
| `POST` | `/api/v1/standalone-products/{product}/billing/verify-payment` | Workspace owner or finance member |

Plans define the included product feature keys and monthly, quarterly, semi-annual, and annual prices. Checkout requires configured Razorpay credentials and verifies the captured payment server-side before activating the subscription. A trial or paid subscription controls the selected standalone product's feature entitlements; CRM API routes additionally require their mapped CRM feature to be included. Existing legacy access remains in place for workspaces that do not yet have a standalone subscription.
