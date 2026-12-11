import type { ReactNode } from 'react'

export function Table({ columns, children }: { columns: string[]; children: ReactNode }) {
  return (
    <div className="bg-surface-container-lowest border border-outline-variant rounded-md overflow-x-auto">
      <table className="w-full text-left border-collapse">
        <thead>
          <tr className="bg-surface-container-low border-b border-outline-variant">
            {columns.map((c) => (
              <th key={c} scope="col" className="px-gutter-md py-gutter-sm font-label text-label-sm text-on-surface-variant">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-outline-variant text-body-sm">{children}</tbody>
      </table>
    </div>
  )
}

export function EmptyRow({ colSpan, children }: { colSpan: number; children: ReactNode }) {
  return (
    <tr>
      <td colSpan={colSpan} className="px-gutter-md py-gutter-xl text-center text-body-md text-on-surface-variant">
        {children}
      </td>
    </tr>
  )
}
