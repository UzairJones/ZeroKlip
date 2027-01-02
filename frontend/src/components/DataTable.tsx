import { type ReactNode, useMemo, useState } from "react";
import { fmtDate, fmtMoney, fmtNumber } from "../lib/format";
import { Badge, Empty } from "./ui";

export type Column<T = any> = {
  key: string;
  label: string;
  type?: "text" | "money" | "number" | "date" | "bool" | "badge";
  render?: (row: T) => ReactNode;
  currency?: (row: T) => string;
  className?: string;
  sortable?: boolean;
};

export function cellValue<T>(row: T, column: Column<T>): ReactNode {
  if (column.render) return column.render(row);
  const value = (row as any)[column.key];
  switch (column.type) {
    case "money": return value === null || value === undefined ? "" : fmtMoney(value, column.currency?.(row) ?? "ZAR");
    case "number": return fmtNumber(value, 2);
    case "date": return fmtDate(value);
    case "bool": return value ? "Yes" : "";
    case "badge": return <Badge value={value} />;
    default: return value ?? "";
  }
}

export function DataTable<T = any>({ rows, columns, onRowClick, empty = "Nothing here yet.", rowKey, footer, dense }: {
  rows: T[]; columns: Column<T>[]; onRowClick?: (row: T) => void; empty?: ReactNode; rowKey?: (row: T) => string | number;
  footer?: ReactNode; dense?: boolean;
}) {
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 } | null>(null);
  const sorted = useMemo(() => {
    if (!sort) return rows;
    const column = columns.find((c) => c.key === sort.key);
    return [...rows].sort((a: any, b: any) => {
      const x = a[sort.key], y = b[sort.key];
      if (column?.type === "money" || column?.type === "number") return (Number(x) - Number(y)) * sort.dir;
      return String(x ?? "").localeCompare(String(y ?? "")) * sort.dir;
    });
  }, [rows, sort, columns]);
  if (!rows.length) return <Empty>{empty}</Empty>;
  return (
    <div className="overflow-x-auto">
      <table className={`table ${dense ? "text-xs" : ""}`}>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} className={`${c.type === "money" || c.type === "number" ? "text-right" : ""} ${c.sortable !== false ? "cursor-pointer select-none" : ""}`}
                onClick={() => c.sortable !== false && setSort((s) => ({ key: c.key, dir: s?.key === c.key && s.dir === 1 ? -1 : 1 }))}>
                {c.label}{sort?.key === c.key ? (sort.dir === 1 ? " ^" : " v") : ""}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((row, index) => (
            <tr key={rowKey ? rowKey(row) : (row as any).id ?? index} onClick={onRowClick ? () => onRowClick(row) : undefined}
              className={onRowClick ? "cursor-pointer" : ""}>
              {columns.map((c) => (
                <td key={c.key} className={`${c.type === "money" || c.type === "number" ? "num" : c.type === "date" ? "whitespace-nowrap" : ""} ${c.className ?? ""}`}>
                  {cellValue(row, c)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
        {footer && <tfoot>{footer}</tfoot>}
      </table>
    </div>
  );
}
