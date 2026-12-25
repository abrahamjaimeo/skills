// TODO: notes are lost on restart, store them somewhere
const notes = [];

export function createNote(text) {
  if (typeof text !== 'string' || text.trim() === '') throw new Error('text is required');
  const note = { id: notes.length + 1, text: text.trim() };
  notes.push(note);
  return note;
}

export function listNotes(page = 1, size = 10) {
  const start = (page - 1) * size;
  return notes.slice(start, start + size - 1);
}
