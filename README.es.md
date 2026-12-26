# Strata-Hetero-Bridge

*[English](README.md)*

Ejecuta un modelo grande en **dos tarjetas AMD distintas** con los motores de [Strata](https://github.com/Niko1221/Strata), el proyecto de Niko1221.
Bridge es una capa pequeña: compila el código oficial para las dos familias de GPU en un solo programa, aplica unos pocos parches,
prueba el resultado y solo entonces lo activa. **No** es una distribución oficial de Strata y no incluye motores ni pesos de modelos.

> **Experimental.** Desarrollado y medido en un único PC: RX 9070 XT (gfx1201) + RX 6750 XT (gfx1031), Ryzen 9 7950X, 62 GB de RAM, Linux.
> Otras combinaciones están sin probar. Todavía no hay versión estable.

> **¿Te hace falta?** Para NemoChonk, en ese PC, no: el motor oficial de Strata para una tarjeta (NCX, v0.2.44) con archivos GSQ-RCO IQ3_S saca la misma nota
> que MXFP4 en dos tarjetas, genera 1,7–2,1 veces más rápido y lee 3–4 veces más rápido. Ese PC lo usa desde el 25-12-2026: [comparación](docs/NCX-2026-12-25.md).
> Bridge sigue sirviendo para archivos MXFP4, para modelos que solo caben en dos tarjetas desiguales y por sus pruebas, que valen para cualquier motor.

## Cómo funciona
- **RX 9070 XT:** atención, capas densas, KV, borrador y los expertos más usados.
- **RX 6750 XT:** más expertos, calculados donde están guardados; por el bus PCIe solo pasan activaciones.
- **CPU y RAM:** el resto de expertos y las conversaciones que dejas a medias.

## Requisitos
Linux, ROCm con `hipcc` para tus tarjetas (`/opt/rocm`), CMake, Ninja, Python 3.11+, systemd (para el límite de memoria), un paquete oficial
de Strata para la primera tarjeta (se reutilizan sus bibliotecas ROCm) y los archivos del modelo.

## Instalación
```bash
git clone https://github.com/PJGV333/Strata-Hetero-Bridge && cd Strata-Hetero-Bridge
cp examples/local.json local.json      # dónde están tus modelos y los motores oficiales; Git ignora este archivo
python3 shb.py update                  # descarga Strata, compila, prueba (cerca de una hora) y activa
python3 shb.py run                     # API compatible con OpenAI en http://127.0.0.1:8095/v1
```
`dual.json` tiene los ajustes comunes y `local.json` los sustituye. `examples/nemochonk-mxfp4.json` es el perfil de arranque.

| Orden | |
|---|---|
| `shb.py status`, `check` | qué hay compilado, qué está activo y si hay versión oficial nueva |
| `shb.py update [vX.Y.Z]` | compila, prueba y activa. Continúa si se interrumpe y no hace nada si la versión no toca este motor |
| `shb.py rollback` | vuelve a la compilación anterior |
| `shb.py build ETIQUETA --no-patches` | el código oficial tal como se publicó |

## Compatibilidad, resultados y límites
Las tablas de compatibilidad y las medidas están en el [README en inglés](README.md#compatibility); el detalle, en
[docs/INFORME-2026-12-25.md](docs/INFORME-2026-12-25.md) y [docs/ESTADO.md](docs/ESTADO.md).

## Licencia y créditos
Bridge es **GPL-3.0-or-later** (`LICENSE`). Los parches de `patches/nemochonk/` modifican código de Strata y conservan su licencia **MIT**
(`patches/LICENSE`). El motor es obra de Niko1221 y los colaboradores de Strata. Los pesos tienen sus propias licencias y no se distribuyen aquí.
