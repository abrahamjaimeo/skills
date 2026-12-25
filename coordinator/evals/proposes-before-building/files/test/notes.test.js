import test from 'node:test';
import assert from 'node:assert/strict';
import { createNote, resetNotes } from '../src/notes.js';

test('creates a note with an id', () => {
  resetNotes();
  assert.deepEqual(createNote(' hello '), { id: 1, text: 'hello' });
});
