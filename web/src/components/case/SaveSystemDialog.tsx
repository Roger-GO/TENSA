import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogTitle,
} from '@/components/ui/dialog';
import { useSaveCase } from '@/api/queries';
import { parseWorkspacePath } from '@/api/types';
import { useSessionStore } from '@/store/session';
import { useCaseStore } from '@/store/case';
import { draftCaseKey, draftKeyOfPath, useDraftsStore } from '@/store/drafts';
import { useEditJournalStore } from '@/store/editJournal';
import { ProblemDetailsError } from '@/api/client';
import { cn } from '@/lib/cn';
import { engineSaveFormats } from '@/lib/engines';
import type { SaveFormat } from '@/lib/engines';
import { EXPORT_CASE_COMMAND } from '@/lib/exportWording';
import { midSentence } from '@/lib/midSentence';
import { useOpenCase } from '@/lib/openCase';
import { baseName } from '@/lib/paths';
import {
  NAME_OF_A_NEW_SYSTEM,
  NOW_THE_OPEN_CASE,
  OPEN_THE_COPY,
  SAVED_COPY_TOAST_ID,
  openCasePath,
  stillEditing,
  suggestedCopyName,
  whatSavingDoes,
} from '@/lib/savedCopy';
import { saveInPlaceTarget } from '@/lib/saveInPlace';
import { toast } from '@/lib/toast';
import { useSafeTimeout } from '@/lib/useSafeTimeout';
import { useWriteLayoutSidecar } from '@/lib/useSaveOpenCase';

/**
 * "Save system as" format-picker modal: the whole system, written to a new file
 * in the workspace in a format of the user's choosing. (Save, Ctrl/Cmd+S, writes
 * the open file back instead where that is safe, and asks for this modal where it
 * is not; the modal then says why.)
 *
 * Controlled, so whoever owns an always-mounted copy can open it from anywhere:
 * the Workspace menu keeps one for its menu item, the palette command and
 * Ctrl/Cmd+S.
 *
 * The first save of a system built here gives it its file: the server says so (`opened`),
 * and the page goes on with that file as its open case. Any other save is a copy:
 * the session goes on with the case it had open, which
 * a user who expects Save as to move them to the new file cannot tell from the
 * diagram. So a save says which file is still being edited, in a notice with a
 * button that opens the copy, and the Project tab keeps saying it under the
 * name of the loaded case (`savedCopy` of the case store, `CaseNav`).
 *
 * The modal has:
 *
 * - Filename input (workspace-relative; extension auto-derived from
 *   format). It opens on a name made from the open case's (`wscc9-copy`),
 *   selected, so typing replaces it and Enter saves under it.
 * - Format radio: xlsx (ANDES native), raw, m, or json, as the session's
 *   engine lists them. ANDES 2.0 has no PSS/E writer, so .raw comes from
 *   the substrate's own v33 writer (`server/src/tensa/core/psse_writer.py`).
 *   A .raw holds no dynamic data, and the option says so: the machines and
 *   controllers of the case are left out of it. A .m is written by the
 *   server through ANDES's MATPOWER writer and holds the power-flow data
 *   only, no dynamic models.
 * - Submit fires `useSaveCase()`. On 409 (file exists) the modal flips
 *   to an "Overwrite?" confirmation.
 */
export interface SaveSystemDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Close this dialog and open the export dialog in the same host. */
  onExport?: () => void;
}

const EXT_BY_FORMAT: Record<SaveFormat, string> = {
  tensa: '.xlsx',
  xlsx: '.xlsx',
  json: '.json',
  raw: '.raw',
  m: '.m',
};

/** What each format's radio is called. */
const FORMAT_LABEL: Record<SaveFormat, string> = {
  tensa: 'TENSA workbook (.xlsx)',
  xlsx: 'ANDES workbook (.xlsx)',
  raw: 'PSS/E (.raw)',
  m: 'MATPOWER (.m)',
  json: 'ANDES JSON (.json)',
};

/** What each format's radio says after its name. */
const FORMAT_DESCRIPTION: Record<SaveFormat, string> = {
  tensa: 'keeps everything, for every engine, and reads clearly in Excel',
  xlsx: 'what ANDES has a place for, in its own sheets',
  raw: 'the network, with a .dyr beside it when the case has dynamic models',
  m: 'the power flow data and the costs, no dynamic models',
  json: 'what ANDES has a place for, as text',
};

/** Over the notes of a save. */
const NOT_AS_THE_SYSTEM = 'Left out of the file, or written another way';

function ensureExtension(filename: string, format: SaveFormat): string {
  const ext = EXT_BY_FORMAT[format];
  if (filename.endsWith(ext)) return filename;
  // Strip any other recognized extension before appending.
  const stripped = filename.replace(/\.(xlsx|json|raw|dyr|m)$/i, '');
  return stripped + ext;
}

export function SaveSystemDialog({
  open: modalOpen,
  onOpenChange,
  onExport,
}: SaveSystemDialogProps) {
  const sessionId = useSessionStore((s) => s.sessionId);
  const engine = useSessionStore((s) => s.engine);
  // Store mirror of the engines query (kept in sync by `useEnginesSync`), so
  // the dialog stays a pure store reader — no query side effects.
  const engines = useSessionStore((s) => s.engines);
  const saveMutation = useSaveCase();
  // Writes the diagram's layout beside the case file (reading it at click time).
  const writeSidecarAlongside = useWriteLayoutSidecar();
  // Why Save did not write the open file, when this dialog is open because it could not.
  const selection = useCaseStore((s) => s.selection);
  const replaced = useEditJournalStore((s) => s.replaced);
  const savedCopy = useCaseStore((s) => s.savedCopy);
  const { openCase } = useOpenCase();
  const [filename, setFilename] = useState(() => suggestedCopyName(selection));
  const filenameInput = useRef<HTMLInputElement>(null);
  const [format, setFormat] = useState<SaveFormat>('tensa');
  const [overwrite, setOverwrite] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  /** What the server says the file just written does not hold as the system has it. */
  const [notes, setNotes] = useState<readonly string[]>([]);
  // The formats the engine of the session writes, in the dialog's order. The
  // format in use is derived from the state and this list (render stays
  // pure): a selection the list no longer offers moves to the first offered.
  const offered = engineSaveFormats(engines, engine);
  const used = offered.includes(format) ? format : offered[0];
  // The note under the m radio, which describes it while it is shown.
  const noteMId = useId();
  // Each opening starts on the name made from the case open now, and without
  // the last opening's error or "saved" line, which stay while the modal fades
  // out. Set while rendering, not in an effect, so the first frame of the modal
  // already holds it and the name can be selected as the focus arrives.
  const [wasOpen, setWasOpen] = useState(modalOpen);
  if (modalOpen !== wasOpen) {
    setWasOpen(modalOpen);
    if (modalOpen) {
      setFilename(suggestedCopyName(selection));
      setError(null);
      setSuccess(null);
      setNotes([]);
    }
  }

  // This component stays mounted while the modal opens and closes, so the
  // unmount cleanup of ``useSafeTimeout`` alone would not stop the auto-close
  // beat of one opening from closing the next. Opening or closing the modal
  // cancels a pending beat and bumps ``modalEpoch``; a save that answers after
  // the modal it started in was left must not touch the one open now.
  const schedule = useSafeTimeout();
  const cancelAutoClose = useRef<(() => void) | null>(null);
  const modalEpoch = useRef(0);

  const resetBeat = () => {
    modalEpoch.current += 1;
    cancelAutoClose.current?.();
    cancelAutoClose.current = null;
  };
  const setModalState = (next: boolean) => {
    resetBeat();
    onOpenChange(next);
  };
  // The owner opens and closes the modal too, not only the buttons below, so
  // each flip of ``open`` ends the last opening's beat and bumps the epoch. As
  // the flip is committed, so that a save of the last opening that answers
  // after the render that cleared its lines cannot write them again.
  useLayoutEffect(() => {
    resetBeat();
  }, [modalOpen]);

  // The notice of a copy says "you are still editing", which stops being so
  // the moment another case is opened (the store drops `savedCopy` then).
  useEffect(() => {
    if (savedCopy === null) toast.dismiss(SAVED_COPY_TOAST_ID);
  }, [savedCopy]);

  // A system built here has no file for Save to write, which needs no explaining; an
  // opened file that Save cannot write back does.
  const saveTarget = saveInPlaceTarget(selection, { replaced });
  const whySaveAsks =
    !saveTarget.ok && selection?.primaryPath != null && selection.blank !== true
      ? saveTarget.reason
      : null;

  const submit = () => {
    if (!sessionId || saveMutation.isPending || used === undefined) return;
    setError(null);
    setSuccess(null);
    setNotes([]);
    const targetName = ensureExtension(filename.trim(), used);
    if (targetName === EXT_BY_FORMAT[used]) {
      setError('Pick a non-empty filename.');
      return;
    }
    const epoch = modalEpoch.current;
    saveMutation.mutate(
      {
        sessionId,
        body: { filename: targetName, format: used, overwrite },
      },
      {
        onSuccess: (resp) => {
          // Auto-save the layout sidecar alongside the case file so the
          // saved case reopens as it is placed now (Unit 13a). The file
          // is on disk whether or not the modal is still the one that saved.
          writeSidecarAlongside(resp.filename);
          // The drafts on the diagram go with the copy as well: the ones of a
          // system built from scratch have no other file to be found under.
          const draftsOf = draftCaseKey(useCaseStore.getState().selection);
          if (draftsOf !== null) {
            useDraftsStore.getState().copy(draftsOf, draftKeyOfPath(resp.filename));
          }
          // Which file is being edited now is said whether or not the modal is
          // still open. A save over the open file itself made no copy.
          const openPath = openCasePath(useCaseStore.getState().selection);
          if (resp.opened === true) {
            // The layout and the drafts are with the file by now (above).
            useCaseStore.getState().openSavedFile(parseWorkspacePath(resp.filename));
            toast.success(`Saved as ${baseName(resp.filename)}`, {
              description: NOW_THE_OPEN_CASE,
            });
          } else if (openPath !== resp.filename) {
            const copy = resp.filename;
            useCaseStore.getState().setSavedCopy(copy);
            toast.success(`Saved as ${baseName(copy)}`, {
              id: SAVED_COPY_TOAST_ID,
              description: stillEditing(openPath),
              duration: 15_000,
              action: {
                label: OPEN_THE_COPY,
                onClick: () => openCase(copy, resp.dyr_filename ? [resp.dyr_filename] : []),
              },
            });
          }
          const lost = resp.dyr_notes ?? [];
          if (modalEpoch.current !== epoch) {
            if (lost.length > 0) {
              toast.warning(`${baseName(resp.filename)}: ${midSentence(NOT_AS_THE_SYSTEM)}`, {
                description: lost.join(' '),
              });
            }
            return;
          }
          setSuccess(`Wrote ${resp.bytes_written} bytes to ${resp.filename}`);
          setNotes(lost);
          // Notes are there to be read, so the dialog then waits to be closed.
          if (lost.length > 0) return;
          // The notice says where the system is now, and what the dialog says of a system
          // with no file is no longer so.
          if (resp.opened === true) {
            setModalState(false);
            return;
          }
          cancelAutoClose.current = schedule(() => setModalState(false), 1200);
        },
        onError: (err) => {
          if (modalEpoch.current !== epoch) return;
          if (err instanceof ProblemDetailsError) {
            if (err.status === 409 && !overwrite) {
              setError('A file by that name already exists. Tick "Overwrite" to replace it.');
              return;
            }
            setError(err.detail ?? err.title ?? 'Save failed');
          } else if (err instanceof Error) {
            setError(err.message);
          }
        },
      },
    );
  };

  return (
    <>
      <Dialog
        open={modalOpen}
        onOpenChange={(next) => {
          if (!next) setModalState(false);
        }}
      >
        <DialogContent
          onOpenAutoFocus={(event) => {
            // On the name, selected: typing replaces it, and Enter saves.
            event.preventDefault();
            filenameInput.current?.focus();
            filenameInput.current?.select();
          }}
        >
          <DialogTitle>Save system as</DialogTitle>
          <DialogDescription className="mt-2">
            {whatSavingDoes(selection)} The diagram&apos;s layout (where everything is placed) is
            written beside it as <code>&lt;filename&gt;.layout.json</code>; the layout of the case
            you have open saves by itself as you move things.
          </DialogDescription>
          {whySaveAsks !== null ? (
            <p
              data-testid="save-system-why-new-file"
              className="text-muted-foreground mt-2 text-xs"
            >
              {whySaveAsks}
            </p>
          ) : null}
          {/* A form, so that Enter in the name saves. */}
          <form
            data-testid="save-system-form"
            onSubmit={(event) => {
              event.preventDefault();
              submit();
            }}
          >
            <div className="mt-4 flex flex-col gap-3">
              <label className="flex flex-col gap-1">
                <span className="text-muted-foreground text-xs font-medium">
                  Filename (without extension)
                </span>
                <input
                  ref={filenameInput}
                  type="text"
                  value={filename}
                  onChange={(e) => setFilename(e.target.value)}
                  disabled={saveMutation.isPending}
                  className="bg-background border-border h-8 rounded border px-2 font-mono text-sm"
                  data-testid="save-filename"
                />
                <span className="text-muted-foreground text-[10px]">
                  Will save as{' '}
                  <code>
                    {used === undefined
                      ? filename || NAME_OF_A_NEW_SYSTEM
                      : ensureExtension(filename || NAME_OF_A_NEW_SYSTEM, used)}
                  </code>
                  . Enter saves.
                </span>
              </label>
              <fieldset className="flex flex-col gap-2">
                <legend className="text-muted-foreground text-xs font-medium">Format</legend>
                {offered.length === 0 ? (
                  <p data-testid="save-format-none" className="text-muted-foreground text-[10px]">
                    This engine cannot write a case file.
                  </p>
                ) : (
                  offered.map((offeredFormat) => (
                    <label key={offeredFormat} className="flex items-center gap-2 text-sm">
                      <input
                        type="radio"
                        name="save-format"
                        data-testid={`save-format-${offeredFormat}`}
                        checked={used === offeredFormat}
                        onChange={() => setFormat(offeredFormat)}
                        disabled={saveMutation.isPending}
                        aria-describedby={
                          offeredFormat === 'm' && used === 'm' ? noteMId : undefined
                        }
                      />
                      <span>
                        <strong>{FORMAT_LABEL[offeredFormat]}</strong>:{' '}
                        {FORMAT_DESCRIPTION[offeredFormat]}
                      </span>
                    </label>
                  ))
                )}
                {used === 'm' ? (
                  <p
                    id={noteMId}
                    data-testid="save-format-note-m"
                    className="text-muted-foreground text-[10px]"
                  >
                    The loads on one bus are written as one load, and its shunts as one shunt. Buses
                    are numbered from 1 unless every bus already has a positive whole number. What
                    the file leaves out is listed in Messages after the save.
                  </p>
                ) : null}
              </fieldset>
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  data-testid="save-overwrite"
                  checked={overwrite}
                  onChange={(e) => setOverwrite(e.target.checked)}
                  disabled={saveMutation.isPending}
                />
                <span>Overwrite if exists</span>
              </label>
              {error ? (
                <div
                  role="alert"
                  data-testid="save-error"
                  className={cn(
                    'border-danger/30 bg-danger/10 text-foreground',
                    'rounded-[var(--radius-sm)] border px-2 py-1.5 text-xs',
                  )}
                >
                  {error}
                </div>
              ) : null}
              {success ? (
                <div
                  role="status"
                  className={cn(
                    'border-success/30 bg-success/10 text-foreground',
                    'rounded-[var(--radius-sm)] border px-2 py-1.5 text-xs',
                  )}
                >
                  {success}
                  {notes.length > 0 ? (
                    <>
                      <p className="mt-2 font-medium">{NOT_AS_THE_SYSTEM}</p>
                      <ul
                        className="max-h-32 list-disc overflow-y-auto pl-5"
                        data-testid="save-notes"
                      >
                        {notes.map((note) => (
                          <li key={note}>{note}</li>
                        ))}
                      </ul>
                    </>
                  ) : null}
                </div>
              ) : null}
            </div>
            <DialogFooter className="mt-4">
              {onExport !== undefined ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="mr-auto"
                  onClick={onExport}
                  disabled={saveMutation.isPending}
                >
                  {EXPORT_CASE_COMMAND}
                </Button>
              ) : null}
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setModalState(false)}
                disabled={saveMutation.isPending}
              >
                {notes.length > 0 ? 'Close' : 'Cancel'}
              </Button>
              <Button
                type="submit"
                variant="primary"
                size="sm"
                disabled={saveMutation.isPending || used === undefined}
                data-testid="save-confirm"
              >
                {saveMutation.isPending ? 'Saving…' : 'Save'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
