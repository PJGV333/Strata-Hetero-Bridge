# Strata-Hetero-Bridge: auditoría de viabilidad

> Documento histórico: estudia Flash Next, retirado el 24-12-2026. Lo vigente está en [ESTADO.md](ESTADO.md). Sus datos en bruto no se publican.

23-12-2026. Código oficial v0.2.41 (`b931c306`), paquetes oficiales 0.1.91, Control 0.1.92.
**Actualizado el 24-12-2026:** la lectura del prompt, la calidad y la estabilidad se midieron después. Lo vigente está en [ESTADO.md](ESTADO.md); las secciones corregidas llevan la marca *(corregido)*.
Marcas: **[M]** medido aquí, **[C]** leído en el código, **[I]** inferencia.

## Conclusión

- Dos binarios oficiales intactos **no pueden** repartirse una misma inferencia. Solo pueden pasarse una sesión completa.
- El **código** oficial intacto sí puede, compilado una vez para `gfx1201;gfx1031`. No hace falta fork ni parche.
- Modo recomendado: 9070 XT principal y 6750 XT como ayudante de expertos, sin intercambio adaptativo.
- Frente a la 9070 sola oficial con el mismo margen: generación +28 %, unos 10 GiB menos de RAM fijada, **pero lectura del prompt más lenta**: 40 % en esta primera medida, 25–30 % con las bibliotecas oficiales *(corregido)*.
- El "puente" queda en un compilador/validador y un perfil, no en un proceso que mueva tensores.

## Resultados

Flash Next IQ3_S, contexto 262144, temperatura 0, 256 tokens, `STRATA_POOL_SPIN_US=0`, `STRATA_RESIDENT_HEADROOM_GIB=14`, `--adapt-swaps 0`.
Un arranque por configuración y tres rondas de cinco prompts; medias de las rondas 2 y 3 (en caliente). [M]

| | 9070 oficial | 9070, binario conjunto | 9070 + 6750 ayudante |
|---|---:|---:|---:|
| Generación, tok/s (rango) | 61,8 (58,6–66,3) | 53,3 (49,5–57,5) | **79,2 (78,2–82,4)** |
| Lectura 8K, tok/s | **2360** | 1667 | 1428 |
| Lectura 16K, tok/s | **2559** | 1816 | 1455 |
| TTFT 8K / 16K, s | **3,4 / 6,3** | 4,8 / 8,8 | 5,6 / 11,0 |
| Expertos en RAM, GiB | 39,8 | 39,6 | **29,7** |
| Mínimo de RAM disponible, GiB | 13,1 | 13,7 | **23,0** |
| Enviado a swap por el sistema, MiB | 202 | 13 | **0** |
| VRAM 9070 / 6750, GiB | 15,5 / 0 | 15,4 / 0 | 15,4 / 11,6 |

**Punto de equilibrio**, si el prompt se lee entero: la pareja termina antes a partir de unos 620 tokens de respuesta (8K) o 1330 (16K).
En un chat que reutiliza el prefijo solo se leen los tokens nuevos y la penalización debería ser menor [I].

Pasadas únicas, solo orientativas [M]:

| Configuración | Generación, tok/s | Nota |
|---|---:|---|
| 9070 oficial, sin margen ni ajustes suaves | 64–70 | deja 8,2 GiB disponibles |
| 6750 oficial sola | 28–33 | cortada por el vigilante (269 MiB a swap); faltan dos prompts |
| Reparto de capas | 54–59 en caliente | sin ajustes suaves; no pudo fijar la RAM |
| Ayudante con intercambio y `--remote-expert-opt` | 25–53 | relee expertos del SATA |
| Ayudante con intercambio, sin esa opción | 47–52 | |

Hetero-Lab (histórico, prompts de 8K, otro motor y ajustes): 74–98 tok/s repartiendo capas. **No es comparable directamente**; no se ha demostrado que esta opción lo supere.

## Las ocho preguntas

### 1. ¿Con los dos binarios oficiales intactos?
No, para cooperar en una inferencia.
- Cada paquete contiene una familia y el motor rechaza una GPU no compilada (`device.cu`, `arch_problem`) [C].
- El protocolo de `--serve` solo tiene GEN, BGEN, BSTOP, BYIELD, BCO, VRAM, STOP, QUIT, SAVE y RESTORE (`generate.cpp` ~26993). Ninguno expone activaciones por capa ni expertos [C].
- Sí funciona pasar la sesión: 8023 tokens, 309 MB, guardados en 0,44 s por la 9070 y restaurados en 3,45 s por la 6750 [M]. La huella no incluye la arquitectura (`conversation_file.cpp:897`) [C]. Las GPU trabajan por turnos y la generación cae a 28 tok/s.
- Editar solo el manifiesto de arquitecturas no añade kernels: sería compatibilidad falsa.

### 2. Interfaces existentes y ausentes
- Existen: `--layer-split`, `--expert-cache-device1`, `--remote-expert-opt`, `STRATA_PREFILL_HELPER_SOURCE`, SAVE/RESTORE, arena compartida, `exe` explícito en el perfil y `strata components add-build`.
- Faltan: transporte de activaciones o expertos entre procesos y un paquete oficial con ambas familias. El issue #6912 pidió ese paquete y se cerró como *not planned*.
- #5298 (etapas por RPC) sigue abierto; su fork suma unas 13.400 líneas y solo CUDA. #9308 (abierto) propone réplicas completas por familia: atiende conversaciones distintas, no una inferencia.

### 3. ¿Aprovechar el layer split entre procesos?
No sin tocar el motor: el traspaso usa punteros del mismo proceso (`generate.cpp:17640-17760`). Con el binario conjunto funciona tal cual, pero rindió peor que el ayudante.

### 4. Reutilizable
- split-serve: SAVE/RESTORE, como plan B.
- Hetero-Lab: su idea del ayudante y sus ajustes suaves, ya disponibles como opciones oficiales. **Ningún parche**: 0003 y 0004 ya no aplican sobre v0.2.41.

### 5. Coste de comunicación por token
- Ayudante: vuelven ~0,6 MiB por token (150–164 MiB por 256 tokens) [M]. La ida se estima en ~0,8 MiB por token [I].
- La espera al ayudante es de ~1,1 s por 256 tokens, unos 4,3 ms por token, incluido su cálculo [M].
- Reparto de capas: 51 KB por fila, 205–256 KB por ventana [C]; mover 256 KB cuesta decenas de µs [M]. Su problema no es el transporte.
- *(corregido)* Atribuí la lectura lenta al enlace x4. La causa principal eran las bibliotecas BLAS de mi compilación: con las del paquete oficial, 8K sube de 1428 a 1768 tok/s y 16K de 1455 a 1808 [M]. El enlace explica solo parte del resto.
- Dato original: se traen 11,5 GiB de expertos desde la 6750 por cada 8K (23 GiB por 16K) [M]. A los 6,5 GB/s de su enlace x4 son ~1,9 s, estimados [I].
- Memoria fijada iguala o supera a P2P y HIP IPC en este equipo (`transport-2026-12-23.txt`).

### 6. Integración con la AppImage
AppImage, Control, API y paquetes oficiales quedan intactos. Dos perfiles:
- **Una GPU:** `component:strata-engine`, motor oficial, sin sobrecoste.
- **Dos GPU:** `exe` con la ruta del binario conjunto y `HIP_VISIBLE_DEVICES=0,1` en `env`.

Mejor que `add-build`, que fija el motor para todos los perfiles de esa carpeta. **Sin probar en la interfaz.** El selector gráfico de dos GPU activa el reparto de capas, no el ayudante; ese modo se elegiría por perfil.

### 7. Mantenimiento por actualización
- Bajar la etiqueta oficial y compilar: ~6 min aquí. Sin conflictos de parches, porque no hay parches.
- Comprobar versión, las dos GPU, las opciones usadas y una prueba corta. Si algo falla, conservar el binario conjunto anterior o usar la 9070 oficial.
- Riesgos: que Strata cambie esas opciones, que ROCm del sistema deje de compilar una familia, o que perfil y Control pidan funciones que el binario anterior no tenga.
- Ritmo observado: 14 versiones en ~15 días. Conviene actualizar el binario solo cuando interese.

### 8. Arquitectura más sencilla
Un script que compila la etiqueta oficial, la valida y escribe un perfil en `~/Strata-Hetero-Bridge`. Sin router, servidor ni IPC propios.

## Alternativas

| | Veredicto |
|---|---|
| A. Router externo | No: motores independientes, no cooperan en una inferencia |
| B. IPC/P2P | El transporte funciona, pero el motor no tiene dónde conectarlo |
| C. Bloques de capas | Funciona con el binario conjunto; más lento que D |
| **D. Ayudante de expertos** | **Recomendada** |
| E. Lectura/generación separadas | Funciona con binarios oficiales; generación a 28 tok/s |
| F. Extensión nativa | Costura natural: `RemoteExperts::begin/finish` (`remote_experts.hpp:38,45`). Solo si se exigen dos procesos; mantenimiento alto |

## Límites

- *(corregido)* Calidad, herramientas, visión, 254K tokens y 30 minutos de uso ya están validados: ver ESTADO.md.
- Las salidas divergen entre configuraciones. También entre rondas de una misma configuración en algunos prompts, incluida la 9070 oficial. En los demás, las tres rondas dieron los mismos 256 tokens.
- Tres rondas dentro de un arranque, no tres arranques. No se midieron tráfico PCIe total, CPU ni RSS del proceso (el arnés falla al leer RSS).
- El binario conjunto (0.1.93, ROCm 10.2) rinde un 14 % menos que el paquete oficial (0.1.91, ROCm 7.10) con la 9070 sola. *(corregido)* En la pareja, usar las bibliotecas oficiales recupera buena parte; con la 9070 sola no se repitió.
- `--adapt-swaps 0` se probó con temas parecidos; podría perder ventaja si cambia mucho el tipo de tarea.
- Sin probar en esta auditoría: los demás modelos.
- Un aviso `amdgpu: failed to pin userptr` durante el reparto de capas, sin fallo visible.
