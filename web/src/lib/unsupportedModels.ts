/**
 * The refusal of a case whose dynamic models an engine cannot simulate.
 *
 * The server's sentence is written for a client of the API: it names the request field
 * that leaves the models out. The records come beside it as `unsupported`, so the page
 * can say the same in its own words, with its own way on.
 */

/**
 * What `engine` cannot simulate of the case, in sentences without the last full stop, or
 * null for a problem that is another one. `problem` is a problem document as the server
 * sent it. A model the engine has no equations for is named with the buses it is at. A
 * record with a `why` is of a unit that has a model and lacks another beside it, and the
 * `why` is the sentence on that unit.
 */
export function unsupportedModels(problem: unknown, engine: string): string | null {
  if (problem === null || typeof problem !== 'object') return null;
  const records = (problem as Record<string, unknown>).unsupported;
  if (!Array.isArray(records)) return null;
  const buses = new Map<string, string[]>();
  const units = new Set<string>();
  for (const record of records as unknown[]) {
    if (record === null || typeof record !== 'object') continue;
    const { model, bus, why } = record as Record<string, unknown>;
    if (typeof model !== 'string') continue;
    if (typeof why === 'string') {
      units.add(why);
      continue;
    }
    const at = buses.get(model) ?? [];
    if (typeof bus === 'string' && !at.includes(bus)) at.push(bus);
    buses.set(model, at);
  }
  const lacking = [...buses]
    .map(([model, at]) =>
      at.length === 0 ? model : `${model} at bus${at.length === 1 ? '' : 'es'} ${at.join(', ')}`,
    )
    .join('; ');
  const said = [
    ...(lacking === ''
      ? []
      : [`${engine} does not have these dynamic models of the case: ${lacking}`]),
    ...units,
  ];
  return said.length === 0 ? null : said.join('. ');
}
