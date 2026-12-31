/** The time-domain plot, shared by one-engine results and the comparison. */
import { useMemo } from 'react';
import type uPlot from 'uplot';
import type { AnalysisOutcome } from '@/api/analysisTypes';
import { UPlot } from '@/components/plots/UPlot';
import { PALETTE_DARK, PALETTE_LIGHT } from '@/components/plots/TimeSeriesPlot';
import { Input } from '@/components/ui/Input';
import { engineLabel } from '@/lib/engines';
import { namedKey } from '@/lib/keyNames';
import { useElementsByKey } from '@/lib/useElementsByKey';
import { useKept } from '@/lib/useKept';
import { useTheme } from '@/lib/useTheme';
import { buildComparisonPlot } from './differences';
import { DASHES, PLOT_BOX } from './plotStyle';
import {
  buildTdsPlot,
  quantityUnit,
  seriesElements,
  TDS_QUANTITIES,
  type TdsQuantity,
} from './tables';

const NONE_PICKED: Partial<Record<TdsQuantity, string[]>> = {};

export function ResultsTds({
  outcomes,
  comparison = false,
  testId = 'analysis-tds',
}: {
  outcomes: readonly AnalysisOutcome[];
  comparison?: boolean;
  testId?: string;
}) {
  const documents = useMemo(
    () =>
      outcomes.flatMap((outcome) =>
        outcome.document === null ? [] : [{ engine: outcome.engine, document: outcome.document }],
      ),
    [outcomes],
  );
  const byKey = useElementsByKey();
  const mine = `${testId}:${documents.map(({ engine }) => engine).join('+')}`;
  const [quantity, setQuantity] = useKept<TdsQuantity>(`${mine}:quantity`, 'voltage');
  const [filter, setFilter] = useKept(`${mine}:filter`, '');
  const [picked, setPicked] = useKept(`${mine}:lines`, NONE_PICKED);
  const elements = useMemo(
    () =>
      seriesElements(
        documents.map((entry) => entry.document),
        quantity,
      ),
    [documents, quantity],
  );
  const selected = picked[quantity] ?? elements.slice(0, 12);
  const visible = elements.filter((element) =>
    namedKey(element, byKey).toLowerCase().includes(filter.trim().toLowerCase()),
  );
  const { resolvedTheme } = useTheme();
  const palette = resolvedTheme === 'dark' ? PALETTE_DARK : PALETTE_LIGHT;

  const chart = useMemo(() => {
    if (comparison) return buildComparisonPlot(documents, quantity, selected);
    const first = documents[0];
    if (first === undefined) return null;
    const plot = buildTdsPlot(first.document, quantity, selected);
    return {
      ...plot,
      series: plot.labels.map((element, index) => ({
        engine: first.engine,
        element,
        label: element,
        elementIndex: index,
      })),
    };
  }, [comparison, documents, quantity, selected]);

  const options = useMemo<uPlot.Options>(() => {
    const series: uPlot.Series[] = [{ label: 'Time (s)' }];
    for (const description of chart?.series ?? []) {
      const engineIndex = documents.findIndex((entry) => entry.engine === description.engine);
      const called = namedKey(description.element, byKey);
      series.push({
        label: comparison ? `${engineLabel(description.engine)}: ${called}` : called,
        stroke: palette[description.elementIndex % palette.length]!,
        width: 1.5,
        points: { show: false },
        dash: comparison ? DASHES[engineIndex % DASHES.length] : [],
      });
    }
    return {
      width: 600,
      height: 220,
      scales: { x: { time: false } },
      series,
      axes: [{ label: 'Time (s)' }, { label: quantityUnit(quantity) }],
      legend: { show: true },
    };
  }, [byKey, chart, comparison, documents, palette, quantity]);

  const toggle = (element: string) => {
    const current = picked[quantity] ?? elements.slice(0, 12);
    const next = current.includes(element)
      ? current.filter((entry) => entry !== element)
      : current.length < 12
        ? [...current, element]
        : current;
    setPicked({ ...picked, [quantity]: next });
  };

  if (documents.length === 0) {
    return <p className="text-muted-foreground text-xs">This result has no time series.</p>;
  }
  return (
    <section
      aria-label={comparison ? 'Compared time-domain series' : 'Time-domain results'}
      className="flex flex-col gap-2"
    >
      <div className="flex flex-wrap items-center gap-2">
        <label htmlFor={`${testId}-quantity`} className="text-muted-foreground text-xs">
          Quantity
        </label>
        <select
          id={`${testId}-quantity`}
          data-testid={`${testId}-quantity`}
          value={quantity}
          onChange={(event) => setQuantity(event.target.value as TdsQuantity)}
          className="border-border bg-background text-foreground h-7 rounded border px-1.5 text-xs focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none"
        >
          {TDS_QUANTITIES.map((entry) => (
            <option key={entry.value} value={entry.value}>
              {entry.label}
            </option>
          ))}
        </select>
        <span className="text-muted-foreground text-xs">Pick up to 12 elements.</span>
      </div>
      <Input
        value={filter}
        onChange={setFilter}
        aria-label="Filter elements"
        placeholder="Filter elements"
        data-testid={`${testId}-filter`}
        className="h-7 max-w-xs px-1.5 text-xs"
      />
      <div
        className="border-border flex max-h-32 flex-wrap gap-x-3 gap-y-1 overflow-auto rounded border p-2"
        role="group"
        aria-label="Elements to plot"
      >
        {visible.map((element) => {
          const checked = selected.includes(element);
          return (
            <label key={element} className="flex items-center gap-1 text-xs">
              <input
                type="checkbox"
                checked={checked}
                disabled={!checked && selected.length >= 12}
                onChange={() => toggle(element)}
                aria-label={`Plot ${namedKey(element, byKey)}`}
              />
              {namedKey(element, byKey)}
            </label>
          );
        })}
        {visible.length === 0 ? (
          <span className="text-muted-foreground text-xs">No elements match the filter.</span>
        ) : null}
      </div>
      <div className={PLOT_BOX} data-testid={`${testId}-plot`}>
        <UPlot
          options={options}
          data={chart?.data ?? [new Float64Array()]}
          emptyFallback={
            <span className="text-muted-foreground text-xs">Pick an element to plot.</span>
          }
        />
      </div>
    </section>
  );
}
