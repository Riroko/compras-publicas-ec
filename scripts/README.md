# Compras públicas EC — scripts de soporte

Scripts que la skill `compras-publicas-ec` invoca. Pueden correrse sueltos.

## Instalación (una vez)

```bash
pip install -r requirements.txt
playwright install chromium
```

En Windows, si Playwright no encuentra Chromium tras instalar (PATH), usa
`python -m playwright install chromium`.

## Scripts

### `buscar_ocds.py` — búsqueda en SERCOP

```bash
# Filtro contra la API + filtro local por localidad
python scripts/buscar_ocds.py --buyer hospital --year 2025 \
    --filtro-locality QUITO --all --save

# Hospital específico
python scripts/buscar_ocds.py --buyer "eugenio espejo" \
    --year 2025 --all --save

# Por palabra clave en title/description
python scripts/buscar_ocds.py --query rituximab --year 2025
```

Limitaciones reales de la API descubiertas:
- `--year` es **obligatorio**.
- `--query` y `--buyer` aceptan **una sola palabra**.
- `search` + `buyer` no se combinan; usa `--filtro-buyer`, `--filtro-locality`, `--filtro-supplier` para filtrado local.
- La API devuelve OCIDs duplicados; el script ya deduplica.

`--all` pagina hasta agotar y dedupea por OCID. `--save` guarda en `research/compras-publicas/_busquedas/`.

### `obtener_record.py` — detalle por OCID

```bash
python scripts/obtener_record.py --ocid ocds-5wno2w-XXXX
```

Guarda en `research/compras-publicas/<ocid>/`:
- `record.json` — respuesta OCDS cruda
- `extracto.json` — campos clave parseados
- `resumen.md` — markdown con entidad, proveedores (con RUC), contratos y documentos

Limitación: el endpoint OCDS `record` no expone URLs a los pliegos PDF. Para los documentos hay que ir al portal SERCOP web.

### `supercias_lookup.py` — Superintendencia de Compañías

```bash
# Compañía por RUC, recorriendo pestañas (default 4)
python scripts/supercias_lookup.py companias \
    --ruc 1791234567001 \
    --output-dir research/compras-publicas/_proveedores/empresa-1791234567001

# Personalizar pestañas
python scripts/supercias_lookup.py companias \
    --ruc 1791234567001 \
    --output-dir research/compras-publicas/_proveedores/empresa-1791234567001 \
    --pestanas informacion-general,accionistas

# Persona natural
python scripts/supercias_lookup.py personas \
    --nombre "Juan Pérez" \
    --output-dir research/compras-publicas/_proveedores/personas/juan-perez

# Re-procesar HTMLs ya guardados (no toca Supercías, no gasta captchas)
python scripts/supercias_lookup.py reextract \
    --output-dir research/compras-publicas/_proveedores/empresa-1791234567001
```

Defaults: navegador visible, 300s de espera por captcha, pestañas
`informacion-general,administradores-actuales,accionistas,beneficiario-final`.

Por cada compañía consultada el periodista resolverá ~5 captchas (1 inicial + uno
por pestaña). Cada captcha es numérico de 6 dígitos. **No se intenta evadir** — ver
sección "Escalado masivo" en `SKILL.md` para alternativas si la investigación es
masiva.

Output por consulta:
- `companias_ruc_NN_<pestana>_pagina.html` + screenshot por cada paso
- `companias_resultado.json` con `panel_text`, `tablas[]` y `campos{}` por pestaña

`campos` contiene pares label→valor extraídos de inputs `readonly` (capital,
fecha de constitución, dirección, etc., visibles en la pestaña Información
general). `tablas` contiene los datos de Administradores / Accionistas /
Beneficiario final.

## Paquete distribuible

Para usar la skill en otro proyecto sin arrastrar todo este repo:

```bash
bash dist/build-compras-publicas.sh
```

Genera `dist/compras-publicas-ec/` con SKILL.md, scripts, requirements.txt e
INSTALL.md, listo para copiar a otro proyecto o a `~/.claude/skills/`.
La fuente canónica vive aquí; `dist/` se regenera con el build.

## Por qué esta forma

- Mantener la API + parsing OCDS en scripts evita que Claude regenere el código
  cada sesión, reduciendo tokens.
- Los archivos en `research/compras-publicas/<ocid>/` permiten que en sesiones
  futuras Claude consulte el resumen ya generado en lugar de re-pegar a la API.
- La parte frágil (Supercías) está aislada: si rompe, solo se ajustan los
  selectores en `supercias_lookup.py`.
