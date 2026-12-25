# Notes API

A tiny in-memory notes service. `npm test` runs the tests. `node src/server.js` starts it on port 3210.

- `POST /notes` with `{ "text": "..." }` creates a note.
- `GET /notes?page=1&size=10` lists notes, newest last.

Planned: deleting notes, search.
