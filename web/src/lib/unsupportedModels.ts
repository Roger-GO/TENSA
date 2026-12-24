/**
 * The refusal of a case whose dynamic models an engine does not have.
 *
 * The server's sentence is written for a client of the API: it names the request field
 * that leaves the models out. The records come beside it as `unsupported`, so the page
 * can say the same in its own words, with its own way on.
 */

/**
 * The models `problem` names, by model with the buses they are at, or null for a problem
 * that is another one. `problem` is a problem document as the server sent it.
 */
export function unsupportedModels(problem: unknown): string | null {
  if (problem === null || typeof problem !== 'object') return null;
  const records = (problem as Record<string, unknown>).unsupported;
  if (!Array.isArray(records)) return null;
  const buses = new Map<string, string[]>();
  for (const record of records as unknown[]) {
    if (record === null || typeof record !== 'object') continue;
    const { model, bus } = record as Record<string, unknown>;
    if (typeof model !== 'string') continue;
    const at = buses.get(model) ?? [];
    if (typeof bus === 'string' && !at.includes(bus)) at.push(bus);
    buses.set(model, at);
  }
  if (buses.size === 0) return null;
  return [...buses]
    .map(([model, at]) =>
      at.length === 0 ? model : `${model} at bus${at.length === 1 ? '' : 'es'} ${at.join(', ')}`,
    )
    .join('; ');
}
