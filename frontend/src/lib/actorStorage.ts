import type { Actor } from '../api/client';

/** sessionStorage key of the selected actor (spec 11: not a secret). */
export const ACTOR_STORAGE_KEY = 'settlement.actor';

export function loadStoredActor(): Actor | null {
  try {
    const raw = sessionStorage.getItem(ACTOR_STORAGE_KEY);
    if (raw === null) return null;
    const value: unknown = JSON.parse(raw);
    if (typeof value !== 'object' || value === null) return null;
    const { type, id } = value as Record<string, unknown>;
    if (
      (type === 'MANAGER' || type === 'DEALER') &&
      typeof id === 'number' &&
      Number.isInteger(id)
    ) {
      return { type, id };
    }
    return null;
  } catch {
    return null;
  }
}

export function storeActor(actor: Actor | null): void {
  try {
    if (actor === null) sessionStorage.removeItem(ACTOR_STORAGE_KEY);
    else
      sessionStorage.setItem(ACTOR_STORAGE_KEY, JSON.stringify({ type: actor.type, id: actor.id }));
  } catch {
    // Storage unavailable (e.g. privacy mode): selection simply is not persisted.
  }
}
