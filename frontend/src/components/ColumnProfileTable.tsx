import type { ColumnProfile } from '../types/profile';
import { formatCount, formatPercent } from '../hooks/formatters';

interface ColumnProfileTableProps {
  columns: ColumnProfile[];
  selectedIndex: number | null;
  onSelect: (columnIndex: number) => void;
}

export default function ColumnProfileTable({ columns, selectedIndex, onSelect }: ColumnProfileTableProps) {
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th scope="col">Column</th>
            <th scope="col">Type</th>
            <th scope="col" className="numeric">Non-null</th>
            <th scope="col" className="numeric">Missing</th>
            <th scope="col" className="numeric">Unique</th>
            <th scope="col" className="numeric">Duplicate values</th>
          </tr>
        </thead>
        <tbody>
          {columns.map((column) => (
            <tr
              key={column.column_index}
              className={selectedIndex === column.column_index ? 'row-selected' : undefined}
              onClick={() => onSelect(column.column_index)}
            >
              <td>
                <button type="button" className="cell-button" onClick={() => onSelect(column.column_index)}>
                  {column.name}
                </button>
                <span className="cell-subtitle">#{column.column_index + 1}</span>
              </td>
              <td><span className={`type-badge type-${column.inferred_type}`}>{column.inferred_type}</span></td>
              <td className="numeric">{formatCount(column.non_null_count)}</td>
              <td className="numeric">
                {formatCount(column.missing_count)}
                <span className="cell-subtitle">{formatPercent(column.missing_percentage)}</span>
              </td>
              <td className="numeric">{formatCount(column.unique_count)}</td>
              <td className="numeric">{formatCount(column.duplicate_value_count)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
