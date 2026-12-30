/** `controllers`: what a dynamic model is, by the ANDES group the server sends of it. */
import { describe, expect, it } from 'vitest';
import { deviceLabel, subKindForControllerClass } from '@/lib/controllers';

describe('subKindForControllerClass', () => {
  it('goes by the group, whatever the class is called', () => {
    expect(subKindForControllerClass('NEWEXC', 'Exciter')).toBe('exciter');
    expect(subKindForControllerClass('NEWGOV', 'TurbineGov')).toBe('governor');
    expect(subKindForControllerClass('Motor5', 'Motor')).toBe('other');
  });

  it('knows the usual classes with no group', () => {
    expect(subKindForControllerClass('IEEEX1')).toBe('exciter');
    expect(subKindForControllerClass('NEWEXC')).toBe('other');
  });
});

describe('deviceLabel', () => {
  it('names a device of a group without a sub-kind of its own by the group', () => {
    expect(deviceLabel('other', 'Motor')).toBe('Motor');
    expect(deviceLabel('other', 'DCTopology')).toBe('DC node');
    expect(deviceLabel('exciter', 'Exciter')).toBe('Exciter');
  });
});
