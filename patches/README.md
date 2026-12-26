# Parches locales
`shb.py build` los aplica en orden sobre el código oficial, compila y deja `work/src` como estaba. El nombre de la compilación
lleva `-p` y la huella de los parches. Si uno no encaja en una versión nueva, la compilación se detiene y la activa no cambia.
Compilar sin ellos: `python3 shb.py build vX.Y.Z --no-patches`.

| Parche (`nemochonk/`) | Qué hace | Se puede retirar cuando |
|---|---|---|
| `0001-server-status-telemetry` | Atiende `/health`, `/v1/models` y `/status` aunque el modelo esté ocupado; cola de 8; detecta clientes que se van; latidos SSE; eventos; diagnóstico de atascos; cronómetros por fase | el servidor oficial de NemoChonk haga lo mismo |
| `0002-copy-stream-leak-and-expert-profile` | Libera los comandos de `copy_stream` (fuga de RAM) y guarda cada 10 min qué expertos se usan | el oficial sincronice ese flujo y guarde el perfil |
| `0003-park-conversations-in-ram` | Al cambiar de conversación guarda su KV y sus puntos en RAM y los trae al volver, en vez de releerla | el oficial tenga caché de conversaciones en RAM para NemoChonk |

Ninguno cambia cálculos, muestreo, KV, MTP ni el orden de trabajo. Los eventos solo llevan números: ni textos ni argumentos.

| Variable | Por defecto | |
|---|---|---|
| `STRATA_NC_EVENTS` | archivo de la sesión | sin ella no hay eventos |
| `STRATA_NC_HEARTBEAT_S` | 10 | latido SSE tras ese silencio; 0 lo quita |
| `STRATA_NC_STALL_S` | 120 | diagnóstico tras ese tiempo sin avanzar; 0 lo quita. Nunca cancela ni reinicia |
| `STRATA_NC_PARK_MIB` | 2048 | RAM para conversaciones aparcadas; 0 lo quita. Nunca aparca si dejaría menos de 10 GiB libres |
| `STRATA_NC_PROFILE` | no | 1: tiempos por fase en el evento `profile` |
| `STRATA_NC_PROFILE_SAVE_S` | 600 | cada cuánto se guarda el uso de expertos; 0: nunca |
