/** In-memory note store. */
const notes = [];

/** Add a note and return it. Throws on empty text. */
export function createNote(text) {
  if (typeof text !== 'string' || text.trim() === '') throw new Error('text is required');
  const note = { id: notes.length + 1, text: text.trim() };
  notes.push(note);
  return note;
}

/** Return one page of notes. Pages start at 1. */
export function listNotes(page = 1, size = 10) {
  const start = (page - 1) * size;
  return notes.slice(start, start + size - 1);
}

/** Remove every note. Used by tests. */
export function resetNotes() {
  notes.length = 0;
}
