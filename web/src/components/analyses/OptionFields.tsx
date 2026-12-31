/**
 * The fields of an analysis, drawn from the option list the server gives. A
 * field knows the kind of its option and nothing else, so an option the server
 * learns to take is in the form without a change here.
 */
import { useId, type ReactNode } from 'react';
import type { AnalysisEngine, AnalysisOption } from '@/api/analysisTypes';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/Input';
import { cn } from '@/lib/cn';
import type { KeyedElement } from '@/lib/elementKeys';
import { engineLabel } from '@/lib/engines';
import { FIELD_CONTROL } from './fieldControl';
import { KeyPicker } from './KeyPicker';
import { ProfileMaker, Sparkline } from './ProfileMaker';
import { RowsField } from './RowsField';
import {
  enginesWithout,
  shortNumber,
  splitNumbers,
  typicalDraft,
  unitSuffix,
  type CellProblem,
  type OptionDraft,
  type OptionDrafts,
  type RowDraft,
} from './options';

/** What an empty field means, in its place. */
function blankText(option: AnalysisOption): string {
  if (typeof option.default === 'number') return shortNumber(option.default);
  if (typeof option.default === 'string') return choiceLabel(option, option.default);
  if (Array.isArray(option.default)) return option.default.join(', ');
  return option.required ? 'Required' : 'Not set';
}

function choiceLabel(option: AnalysisOption, choice: string): string {
  return option.choice_labels[choice] ?? choice.replaceAll('_', ' ');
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
  /** The analysis the option is of. */
  routine: string;
  option: AnalysisOption;
  draft: OptionDraft | undefined;
  /** What stops the run in this field. */
  error: string | undefined;
  /** The cell of a table that stops it. */
  cell?: CellProblem | undefined;
  /** The length of a step in the form, in minutes, for an option of values step by step. */
  stepMinutes?: number;
  /** Whether the user asked for a run, which is when an empty field is an error to show. */
  tried: boolean;
  elements: ReadonlyMap<string, KeyedElement>;
  /** The engines chosen, which need not have every choice of an option. */
  engines?: readonly AnalysisEngine[];
  onChange: (draft: OptionDraft | undefined) => void;
}

export function OptionField({
  routine,
  option,
  draft,
  error,
  cell,
  stepMinutes = 60,
  tried,
  elements,
  engines = [],
  onChange,
}: OptionFieldProps) {
  const id = useId();
  const untouched = draft === undefined && (option.default ?? null) === null;
  // A table is filled in a cell at a time, so what it still lacks is said once a run is asked for.
  const early = untouched || option.kind === 'rows';
  const shownError = early && !tried ? undefined : error;
  const usual = draft === undefined ? typicalDraft(option) : null;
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
                {choiceLabel(option, choice)}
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
      const absent = option.case_choices.filter((choice) => !value.includes(String(choice.value)));
      control = (
        <>
          <KeyPicker
            id={id}
            label={option.label}
            elements={elements}
            kinds={option.elements}
            value={value}
            multiple={option.kind === 'keys'}
            offersSelected
            invalid={shownError !== undefined}
            {...(described === undefined ? {} : { describedBy: described })}
            onChange={(keys) =>
              onChange(keys.length === 0 ? undefined : option.kind === 'keys' ? keys : keys[0])
            }
          />
          {option.kind === 'keys' && absent.length > 0 ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-auto self-start text-left whitespace-normal"
              onClick={() => onChange([...value, ...absent.map((choice) => String(choice.value))])}
            >
              Add {absent.map((choice) => choice.label).join(', ')}
            </Button>
          ) : null}
        </>
      );
      break;
    }
    case 'numbers': {
      const text = typeof draft === 'string' ? draft : '';
      const numbers = splitNumbers(text).map(Number);
      const count = numbers.length;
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
          {error === undefined ? <Sparkline values={numbers} /> : null}
          <ProfileMaker
            label={option.label}
            stepMinutes={option.step_minutes ?? stepMinutes}
            wholeDay={option.step_minutes !== null}
            onMake={(values) => onChange(values.join(', '))}
          />
        </>
      );
      break;
    }
    case 'rows':
      control = (
        <RowsField
          id={id}
          routine={routine}
          option={option}
          rows={Array.isArray(draft) ? (draft as RowDraft[]) : []}
          elements={elements}
          invalid={shownError !== undefined}
          problem={shownError === undefined ? undefined : cell}
          onChange={(rows) => onChange(rows.length === 0 ? undefined : rows)}
        />
      );
      break;
    default:
      if (option.case_choices.length > 0) {
        control = (
          <select
            {...common}
            value={typeof draft === 'string' ? draft : ''}
            onChange={(event) => typed(event.target.value)}
            className={cn(FIELD_CONTROL, 'h-7')}
          >
            <option value="">{option.required ? 'Choose' : 'Not set'}</option>
            {option.case_choices.map((choice) => (
              <option key={choice.value} value={String(choice.value)}>
                {choice.label}
              </option>
            ))}
          </select>
        );
        break;
      }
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
      {usual !== null ? (
        <p className="text-muted-foreground text-[11px]">
          Usual: {choiceLabel(option, usual)}{' '}
          <button
            type="button"
            aria-label={`Use the usual value of ${option.label}`}
            onClick={() => onChange(usual)}
            className="text-primary rounded underline focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none"
          >
            Use
          </button>
        </p>
      ) : null}
    </Field>
  );
}

/** The fields of a list of options, over the drafts the form keeps. */
export function OptionFields({
  routine,
  options,
  drafts,
  errors,
  cells = {},
  stepMinutes,
  tried,
  elements,
  engines = [],
  onChange,
}: {
  routine: string;
  options: readonly AnalysisOption[];
  drafts: OptionDrafts;
  errors: Readonly<Record<string, string>>;
  cells?: Readonly<Record<string, CellProblem>>;
  stepMinutes?: number | undefined;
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
          routine={routine}
          option={option}
          draft={drafts[option.name]}
          error={errors[option.name]}
          cell={cells[option.name]}
          {...(stepMinutes === undefined ? {} : { stepMinutes })}
          tried={tried}
          elements={elements}
          engines={engines}
          onChange={(draft) => onChange({ ...drafts, [option.name]: draft })}
        />
      ))}
    </>
  );
}
