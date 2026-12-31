/** One set of curves of a study: a plot with a line for each key, over one engine or several. */
import { useMemo } from 'react';
import type uPlot from 'uplot';
import type { StudyCurves } from '@/api/analysisTypes';
import { UPlot } from '@/components/plots/UPlot';
import { PALETTE_DARK, PALETTE_LIGHT } from '@/components/plots/TimeSeriesPlot';
import { Input } from '@/components/ui/Input';
import { ExportMenu } from '@/components/export/ExportMenu';
import { useExportCaseName } from '@/components/export/useExportCaseName';
import { engineLabel } from '@/lib/engines';
import { withNames } from '@/lib/keyNames';
import { useElementsByKey } from '@/lib/useElementsByKey';
import { useKept } from '@/lib/useKept';
import { useTheme } from '@/lib/useTheme';
import { DASHES, MAX_LINES, STUDY_PLOT_BOX } from './plotStyle';
import { columnLabel } from './study';
import { curvesCsv, lineNames, studyPlotData, type EngineAnswer } from './studyCurves';

export function StudyPlot({
  curves,
  answers,
  testId,
}: {
  curves: StudyCurves;
  answers: readonly EngineAnswer[];
  testId: string;
}) {
  const names = useMemo(() => lineNames(answers, curves.name), [answers, curves.name]);
  const elements = useElementsByKey();
  const [picked, setPicked] = useKept<readonly string[] | null>(`${testId}:lines`, null);
  const [filter, setFilter] = useKept(`${testId}:filter`, '');
  const caseName = useExportCaseName();
  const shown = useMemo(() => picked ?? names.slice(0, MAX_LINES), [names, picked]);
  const { resolvedTheme } = useTheme();
  const palette = resolvedTheme === 'dark' ? PALETTE_DARK : PALETTE_LIGHT;
  const several = answers.length > 1;
  const data = useMemo(
    () => studyPlotData(answers, curves.name, shown),
    [answers, curves.name, shown],
  );
  const options = useMemo<uPlot.Options>(() => {
    const xLabel = columnLabel({ label: curves.x, unit: curves.x_unit });
    return {
      width: 600,
      height: 220,
      scales: { x: { time: false } },
      series: [
        { label: xLabel },
        ...data.pieces.map((piece): uPlot.Series => ({
          label: several
            ? `${engineLabel(piece.engine)}: ${withNames(piece.line, elements)}`
            : withNames(piece.line, elements),
          stroke: palette[shown.indexOf(piece.line) % palette.length]!,
          width: 1.5,
          // A line of one point has nothing to draw between, so its points are drawn.
          points: { show: data.x.length < 3 },
          dash:
            DASHES[answers.findIndex((entry) => entry.engine === piece.engine) % DASHES.length] ??
            [],
        })),
      ],
      axes: [{ label: xLabel }, { label: columnLabel(curves) }],
      legend: { show: true },
    };
  }, [answers, curves, data, elements, palette, several, shown]);

  const words = filter.trim().toLowerCase();
  const visible = names.filter((name) => withNames(name, elements).toLowerCase().includes(words));
  const toggle = (name: string) =>
    setPicked(shown.includes(name) ? shown.filter((entry) => entry !== name) : [...shown, name]);

  return (
    <section aria-label={curves.label} className="flex flex-col gap-2" data-testid={testId}>
      <div className="flex items-center justify-between gap-2">
        <h4 className="text-foreground text-xs font-semibold">{curves.label}</h4>
        <ExportMenu
          formats={['csv']}
          disabled={names.length === 0}
          panel={testId}
          caseName={caseName}
          onExportCsv={() => curvesCsv(curves, answers, elements)}
          className="h-6 px-2"
        />
      </div>
      {names.length === 0 ? (
        <p className="text-muted-foreground text-xs">This result has no curve here.</p>
      ) : (
        <>
          {names.length > MAX_LINES ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <Input
                  value={filter}
                  onChange={setFilter}
                  aria-label={`Filter the lines of ${curves.label}`}
                  placeholder="Filter lines"
                  className="h-7 max-w-xs px-1.5 text-xs"
                />
                <span className="text-muted-foreground text-xs">
                  {shown.length} of {names.length} lines drawn, up to {MAX_LINES} at once.
                </span>
              </div>
              <div
                role="group"
                aria-label={`Lines of ${curves.label} to plot`}
                className="border-border flex max-h-32 flex-wrap gap-x-3 gap-y-1 overflow-auto rounded border p-2"
              >
                {visible.map((name) => (
                  <label key={name} className="flex items-center gap-1 text-xs">
                    <input
                      type="checkbox"
                      checked={shown.includes(name)}
                      disabled={!shown.includes(name) && shown.length >= MAX_LINES}
                      onChange={() => toggle(name)}
                    />
                    {withNames(name, elements)}
                  </label>
                ))}
                {visible.length === 0 ? (
                  <span className="text-muted-foreground text-xs">No line matches the filter.</span>
                ) : null}
              </div>
            </>
          ) : null}
          {several ? (
            <p className="text-muted-foreground text-xs">
              A line has one colour, and each engine its own line style.
            </p>
          ) : null}
          <div className={STUDY_PLOT_BOX}>
            <UPlot
              options={options}
              data={[data.x, ...data.values] as uPlot.AlignedData}
              emptyFallback={
                <span className="text-muted-foreground text-xs">Pick a line to plot.</span>
              }
            />
          </div>
        </>
      )}
    </section>
  );
}
