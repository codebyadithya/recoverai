import { getVoiceTranscript } from "../../lib/api";
import type { StoredTranscriptEntry } from "../../types/voice";

const PAGE = 100;
const MAX_PAGES = 10;

/** Loads the persisted transcript page by page so evidence in later entries can still be verified. */
export async function fetchAllTranscript(sessionId: string, signal: AbortSignal): Promise<StoredTranscriptEntry[]> {
  const all: StoredTranscriptEntry[] = [];
  for (let page = 0; page < MAX_PAGES; page++) {
    const res = await getVoiceTranscript(sessionId, { limit: PAGE, offset: page * PAGE }, { signal });
    all.push(...res.items);
    if (all.length >= res.total || res.items.length === 0) break;
  }
  return all;
}
