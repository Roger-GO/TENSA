import { useEffect, useId, useRef, useState } from 'react';
import { useExportCase, useExportFormats } from '@/api/queries';
import type { ExportCaseRequest, ExportCaseResponse, ExportFormat } from '@/api/analysisTypes';
import { ProblemDetailsError } from '@/api/client';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogTitle,
} from '@/components/ui/dialog';
import { engineLabel } from '@/lib/engines';
import { EXPORT_CASE, EXPORT_CASE_WHAT } from '@/lib/exportWording';
import { NAME_OF_A_NEW_SYSTEM, suggestedCopyName } from '@/lib/savedCopy';
import { toast } from '@/lib/toast';
import { useCaseStore } from '@/store/case';

export interface ExportCaseDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

function readersOf(format: ExportFormat): string {
  if (format.read_by.length === 0) return 'Opens in TENSA, for every engine';
  return `Opens in ${format.read_by.map(engineLabel).join(', ')}`;
}

function filesLine(filename: string, format: ExportFormat | undefined): string {
  if (format === undefined) return 'Choose a format to see the files that will be written.';
  const name = filename.trim() || NAME_OF_A_NEW_SYSTEM;
  const files = format.extensions.map((extension) => `${name}${extension}`);
  if (format.format === 'psse' && files.length > 1) {
    return `Will write ${files[0]}, and ${files.slice(1).join(', ')} when the case has dynamics.`;
  }
  return `Will write ${files.join(' and ')}.`;
}

function refusalMessage(error: Error): string {
  if (error instanceof ProblemDetailsError) {
    return error.detail ?? error.title ?? 'The server refused the export.';
  }
  return error.message;
}

/**
 * The files of that name that are there, out of the server's refusal. Null for a 409
 * of another kind (an engine that is not installed), which replacing does not answer.
 */
function filesInTheWay(error: Error): string | null {
  if (!(error instanceof ProblemDetailsError) || error.status !== 409) return null;
  return /^(.+) already there;/.exec(error.detail ?? '')?.[1] ?? null;
}

/**
 * Write the open case into the workspace, in the format that is chosen. Once it is written the
 * dialog says so and has one button, Close; another format or name brings Export back.
 */
export function ExportCaseDialog({ open, onOpenChange }: ExportCaseDialogProps) {
  const selection = useCaseStore((s) => s.selection);
  const formatsQuery = useExportFormats(open);
  const exportMutation = useExportCase();
  const filenameInput = useRef<HTMLInputElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const detailsId = useId();
  const [filename, setFilename] = useState(() => suggestedCopyName(selection));
  const [chosen, setChosen] = useState<string | null>(null);
  const [conflict, setConflict] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ExportCaseResponse | null>(null);
  const [wasOpen, setWasOpen] = useState(open);

  if (open !== wasOpen) {
    setWasOpen(open);
    if (open) {
      setFilename(suggestedCopyName(selection));
      setConflict(null);
      setError(null);
      setResult(null);
    }
  }

  // The button that had the focus goes with the export, so the one that is left takes it.
  useEffect(() => {
    if (result !== null) closeButton.current?.focus();
  }, [result]);

  const formats = formatsQuery.data?.formats ?? [];
  const selected =
    formats.find((format) => format.format === chosen && format.available) ??
    formats.find((format) => format.available);

  const submit = (overwrite: boolean) => {
    const name = filename.trim();
    if (selected === undefined || exportMutation.isPending) return;
    if (name === '') {
      setError('Enter a file name.');
      return;
    }
    setError(null);
    setResult(null);
    const body: ExportCaseRequest = {
      format: selected.format,
      filename: name,
      overwrite,
    };
    exportMutation.mutate(body, {
      onSuccess: (response) => {
        toast.success(`Exported ${response.files.join(', ')}`);
        setConflict(null);
        setResult(response);
      },
      onError: (cause) => {
        const inTheWay = overwrite ? null : filesInTheWay(cause);
        setConflict(inTheWay);
        if (inTheWay === null) setError(refusalMessage(cause));
      },
    });
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        className="flex max-h-[calc(100dvh-2rem)] flex-col"
        onOpenAutoFocus={(event) => {
          event.preventDefault();
          filenameInput.current?.focus();
          filenameInput.current?.select();
        }}
      >
        <DialogTitle>{EXPORT_CASE}</DialogTitle>
        <DialogDescription className="mt-2">
          {EXPORT_CASE_WHAT} The case you have open is not changed.
        </DialogDescription>
        {/* The formats scroll; the name and the buttons stay in view under them. */}
        <form
          className="flex min-h-0 flex-col"
          onSubmit={(event) => {
            event.preventDefault();
            if (result === null) submit(false);
          }}
        >
          <div className="mt-4 min-h-24 overflow-y-auto" data-testid="export-formats-scroll">
            <fieldset data-testid="export-formats" className="flex flex-col gap-3">
              <legend className="text-muted-foreground text-xs font-medium">Format</legend>
              {formatsQuery.isLoading ? (
                <p className="text-muted-foreground text-sm">Reading the export formats…</p>
              ) : null}
              {formatsQuery.isError ? (
                <p role="alert" className="text-sm">
                  {refusalMessage(formatsQuery.error)}
                </p>
              ) : null}
              {!formatsQuery.isLoading && !formatsQuery.isError && formats.length === 0 ? (
                <p className="text-muted-foreground text-sm">No export format is available.</p>
              ) : null}
              {formats.map((format) => (
                <div key={format.format}>
                  <label className="flex items-start gap-2 text-sm">
                    <input
                      type="radio"
                      name="export-format"
                      className="mt-1"
                      data-testid={`export-format-${format.format}`}
                      aria-label={format.label}
                      checked={selected?.format === format.format}
                      disabled={!format.available || exportMutation.isPending}
                      onChange={() => {
                        setChosen(format.format);
                        setConflict(null);
                        setError(null);
                        setResult(null);
                      }}
                      aria-describedby={selected?.format === format.format ? detailsId : undefined}
                    />
                    <span className="flex flex-col gap-0.5">
                      <strong>{format.label}</strong>
                      <span className="text-muted-foreground text-xs">
                        {format.extensions.join(', ')}
                      </span>
                      <span className="text-muted-foreground text-xs">{readersOf(format)}</span>
                      {!format.available && format.reason !== null ? (
                        <span className="text-muted-foreground text-xs">{format.reason}</span>
                      ) : null}
                    </span>
                  </label>
                  {selected?.format === format.format ? (
                    <div
                      id={detailsId}
                      data-testid="export-format-details"
                      className="text-muted-foreground ml-6 flex flex-col gap-1 text-xs"
                    >
                      <div>
                        <span className="font-medium">What it keeps</span>
                        <ul className="list-disc pl-5">
                          {format.keeps.map((kept) => (
                            <li key={kept}>{kept}</li>
                          ))}
                        </ul>
                      </div>
                      {format.leaves_out.length > 0 ? (
                        <div>
                          <span className="font-medium">What it leaves out</span>
                          <ul className="list-disc pl-5">
                            {format.leaves_out.map((leftOut) => (
                              <li key={leftOut}>{leftOut}</li>
                            ))}
                          </ul>
                        </div>
                      ) : (
                        <p>It holds everything of the case.</p>
                      )}
                    </div>
                  ) : null}
                </div>
              ))}
            </fieldset>
          </div>

          <label className="mt-4 flex shrink-0 flex-col gap-1">
            <span className="text-muted-foreground text-xs font-medium">
              Filename (without extension)
            </span>
            <input
              ref={filenameInput}
              type="text"
              value={filename}
              disabled={exportMutation.isPending}
              onChange={(event) => {
                setFilename(event.target.value);
                setConflict(null);
                setError(null);
                setResult(null);
              }}
              className="bg-background border-border h-8 rounded border px-2 font-mono text-sm"
              data-testid="export-filename"
            />
            <span className="text-muted-foreground text-xs" data-testid="export-files">
              {filesLine(filename, selected)}
            </span>
          </label>

          {conflict !== null ? (
            <div role="alert" className="mt-4 text-sm" data-testid="export-conflict">
              Replace {conflict}?
            </div>
          ) : null}
          {error !== null ? (
            <div
              role="alert"
              data-testid="export-error"
              className="border-danger/30 bg-danger/10 text-foreground mt-4 rounded-[var(--radius-sm)] border px-2 py-1.5 text-xs"
            >
              {error}
            </div>
          ) : null}
          {result !== null ? (
            <div
              role="status"
              className="mt-4 max-h-40 shrink-0 overflow-y-auto text-sm"
              data-testid="export-result"
            >
              <p>Wrote {result.files.join(', ')}.</p>
              {result.notes.length > 0 ? (
                <>
                  <p className="mt-2 font-medium">Where the file differs from the case</p>
                  <ul className="list-disc pl-5" data-testid="export-notes">
                    {result.notes.map((note) => (
                      <li key={note}>{note}</li>
                    ))}
                  </ul>
                </>
              ) : null}
            </div>
          ) : null}

          <DialogFooter className="mt-4 shrink-0">
            {result !== null ? (
              <Button
                type="button"
                variant="primary"
                size="sm"
                ref={closeButton}
                onClick={() => onOpenChange(false)}
              >
                Close
              </Button>
            ) : conflict !== null ? (
              <>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={exportMutation.isPending}
                  onClick={() => setConflict(null)}
                >
                  Cancel
                </Button>
                <Button
                  type="button"
                  variant="danger"
                  size="sm"
                  disabled={exportMutation.isPending}
                  data-testid="export-replace"
                  onClick={() => submit(true)}
                >
                  Replace
                </Button>
              </>
            ) : (
              <>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={exportMutation.isPending}
                  onClick={() => onOpenChange(false)}
                >
                  Cancel
                </Button>
                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  disabled={
                    selected === undefined || filename.trim() === '' || exportMutation.isPending
                  }
                  data-testid="export-confirm"
                >
                  {exportMutation.isPending ? 'Exporting…' : 'Export'}
                </Button>
              </>
            )}
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
