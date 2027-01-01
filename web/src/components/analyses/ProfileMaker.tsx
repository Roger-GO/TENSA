/** Makes the values of a load profile, so that nobody has to type a day of them. */
import { useId, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/Input';
import { cn } from '@/lib/cn';
import { FIELD_CONTROL } from './fieldControl';
import { profileProblem, profileValues, type ProfileShape } from './profile';

export function ProfileMaker({
  label,
  stepMinutes,
  wholeDay = false,
  onMake,
}: {
  /** The field the values are for. */
  label: string;
  /** The length of a step in the form, which says how many make a day. */
  stepMinutes: number;
  /** The field takes a day of steps, neither more nor fewer. */
  wholeDay?: boolean;
  onMake: (values: number[]) => void;
}) {
  const id = useId();
  const [shape, setShape] = useState<ProfileShape>('day');
  const [low, setLow] = useState('0.6');
  const [high, setHigh] = useState('1');
  const [peakHour, setPeakHour] = useState('18');
  const [typedSteps, setSteps] = useState('');
  const day = Math.max(1, Math.round((24 * 60) / stepMinutes));
  const number = (text: string) => (text.trim() === '' ? NaN : Number(text));
  const ask = {
    shape,
    low: number(low),
    high: number(high),
    peakHour: number(peakHour),
    steps: typedSteps.trim() === '' ? day : Number(typedSteps),
    stepMinutes,
  };
  const problem = profileProblem(ask);
  const field = (
    name: string,
    text: string,
    value: string,
    set: (next: string) => void,
    placeholder?: string,
  ) => (
    <div className="flex min-w-0 flex-col gap-0.5">
      <label htmlFor={`${id}-${name}`} className="text-muted-foreground text-[11px]">
        {text}
      </label>
      <Input
        id={`${id}-${name}`}
        value={value}
        onChange={set}
        inputMode="decimal"
        placeholder={placeholder}
        className="h-7 px-1.5 text-xs"
      />
    </div>
  );
  return (
    <details className="text-xs" data-testid="profile-maker">
      <summary className="text-muted-foreground cursor-pointer focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none">
        Make a profile
      </summary>
      <div
        role="group"
        aria-label={`Make values for ${label}`}
        className="mt-1 flex flex-col gap-2"
      >
        <div className="flex min-w-0 flex-col gap-0.5">
          <label htmlFor={`${id}-shape`} className="text-muted-foreground text-[11px]">
            Shape
          </label>
          <select
            id={`${id}-shape`}
            value={shape}
            onChange={(event) => setShape(event.target.value as ProfileShape)}
            className={cn(FIELD_CONTROL, 'h-7')}
          >
            <option value="day">A day, from midnight, with one peak</option>
            <option value="ramp">A straight ramp</option>
          </select>
        </div>
        <div className="grid grid-cols-2 gap-2">
          {field('low', shape === 'day' ? 'Lowest (pu)' : 'First (pu)', low, setLow)}
          {field('high', shape === 'day' ? 'Highest (pu)' : 'Last (pu)', high, setHigh)}
          {shape === 'day' ? field('peak', 'Peak at (hour)', peakHour, setPeakHour) : null}
          {wholeDay ? null : field('steps', 'Steps', typedSteps, setSteps, String(day))}
        </div>
        {problem !== null ? (
          <p role="alert" className="text-danger">
            {problem}
          </p>
        ) : null}
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="self-start"
          disabled={problem !== null}
          onClick={() => onMake(profileValues(ask))}
        >
          Use these values
        </Button>
      </div>
    </details>
  );
}

/** The values as a line, so a digit out of place is seen. */
export function Sparkline({ values }: { values: readonly number[] }) {
  if (values.length < 2) return null;
  const top = Math.max(...values, 0);
  const points = values
    .map((value, index) => {
      const x = (index / (values.length - 1)) * 100;
      return `${x.toFixed(2)},${(top === 0 ? 24 : 24 - (value / top) * 22).toFixed(2)}`;
    })
    .join(' ');
  return (
    <svg
      viewBox="0 0 100 25"
      preserveAspectRatio="none"
      aria-hidden="true"
      className="text-primary border-border h-8 w-full rounded border"
    >
      <polyline
        points={points}
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  );
}
