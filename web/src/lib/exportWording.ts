/**
 * What writing the open case to a file of some format is called, in the menus, the command
 * palette, the Save system dialog and the dialog itself. The formats are TENSA's own
 * workbook and those other programs read, so the name says the case and not whom it is for.
 */
export const EXPORT_CASE = 'Export the case';

/** The name where it opens the dialog. */
export const EXPORT_CASE_COMMAND = `${EXPORT_CASE}…`;

/** What it does, in a line. */
export const EXPORT_CASE_WHAT =
  "Writes the case as it is now into the workspace, as TENSA's own workbook or in a format other programs read, and lists what the format leaves out.";
