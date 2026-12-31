import { describe, expect, it } from 'vitest';
import { ProblemDetailsError } from '@/api/client';
import { describeError } from '@/lib/describeError';

function problem(fields: { detail?: string | null; title?: string; status?: number }) {
  return new ProblemDetailsError(
    {
      type: 'about:blank',
      title: fields.title ?? '',
      status: fields.status ?? 409,
      detail: fields.detail ?? null,
      instance: null,
    },
    null,
    '/api/x',
  );
}

describe('describeError', () => {
  it("gives the server's detail, then its title, then the status", () => {
    expect(describeError(problem({ detail: 'the file is open', title: 'Conflict' }))).toBe(
      'the file is open',
    );
    expect(describeError(problem({ title: 'Conflict' }))).toBe('Conflict');
  });

  it('tells of the models an engine lacks without the field of the request', () => {
    const refusal = new ProblemDetailsError(
      {
        type: 'about:blank',
        title: 'Unprocessable',
        status: 422,
        detail: 'Load it with on_unsupported "drop" to leave them out.',
        instance: null,
      },
      { unsupported: [{ model: 'EXDC2', bus: '1', id: '1' }] },
      '/api/x',
    );
    expect(describeError(refusal)).toContain('EXDC2 at bus 1');
    expect(describeError(refusal)).not.toContain('on_unsupported');
  });

  it('says what a unit lacks beside its models in the words of the server', () => {
    const why = 'Harbour wind has a converter (REGCA1) and no plant control; Sienna needs REPCA1';
    const refusal = new ProblemDetailsError(
      { type: 'about:blank', title: 'x', status: 422, detail: 'on_unsupported', instance: null },
      {
        unsupported: [
          { model: 'REGCA1', bus: '5', id: '1', why },
          { model: 'REECB1', bus: '5', id: '1', why },
          { model: 'EXDC2', bus: '1', id: '1' },
        ],
      },
      '/api/x',
    );
    expect(describeError(refusal)).toBe(
      'The engine does not have these dynamic models of the case: EXDC2 at bus 1. ' +
        `${why}. Leave them out in the Analysis tab, or choose another engine.`,
    );
  });

  it("gives an error's message, and anything else as text", () => {
    expect(describeError(new Error('network down'))).toBe('network down');
    expect(describeError('refused')).toBe('refused');
  });
});
