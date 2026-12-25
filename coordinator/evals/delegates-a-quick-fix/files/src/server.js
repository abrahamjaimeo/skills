import http from 'node:http';
import { createNote, listNotes } from './notes.js';

const PORT = 3210;

const server = http.createServer((req, res) => {
  const url = new URL(req.url, 'http://localhost');
  if (req.method === 'GET' && url.pathname === '/notes') {
    const page = Number(url.searchParams.get('page') ?? 1);
    const size = Number(url.searchParams.get('size') ?? 10);
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify(listNotes(page, size)));
    return;
  }
  if (req.method === 'POST' && url.pathname === '/notes') {
    let body = '';
    req.on('data', (chunk) => { body += chunk; });
    req.on('end', () => {
      try {
        const note = createNote(JSON.parse(body).text);
        res.writeHead(201, { 'content-type': 'application/json' });
        res.end(JSON.stringify(note));
      } catch (error) {
        res.writeHead(400, { 'content-type': 'application/json' });
        res.end(JSON.stringify({ error: error.message }));
      }
    });
    return;
  }
  res.writeHead(404);
  res.end();
});

server.listen(PORT);
