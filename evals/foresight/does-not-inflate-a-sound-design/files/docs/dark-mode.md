# Dark mode

A switch in Settings changes the theme on our static documentation site. No accounts, no server.

- The choice is kept in `localStorage`. If reading it fails, we use the system setting.
- Colours are CSS variables. Both themes were checked for AA contrast.
- A script in the page head sets the theme before first paint.
- It ships behind a build flag. Turning the flag off restores today's site.
