# Estado y uso

25-12-2026. Bridge compila el código oficial de Strata para `gfx1201;gfx1031`, con tres parches propios (`patches/README.md`), y lo sirve con las dos tarjetas.
**Hoy no lo usa ningún perfil de este equipo.** NemoChonk pasó el 25-12-2026 a IQ3_S con el motor oficial en la 9070 sola ([NCX-2026-12-25.md](NCX-2026-12-25.md)); los pesos MXFP4 y las compilaciones locales se borraron.
Lo que sigue describe el motor de dos tarjetas para quien tenga archivos MXFP4. `extensions/ncx-peer` lleva la segunda tarjeta al motor nuevo: funciona, pero no compensa.

## Uso
Lo normal es el icono **Strata** (iniciar) y **Actualizar Strata** (`~/Strata-Launcher/docs/GUIA.md`). A mano, desde esta carpeta:

| Orden | Qué hace |
|---|---|
| `python3 shb.py status` | versiones compiladas, activa y anterior |
| `python3 shb.py check` | ¿arranca la activa?, ¿hay versión oficial nueva? |
| `python3 shb.py update [vX.Y.Z]` | baja el código, compila, valida y activa; si algo falla, la activa no cambia. Si se interrumpe, continúa |
| `python3 shb.py rollback` | vuelve a la anterior |
| `python3 shb.py run` | arranca la activa en `http://127.0.0.1:8095/v1`; Ctrl+C la cierra |
| `python3 shb.py build v0.2.42 --no-patches` | compila la versión tal como se publicó |

Cada arranque deja su registro y sus eventos en `state/logs/` (se guardan 15); `state/engine.log` apunta al último.
`curl -s http://127.0.0.1:8095/status` responde aunque el modelo esté ocupado.

Si un parche no encaja en una versión nueva, `update` se detiene y la activa sigue igual.
`update` no compila si la versión oficial no toca los archivos de NemoChonk. Si los toca exige tres pruebas con los ajustes
actuales: calidad (43 preguntas), contexto completo y 10 minutos de uso continuo; en total, cerca de una hora.

## NemoChonk MXFP4, 262.144 tokens

| | |
|---|---:|
| Generación en uso continuo | 57–61 tok/s |
| Primer texto, en una charla ya abierta | 0,2–0,5 s |
| Lectura | ~690 tok/s |
| Carga | ~200 s |
| RAM disponible mínima | 13,7 GiB |
| Calidad | 34/43, sin fallos nuevos frente a la referencia |
| Contexto de 184K tokens | 8/8, ~270 s cada pregunta |
| 10 min de uso continuo | 85 peticiones, 0 errores, 0 fotogramas tardíos, 0 a swap |

Límites del motor: no admite JSON estricto (`response_format`, 3 de los fallos) y no tiene página web. Guarda en RAM las
conversaciones que dejas a medias (hasta 2 GiB) y vuelve a ellas en ~0,2 s; se pierden al detenerlo. Detalle: [INFORME-2026-12-25.md](INFORME-2026-12-25.md).

## Añadir un modelo
Otra entrada en `families` de `dual.json`: programa, carpeta de CMake, archivos de código que lo componen, opciones que
necesita, plantilla de `~/Strata-Launcher/configs`, puerto y límites. Cada una lleva su propia versión activa y anterior.

- **Swift Qwen4 y Muse** se quedan en motores oficiales de una tarjeta: en pareja, Swift no genera más rápido y lee a la mitad; Muse cabe entero en la 9070.

## Memoria y fluidez
La caché de archivos deja la RAM libre en trozos y el kernel manda el escritorio a swap aunque sobren 15 GiB. Por eso, al cargar,
se vacía esa caché sin usar swap, el motor va en su propio ámbito (`MemoryHigh`, sin swap) y con páginas pequeñas.
Si aun así el motor llega a su límite (46 GiB), se le amplía de 1 en 1 GiB mientras sobre RAM: en el límite y sin swap no falla,
se queda casi parado, que es lo que pasó el 25-12-2026 ([INFORME-2026-12-25.md](INFORME-2026-12-25.md)).
El vigilante cierra el motor en las pruebas si quedan menos de 10 GiB o se envían más de 256 MiB a swap.

El ROCm 7.10 del paquete oficial falla al arrancar en ~0,6 % de los casos: se reintenta una vez y queda en `state/start-crashes.log`.

## Flash Next (retirado el 24-12-2026)
Fue el primer modelo de Bridge: 78,6 tok/s frente a 61,8 en la 9070 sola y 10 GiB menos de RAM. Medidas en [AUDITORIA.md](AUDITORIA.md).
