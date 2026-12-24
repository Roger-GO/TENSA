/**
 * The fields of an analysis, drawn from the option list the server gives. A
 * field knows the kind of its option and nothing else, so an option the server
 * learns to take is in the form without a change here.
 */
import { useId, useState, type ReactNode } from 'react';
import type { AnalysisEngine, AnalysisOption } from '@/api/analysisTypes';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/Input';
import { cn } from '@/lib/cn';
import type { KeyedElement } from '@/lib/elementKeys';
import { engineLabel } from '@/lib/engines';
import { KeyPicker } from './KeyPicker';
import {
  enginesWithout,
  pastedRows,
  shortNumber,
  splitNumbers,
  unitSuffix,
  type OptionDraft,
  type OptionDrafts,
  type RowDraft,
} from './options';

export const FIELD_CONTROL =
  'border-border bg-background text-foreground w-full min-w-0 rounded border px-1.5 text-xs focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none';

/** What an empty field means, in its place. */
function blankText(option: AnalysisOption): string {
  if (typeof option.default === 'number') return shortNumber(option.default);
  if (typeof option.default === 'string') return option.default;
  if (Array.isArray(option.default)) return option.default.join(', ');
  return option.required ? 'Required' : 'Not set';
}

function choiceLabel(choice: string): string {
  return choice.replaceAll('_', ' ');
}

/** A label, the control, its help and its error, tied together for a screen reader. */
export function Field({
  id,
  label,
  required = false,
  help,
  error,
  group = false,
  children,
}: {
  id: string;
  label: string;
  required?: boolean;
  help?: string | undefined;
  error?: string | undefined;
  /** Whether it holds controls with names of their own, which the label then heads. */
  group?: boolean;
  children: ReactNode;
}) {
  const heading = (
    <>
      {label}
      {required ? <span className="text-danger"> (required)</span> : null}
    </>
  );
  return (
    <div
      className="flex min-w-0 flex-col gap-1"
      {...(group ? { role: 'group', 'aria-labelledby': `${id}-label` } : {})}
    >
      {group ? (
        <span id={`${id}-label`} className="text-foreground text-xs font-medium">
          {heading}
        </span>
      ) : (
        <label htmlFor={id} className="text-foreground text-xs font-medium">
          {heading}
        </label>
      )}
      {children}
      {help !== undefined && help !== '' ? (
        <p id={`${id}-help`} className="text-muted-foreground text-[11px] leading-snug">
          {help}
        </p>
      ) : null}
      {error !== undefined ? (
        <p id={`${id}-error`} role="alert" className="text-danger text-xs">
          {error}
        </p>
      ) : null}
    </div>
  );
}

function describedBy(id: string, help: string, error: string | undefined): string | undefined {
  const ids = [help === '' ? null : `${id}-help`, error === undefined ? null : `${id}-error`];
  return ids.filter((entry) => entry !== null).join(' ') || undefined;
}

interface OptionFieldProps {
  option: AnalysisOption;
  draft: OptionDraft | undefined;
  /** What stops the run in this field. */
  error: string | undefined;
  /** Whether the user asked for a run, which is when an empty field is an error to show. */
  tried: boolean;
  elements: ReadonlyMap<string, KeyedElement>;
  /** The engines chosen, which need not have every choice of an option. */
  engines?: readonly AnalysisEngine[];
  onChange: (draft: OptionDraft | undefined) => void;
}

export function OptionField({
  option,
  draft,
  error,
  tried,
  elements,
  engines = [],
  onChange,
}: OptionFieldProps) {
  const id = useId();
  const untouched = draft === undefined && (option.default ?? null) === null;
  const shownError = untouched && !tried ? undefined : error;
  const label = `${option.label}${unitSuffix(option.unit)}`;
  const described = describedBy(id, option.help, shownError);
  const common = {
    id,
    'aria-describedby': described,
    'aria-invalid': shownError === undefined ? undefined : true,
    'aria-required': option.required || undefined,
  } as const;
  // Emptied, a field is as it came: what is sent and what is said of it both follow.
  const typed = (text: string) => onChange(text === '' ? undefined : text);

  if (option.kind === 'flag' && typeof option.default === 'boolean') {
    return (
      <div className="flex min-w-0 flex-col gap-1">
        <label className="text-foreground flex items-start gap-2 text-xs">
          <input
            type="checkbox"
            {...common}
            aria-required={undefined}
            checked={typeof draft === 'boolean' ? draft : option.default}
            onChange={(event) => onChange(event.target.checked)}
            className="mt-0.5"
          />
          <span>{label}</span>
        </label>
        {option.help !== '' ? (
          <p id={`${id}-help`} className="text-muted-foreground text-[11px] leading-snug">
            {option.help}
          </p>
        ) : null}
      </div>
    );
  }

  let control: ReactNode;
  switch (option.kind) {
    case 'flag':
      control = (
        <select
          {...common}
          value={draft === undefined ? '' : String(draft)}
          onChange={(event) =>
            onChange(event.target.value === '' ? undefined : event.target.value === 'true')
          }
          className={cn(FIELD_CONTROL, 'h-7')}
        >
          <option value="">{option.required ? 'Choose' : 'Not set'}</option>
          <option value="true">Yes</option>
          <option value="false">No</option>
        </select>
      );
      break;
    case 'choice': {
      const hasDefault = typeof option.default === 'string';
      control = (
        <select
          {...common}
          value={typeof draft === 'string' ? draft : hasDefault ? String(option.default) : ''}
          onChange={(event) => typed(event.target.value)}
          className={cn(FIELD_CONTROL, 'h-7')}
        >
          {hasDefault ? null : <option value="">{option.required ? 'Choose' : 'Not set'}</option>}
          {option.choices.map((choice) => {
            const without = enginesWithout(engines, option, choice);
            return (
              <option key={choice} value={choice} disabled={without.length > 0}>
                {choiceLabel(choice)}
                {without.length > 0 ? ` (not in ${without.map(engineLabel).join(', ')})` : ''}
              </option>
            );
          })}
        </select>
      );
      break;
    }
    case 'key':
    case 'keys': {
      const value =
        typeof draft === 'string' ? [draft] : Array.isArray(draft) ? (draft as string[]) : [];
      control = (
        <KeyPicker
          id={id}
          label={option.label}
          elements={elements}
          kinds={option.elements}
          value={value}
          multiple={option.kind === 'keys'}
          invalid={shownError !== undefined}
          {...(described === undefined ? {} : { describedBy: described })}
          onChange={(keys) =>
            onChange(keys.length === 0 ? undefined : option.kind === 'keys' ? keys : keys[0])
          }
        />
      );
      break;
    }
    case 'numbers': {
      const text = typeof draft === 'string' ? draft : '';
      const count = splitNumbers(text).length;
      control = (
        <>
          <textarea
            {...common}
            rows={3}
            value={text}
            placeholder="1, 0.95, 0.9"
            onChange={(event) => typed(event.target.value)}
            className={cn(FIELD_CONTROL, 'py-1 font-mono')}
          />
          {count > 0 ? (
            <p className="text-muted-foreground text-[11px]">
              {count} {count === 1 ? 'value' : 'values'}
            </p>
          ) : null}
        </>
      );
      break;
    }
    case 'rows':
      control = (
        <RowsField
          id={id}
          option={option}
          rows={Array.isArray(draft) ? (draft as RowDraft[]) : []}
          elements={elements}
          invalid={shownError !== undefined}
          onChange={(rows) => onChange(rows.length === 0 ? undefined : rows)}
        />
      );
      break;
    default:
      control = (
        <Input
          {...common}
          value={typeof draft === 'string' ? draft : ''}
          onChange={typed}
          placeholder={blankText(option)}
          inputMode={
            option.kind === 'number' ? 'decimal' : option.kind === 'integer' ? 'numeric' : 'text'
          }
          className="h-7 px-1.5 text-xs"
        />
      );
  }
  return (
    <Field
      id={id}
      label={label}
      required={option.required}
      help={option.help}
      error={shownError}
      group={option.kind === 'rows'}
    >
      {control}
    </Field>
  );
}

function RowsField({
  id,
  option,
  rows,
  elements,
  invalid,
  onChange,
}: {
  id: string;
  option: AnalysisOption;
  rows: readonly RowDraft[];
  elements: ReadonlyMap<string, KeyedElement>;
  invalid: boolean;
  onChange: (rows: RowDraft[]) => void;
}) {
  const [pasted, setPasted] = useState('');
  const setCell = (index: number, column: string, cell: string | boolean) =>
    onChange(rows.map((row, i) => (i === index ? { ...row, [column]: cell } : row)));
  return (
    <div className="flex flex-col gap-2">
      {rows.map((row, index) => (
        <fieldset
          key={index}
          className="border-border flex min-w-0 flex-col gap-1.5 rounded border p-2"
        >
          <legend className="text-muted-foreground px-1 text-[11px]">Row {index + 1}</legend>
          {option.columns.map((column) => {
            const cellId = `${id}-${index}-${column.name}`;
            const cell = row[column.name];
            const label = `${column.label}${unitSuffix(column.unit)}`;
            if (column.kind === 'flag') {
              return (
                <label key={column.name} className="flex items-center gap-2 text-xs">
                  <input
                    type="checkbox"
                    checked={cell === true}
                    onChange={(event) => setCell(index, column.name, event.target.checked)}
                  />
                  {label}
                </label>
              );
            }
            const text = typeof cell === 'string' ? cell : '';
            return (
              <div key={column.name} className="flex min-w-0 flex-col gap-0.5">
                <label htmlFor={cellId} className="text-muted-foreground text-[11px]">
                  {label}
                </label>
                {column.kind === 'key' ? (
                  <KeyPicker
                    id={cellId}
                    label={`${column.label}, row ${index + 1}`}
                    elements={elements}
                    kinds={column.elements}
                    value={text === '' ? [] : [text]}
                    onChange={(keys) => setCell(index, column.name, keys[0] ?? '')}
                  />
                ) : column.choices.length > 0 ? (
                  <select
                    id={cellId}
                    value={text}
                    onChange={(event) => setCell(index, column.name, event.target.value)}
                    className={cn(FIELD_CONTROL, 'h-7')}
                  >
                    <option value="">{column.required ? 'Choose' : 'Not set'}</option>
                    {column.choices.map((choice) => (
                      <option key={choice} value={choice}>
                        {choiceLabel(choice)}
                      </option>
                    ))}
                  </select>
                ) : (
                  <Input
                    id={cellId}
                    value={text}
                    onChange={(next) => setCell(index, column.name, next)}
                    inputMode={column.kind === 'number' ? 'decimal' : 'text'}
                    className="h-7 px-1.5 text-xs"
                  />
                )}
                {column.help !== '' ? (
                  <p className="text-muted-foreground text-[11px] leading-snug">{column.help}</p>
                ) : null}
              </div>
            );
          })}
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="self-start"
            aria-label={`Remove row ${index + 1} of ${option.label}`}
            onClick={() => onChange(rows.filter((_, i) => i !== index))}
          >
            Remove
          </Button>
        </fieldset>
      ))}
      <Button
        type="button"
        data-invalid={invalid || undefined}
        variant="outline"
        size="sm"
        className="self-start"
        onClick={() => onChange([...rows, {}])}
      >
        Add a row
      </Button>
      <details className="text-xs">
        <summary className="text-muted-foreground cursor-pointer focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none">
          Paste rows
        </summary>
        <div className="mt-1 flex flex-col gap-1">
          <label htmlFor={`${id}-paste`} className="text-muted-foreground text-[11px]">
            One row a line, from a spreadsheet or with commas:{' '}
            {option.columns.map((column) => column.name).join(', ')}
          </label>
          <textarea
            id={`${id}-paste`}
            rows={3}
            value={pasted}
            onChange={(event) => setPasted(event.target.value)}
            className={cn(FIELD_CONTROL, 'py-1 font-mono')}
          />
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="self-start"
            disabled={pasted.trim() === ''}
            onClick={() => {
              onChange([...rows, ...pastedRows(pasted, option.columns)]);
              setPasted('');
            }}
          >
            Add these rows
          </Button>
        </div>
      </details>
    </div>
  );
}

/** The fields of a list of options, over the drafts the form keeps. */
export function OptionFields({
  options,
  drafts,
  errors,
  tried,
  elements,
  engines = [],
  onChange,
}: {
  options: readonly AnalysisOption[];
  drafts: OptionDrafts;
  errors: Readonly<Record<string, string>>;
  tried: boolean;
  elements: ReadonlyMap<string, KeyedElement>;
  engines?: readonly AnalysisEngine[];
  onChange: (drafts: Record<string, OptionDraft | undefined>) => void;
}) {
  return (
    <>
      {options.map((option) => (
        <OptionField
          key={option.name}
          option={option}
          draft={drafts[option.name]}
          error={errors[option.name]}
          tried={tried}
          elements={elements}
          engines={engines}
          onChange={(draft) => onChange({ ...drafts, [option.name]: draft })}
        />
      ))}
    </>
  );
}
