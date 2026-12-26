# Reglas para agentes
Bridge compila el código oficial para gfx1201 + gfx1031, más los pocos parches de `patches/` (autorizados el 25-12-2026), y lo
valida. Un parche nuevo se propone antes, va en un archivo aparte, se mide contra el motor sin él y se explica en `patches/README.md`.
No edites `work/src` a mano ni dejes cambios ahí.

- Hoy sirve un solo modelo: NemoChonk. Flash Next se retiró el 24-12-2026: no lo compiles ni lo valides. Un modelo futuro es otra entrada de `families` en `dual.json`.
- Todo pasa por `shb.py` (`check`, `build`, `validate`, `soak`, `update`, `rollback`, con `--family`). Los ajustes están en `dual.json`.
- Una compilación solo se activa con `promote`, que exige las tres pruebas con los ajustes actuales. No relajes `min_available_gib` ni `max_swapout_mib`.
- `engines/` conserva la actual y una anterior por familia. `work/` y `state/` son desechables: no guardes ahí nada único.
- No uses binarios de Hetero-Lab ni lo modifiques; es un archivo histórico.
- Sin copias con fecha ni worktrees: la recuperación es Git. Limpia lo que genere tu tarea (`strata.py clean` en `~/Strata-Launcher`).
- Documenta en `docs/ESTADO.md` solo resultados vigentes; el detalle antiguo está en el historial de Git.
- Público: https://github.com/PJGV333/Strata-Hetero-Bridge. Nunca rutas personales, registros de uso, pesos, binarios ni `local.json`; pasa `python3 -m unittest discover -s tests` antes de subir. Sin force push. La rama `historia-local` no se sube.
- Cada parche tiene su ficha en `patches/manifest.json`.
