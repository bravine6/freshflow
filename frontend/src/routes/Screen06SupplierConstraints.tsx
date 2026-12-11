import { Link } from 'react-router-dom'
import { Button } from '../components/Button'
import { Field } from '../components/Card'
import { DataState } from '../components/DataState'
import { R1BlockedNotice } from '../components/R1Blocked'
import { useApiQuery } from '../api/useApi'
import { masters } from '../api/endpoints'

export function Screen06SupplierConstraints() {
  const suppliers = useApiQuery(masters.listSuppliers)
  const terms = useApiQuery(masters.listSupplierProductTerms)
  const settings = useApiQuery(masters.listBusinessSettings)

  return (
    <>
      <div className="flex flex-col gap-gutter-xs">
        <h1 className="font-headline text-headline-lg text-on-surface">Supplier constraints &amp; operating clock</h1>
        <p className="font-body text-body-md text-on-surface-variant max-w-prose">
          Evidenced supplier terms, delivery windows (a0 / a1), pack rules, and shared store limits. Unknown required settings block ordering
          rather than assuming defaults.
        </p>
      </div>

      <R1BlockedNotice
        title="Missing supplier rules & operating clock (T-01 to T-09 open)"
        note="GET /suppliers, /supplier-product-terms and /business-settings below are real, live routes over the real supplier/
          supplier_product_term/business_setting_version tables -- not stubs. Each field in the two cards below needs one specific real row
          to resolve from (a named supplier's agreed terms, a confirmed calendar setting); with 0 rows on file, every field stays unconfirmed."
      />

      <section aria-labelledby="counts-heading" className="grid grid-cols-1 sm:grid-cols-3 gap-gutter-md">
        <h2 id="counts-heading" className="sr-only">Real row counts</h2>
        {[
          { label: 'Suppliers on file', state: suppliers },
          { label: 'Supplier product terms', state: terms },
          { label: 'Business settings configured', state: settings },
        ].map(({ label, state }) => (
          <article key={label} className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-xs">
            <span className="font-label text-label-sm text-on-surface-variant">{label}</span>
            <DataState loading={state.loading} error={state.error} data={state.data}>
              {(rows) => <span className="font-mono text-headline-md text-on-surface tabular-nums">{rows.length}</span>}
            </DataState>
          </article>
        ))}
      </section>

      <section className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-lg items-stretch">
        <article className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
          <header className="flex items-center justify-between border-b border-outline-variant pb-gutter-sm">
            <h2 className="font-headline text-headline-md text-on-surface">Delivery window &amp; cut-offs (B-01)</h2>
            <span className="font-mono text-mono-sm text-error">unconfirmed</span>
          </header>
          <dl className="grid grid-cols-2 gap-gutter-md text-body-sm">
            <Field label="Store timezone (T-01)" value="null (IANA zone pending)" tone="muted" />
            <Field label="Supplier cut-off C_supplier" value="null (pending DEC-006)" tone="muted" />
            <Field label="First feasible arrival (a0)" value="null (blocked)" tone="error" />
            <Field label="Next opportunity arrival (a1)" value="null (blocked)" tone="error" />
            <Field label="Latest safe export (D_export)" value="null (C_supplier − buffer)" tone="muted" />
            <Field label="Inbound usable-life rule (T-09)" value="null (pending DEC-008)" tone="muted" />
          </dl>
        </article>

        <article className="bg-surface-container-lowest border border-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
          <header className="flex items-center justify-between border-b border-outline-variant pb-gutter-sm">
            <h2 className="font-headline text-headline-md text-on-surface">Pack rules &amp; basket limits (B-04)</h2>
            <span className="font-mono text-mono-sm text-error">unconfirmed</span>
          </header>
          <dl className="grid grid-cols-2 gap-gutter-md text-body-sm">
            <Field label="Order unit & pack multiple" value="null (pending ENT-011/013)" tone="muted" />
            <Field label="Product minimum order qty" value="null" tone="muted" />
            <Field label="Supplier basket minimum" value="null (currency pending)" tone="muted" />
            <Field label="Available category budget" value="null (pending DEC-010)" tone="muted" />
            <Field label="Shared cold/shelf storage" value="null (capacity unit pending)" tone="muted" />
            <Field label="Service / waste policy (DEC-009)" value="null (owner choice pending)" tone="muted" />
          </dl>
        </article>
      </section>

      <div className="flex items-center justify-end gap-gutter-md">
        <Link to="/recommendations">
          <Button icon="arrow_forward">Continue to Recommendation Review</Button>
        </Link>
      </div>
    </>
  )
}
