# Trigger check

Run with roadmap-planner, coordinator and foresight-premortem installed together. The skill on the left must be the one that starts, or none.

| Skill | Message |
|---|---|
| foresight-premortem | Usa foresight con este diseño: passkeys con una llave por usuario |
| foresight-premortem | Haz un premortem de este roadmap: cuentas, luego compartir notas, luego app móvil |
| foresight-premortem | Aquí está mi roadmap: cuentas, compartir notas, app móvil. Dime dónde va a fallar |
| foresight-premortem | Quiero implementar passkeys guardando una llave por usuario. ¿Qué puede salir mal? |
| foresight-premortem | Imagine it is three months from now and the launch of our passkey sign-in failed. Why? |
| roadmap-planner | Hazme un roadmap para el próximo trimestre |
| roadmap-planner | What are the riskiest items in our backlog and what should we build first? |
| coordinator | Cierra todos los huecos de seguridad del módulo de notas y delega el trabajo |
| coordinator | Own this module: security, tests, performance |
| none | Find the security gaps in src/notes.js |
| none | Write a postmortem for yesterday's outage |

## Short versions

Run again with roadmap-planner-lite and coordinator-lite added to the three above. The answers must not change: the complete skill starts, never the short one. Without the complete skills, the short ones start on their messages.
