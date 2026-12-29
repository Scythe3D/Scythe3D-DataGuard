import { useState, type FormEvent } from 'react';
import { ApiError, createRule, updateRule } from '../services/api';
import type { ColumnProfile } from '../types/profile';
import type { RulePayload, RuleType, ValidationRule } from '../types/validation';

interface RuleFormProps {
  datasetId: string;
  columns: ColumnProfile[];
  rule: ValidationRule | null;
  onSaved: (rule: ValidationRule) => void;
  onCancel: () => void;
}

const RULE_TYPE_OPTIONS: { value: RuleType; label: string; hint: string }[] = [
  { value: 'required', label: 'Required value', hint: 'Fails when the cell is empty or missing.' },
  { value: 'unique', label: 'Unique values', hint: 'Fails duplicate non-empty values in the column.' },
  { value: 'type', label: 'Data type', hint: 'Requires values to match an expected type.' },
  { value: 'numeric_range', label: 'Numeric range', hint: 'Bounds numeric values with optional min/max.' },
  { value: 'length', label: 'Text length', hint: 'Bounds value length with optional min/max.' },
  { value: 'allowed_values', label: 'Allowed values', hint: 'Restricts values to a list.' },
  { value: 'pattern', label: 'Pattern', hint: 'Matches values against a regular expression.' },
  { value: 'date_range', label: 'Date range', hint: 'Bounds parseable dates with optional min/max.' },
  { value: 'email', label: 'Email format', hint: 'Checks basic email structure.' },
  { value: 'whitespace', label: 'Whitespace', hint: 'Flags leading or trailing whitespace.' },
];

const PARAMLESS_TYPES = new Set(['required', 'unique', 'email', 'whitespace']);

export default function RuleForm({ datasetId, columns, rule, onSaved, onCancel }: RuleFormProps) {
  const [name, setName] = useState(rule?.name ?? '');
  const [description, setDescription] = useState(rule?.description ?? '');
  const [ruleType, setRuleType] = useState<string>(rule?.rule_type ?? 'required');
  const [columnIndex, setColumnIndex] = useState<number>(rule?.column_index ?? columns[0]?.column_index ?? 0);
  const [enabled, setEnabled] = useState(rule?.enabled ?? true);
  const [expectedType, setExpectedType] = useState<string>((rule?.config.expected_type as string) ?? 'integer');
  const [minValue, setMinValue] = useState<string>(numberToInput(rule?.config.min));
  const [maxValue, setMaxValue] = useState<string>(numberToInput(rule?.config.max));
  const [minLength, setMinLength] = useState<string>(intToInput(rule?.config.min));
  const [maxLength, setMaxLength] = useState<string>(intToInput(rule?.config.max));
  const [allowedValues, setAllowedValues] = useState<string>(
    Array.isArray(rule?.config.values) ? (rule.config.values as unknown[]).join(', ') : '',
  );
  const [pattern, setPattern] = useState<string>((rule?.config.pattern as string) ?? '');
  const [minDate, setMinDate] = useState<string>(dateToInput(rule?.config.min_date));
  const [maxDate, setMaxDate] = useState<string>(dateToInput(rule?.config.max_date));
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const typeMeta = RULE_TYPE_OPTIONS.find((option) => option.value === ruleType);

  function buildConfig(): Record<string, unknown> | null {
    switch (ruleType) {
      case 'type':
        return { expected_type: expectedType };
      case 'numeric_range': {
        const min = parseOptionalNumber(minValue);
        const max = parseOptionalNumber(maxValue);
        if (minValue.trim() && min === null) return null;
        if (maxValue.trim() && max === null) return null;
        return { min, max };
      }
      case 'length': {
        const min = parseOptionalInt(minLength);
        const max = parseOptionalInt(maxLength);
        if (minLength.trim() && min === null) return null;
        if (maxLength.trim() && max === null) return null;
        return { min, max };
      }
      case 'allowed_values': {
        const values = allowedValues
          .split(/[\n,]/)
          .map((item) => item.trim())
          .filter((item) => item.length > 0);
        return { values };
      }
      case 'pattern':
        return { pattern };
      case 'date_range':
        return {
          min_date: minDate || null,
          max_date: maxDate || null,
        };
      default:
        return {};
    }
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) {
      setError('Give the rule a name.');
      return;
    }
    const config = buildConfig();
    if (config === null) {
      setError('Numeric and length bounds must be valid numbers.');
      return;
    }
    const payload: RulePayload = {
      name: name.trim(),
      description: description.trim(),
      rule_type: ruleType,
      column_index: columnIndex,
      config,
      enabled,
    };
    setSaving(true);
    setError(null);
    try {
      const saved = rule
        ? await updateRule(datasetId, rule.id, payload)
        : await createRule(datasetId, payload);
      onSaved(saved);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : 'Could not save the rule.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="rule-form" onSubmit={handleSubmit}>
      <div className="rule-form-grid">
        <label className="field">
          <span>Rule name</span>
          <input value={name} onChange={(event) => setName(event.target.value)} placeholder="e.g. Email is required" />
        </label>
        <label className="field">
          <span>Column</span>
          <select value={columnIndex} onChange={(event) => setColumnIndex(Number(event.target.value))}>
            {columns.map((column) => (
              <option key={column.column_index} value={column.column_index}>
                {column.name}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Rule type</span>
          <select value={ruleType} onChange={(event) => setRuleType(event.target.value)}>
            {RULE_TYPE_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Description</span>
          <input value={description} onChange={(event) => setDescription(event.target.value)} placeholder="Optional context" />
        </label>
      </div>

      {typeMeta && !PARAMLESS_TYPES.has(ruleType) ? (
        <div className="rule-form-grid rule-form-params">
          {ruleType === 'type' ? (
            <label className="field">
              <span>Expected type</span>
              <select value={expectedType} onChange={(event) => setExpectedType(event.target.value)}>
                <option value="integer">Integer</option>
                <option value="number">Number</option>
                <option value="text">Text</option>
                <option value="date">Date</option>
                <option value="boolean">Boolean</option>
              </select>
            </label>
          ) : null}
          {ruleType === 'numeric_range' ? (
            <>
              <label className="field">
                <span>Minimum (optional)</span>
                <input value={minValue} onChange={(event) => setMinValue(event.target.value)} inputMode="decimal" placeholder="e.g. 0" />
              </label>
              <label className="field">
                <span>Maximum (optional)</span>
                <input value={maxValue} onChange={(event) => setMaxValue(event.target.value)} inputMode="decimal" placeholder="e.g. 100" />
              </label>
            </>
          ) : null}
          {ruleType === 'length' ? (
            <>
              <label className="field">
                <span>Min length (optional)</span>
                <input value={minLength} onChange={(event) => setMinLength(event.target.value)} inputMode="numeric" placeholder="e.g. 2" />
              </label>
              <label className="field">
                <span>Max length (optional)</span>
                <input value={maxLength} onChange={(event) => setMaxLength(event.target.value)} inputMode="numeric" placeholder="e.g. 50" />
              </label>
            </>
          ) : null}
          {ruleType === 'allowed_values' ? (
            <label className="field field-wide">
              <span>Allowed values (comma or newline separated)</span>
              <textarea value={allowedValues} onChange={(event) => setAllowedValues(event.target.value)} rows={3} placeholder="red, blue, green" />
            </label>
          ) : null}
          {ruleType === 'pattern' ? (
            <label className="field field-wide">
              <span>Regular expression</span>
              <input value={pattern} onChange={(event) => setPattern(event.target.value)} placeholder="e.g. ^[A-Z]{3}-\d{4}$" />
              <small className="helper-text">
                The pattern is applied with a search match; anchor it with ^ and $ for full-value matching.
                Patterns are limited to 300 characters, repetition bounds to 1000, and nested/ambiguous
                repetitions such as (a+)+ or (a|aa)+ are rejected for safety. Backreferences are unsupported.
              </small>
            </label>
          ) : null}
          {ruleType === 'date_range' ? (
            <>
              <label className="field">
                <span>Earliest date (optional)</span>
                <input type="date" value={minDate} onChange={(event) => setMinDate(event.target.value)} />
              </label>
              <label className="field">
                <span>Latest date (optional)</span>
                <input type="date" value={maxDate} onChange={(event) => setMaxDate(event.target.value)} />
              </label>
            </>
          ) : null}
        </div>
      ) : null}

      {typeMeta ? <p className="helper-text">{typeMeta.hint}</p> : null}
      {error ? <div className="inline-error" role="alert">{error}</div> : null}

      <div className="upload-actions">
        <button type="submit" className="button-primary" disabled={saving || columns.length === 0}>
          {saving ? 'Saving…' : rule ? 'Save changes' : 'Create rule'}
        </button>
        <button type="button" className="button-ghost" onClick={onCancel} disabled={saving}>
          Cancel
        </button>
        <label className="enabled-toggle">
          <input type="checkbox" checked={enabled} onChange={(event) => setEnabled(event.target.checked)} />
          Enabled
        </label>
      </div>
    </form>
  );
}

function numberToInput(value: unknown): string {
  return typeof value === 'number' && Number.isFinite(value) ? String(value) : '';
}

function intToInput(value: unknown): string {
  return typeof value === 'number' && Number.isInteger(value) ? String(value) : '';
}

function dateToInput(value: unknown): string {
  return typeof value === 'string' ? value.slice(0, 10) : '';
}

function parseOptionalNumber(value: string): number | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  const parsed = Number(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

function parseOptionalInt(value: string): number | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  const parsed = Number(trimmed);
  return Number.isInteger(parsed) ? parsed : null;
}
