import test from 'node:test';
import assert from 'node:assert/strict';
import { createNote } from '../src/notes.js';

test('creates a note with an id', () => {
  assert.deepEqual(createNote(' hello '), { id: 1, text: 'hello' });
});
