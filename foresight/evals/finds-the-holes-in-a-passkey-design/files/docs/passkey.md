# Passkeys

We replace passwords with passkeys. About 2,000 users, web app, two app servers behind a load balancer.

1. On launch day we delete all password hashes. At the next visit each user is asked to create a passkey.
2. `users` gets two new columns: `credential_id` and `public_key`.
3. The server creates a random challenge, keeps it in a `Map` in memory for five minutes, and checks it when the browser answers.
4. We use the SimpleWebAuthn library and verify origin, challenge and signature on the server.
5. Someone who loses their device clicks "I lost my device" and gets a sign-in link by email.
6. Sessions stay as they are today.
