/** The fields the disturbance forms are made of, each with its label and what is wrong with it. */
import type { ReactNode } from 'react';
import { cn } from '@/lib/cn';
import type { DisturbedElement } from './disturbedElements';
import { useNumberText } from './useNumberText';

export function FieldRow({
  id,
  label,
  error,
  hint,
  children,
}: {
  id: string;
  label: string;
  error?: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-muted-foreground text-xs font-medium">
        {label}
      </label>
      {children}
      {hint !== undefined && hint !== '' ? (
        <span data-testid={`hint-${id}`} className="text-muted-foreground text-[10px]">
          {hint}
        </span>
      ) : null}
      {error !== undefined ? (
        <span role="alert" data-testid={`error-${id}`} className="text-danger text-[10px]">
          {error}
        </span>
      ) : null}
    </div>
  );
}

export function NumberField({
  id,
  label,
  value,
  onChange,
  error,
  hint,
}: {
  id: string;
  label: string;
  /** `NaN` while nothing that is a number is typed. */
  value: number;
  onChange: (next: number) => void;
  error?: string;
  hint?: string;
}) {
  const [text, setText] = useNumberText(value);
  return (
    <FieldRow id={id} label={label} error={error} hint={hint}>
      <input
        id={id}
        data-testid={`field-${id}`}
        type="text"
        inputMode="decimal"
        value={text}
        onChange={(event) => {
          setText(event.target.value);
          const typed = event.target.value.trim();
          onChange(typed === '' ? Number.NaN : Number(typed));
        }}
        className={cn(
          'bg-background border-border h-7 rounded border px-2 font-mono text-xs',
          error !== undefined ? 'border-danger' : '',
        )}
      />
    </FieldRow>
  );
}

export interface Choice {
  value: string;
  label: string;
}

export function SelectField({
  id,
  label,
  value,
  choices,
  onChange,
  placeholder,
  disabled,
  error,
  hint,
}: {
  id: string;
  label: string;
  value: string;
  choices: readonly Choice[];
  onChange: (next: string) => void;
  /** What the field says while nothing is chosen; without it one always is. */
  placeholder?: string;
  disabled?: boolean;
  error?: string;
  hint?: string;
}) {
  return (
    <FieldRow id={id} label={label} error={error} hint={hint}>
      <select
        id={id}
        data-testid={id}
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
        className={cn(
          'bg-background border-border h-7 rounded border px-2 text-xs',
          error !== undefined ? 'border-danger' : '',
        )}
      >
        {placeholder !== undefined ? (
          <option value="" disabled>
            {placeholder}
          </option>
        ) : null}
        {choices.map((choice) => (
          <option key={choice.value} value={choice.value}>
            {choice.label}
          </option>
        ))}
      </select>
    </FieldRow>
  );
}

/** Pick one of `elements`. One the list does not have goes by its key. */
export function ElementField({
  id,
  label,
  elements,
  value,
  onChange,
  none,
  error,
  hint,
}: {
  id: string;
  label: string;
  elements: readonly DisturbedElement[];
  value: string;
  onChange: (key: string) => void;
  /** What is said where the case has none. */
  none: string;
  error?: string;
  hint?: string;
}) {
  const choices = elements.map((element) => ({ value: element.key, label: element.label }));
  if (value !== '' && !choices.some((choice) => choice.value === value)) {
    choices.push({ value, label: value });
  }
  return (
    <SelectField
      id={id}
      label={label}
      value={value}
      choices={choices}
      placeholder={choices.length === 0 ? none : 'Pick one'}
      disabled={choices.length === 0}
      onChange={onChange}
      error={error}
      hint={hint}
    />
  );
}
