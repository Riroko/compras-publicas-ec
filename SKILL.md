---
name: compras-publicas-ec
description: Investiga procesos de contratación pública del Estado ecuatoriano (SERCOP / OCDS) para reportería periodística. Activa esta skill cuando el periodista pida buscar compras públicas, contratos del Estado, adjudicaciones, proveedores del Estado, OCID, SERCOP, datos abiertos de compras públicas en Ecuador, o pida cruzar un proceso con la Superintendencia de Compañías. La skill busca por palabras clave o por OCID, extrae entidad pública, proveedor con RUC, monto y documentos adjuntos, busca menciones públicas en internet y cruza con Supercías.
---

# Compras públicas EC

Investiga procesos de contratación pública del Estado ecuatoriano para reportería. Combina dos APIs abiertas de SERCOP, búsqueda web de menciones, y cruce con la Superintendencia de Compañías vía Playwright.

## Cuándo usar

- "Busca compras públicas sobre [tema]"
- "Dame el detalle del OCID ocds-..."
- "¿Qué empresas le venden a [entidad]?"
- "Cruza este proceso con Supercías"
- Cualquier reportaje sobre contratación pública en Ecuador

## Cuándo NO usar

- Compras privadas, licitaciones internacionales, BID/BM
- Otros países (esto es solo Ecuador / SERCOP)

## Setup (una vez)

```bash
pip install requests playwright
playwright install chromium
```

Detalle en `scripts/README.md`.

## Flujo en 4 pasos

Ejecuta los pasos en orden. Cada paso reduce tokens en futuros pasos porque escribe a `research/compras-publicas/<ocid>/`.

### Paso 1 — Buscar por palabras clave (search_ocds)

Si el usuario da un tema, no un OCID:

```bash
python scripts/buscar_ocds.py --buyer <palabra> --year <año> --limit 10
# o
python scripts/buscar_ocds.py --query <palabra> --year <año> --limit 10
```

**Limitaciones reales de la API que debes manejar:**
- `--year` es **obligatorio**. Sin año la API devuelve cero.
- `--query` y `--buyer` aceptan **una sola palabra**. Frases ("hospital quito") devuelven 0. Usa la palabra más distintiva.
- La API **no compone filtros**: si pasas dos, ignora uno. Para combinar criterios usa filtros locales: `--filtro-buyer`, `--filtro-locality`, `--filtro-supplier`.
- La API **devuelve OCIDs duplicados** entre páginas. El script ya deduplica.

Patrones útiles:

```bash
# "Hospitales en Quito 2025" — buyer ancho, filtro local por localidad
python scripts/buscar_ocds.py --buyer hospital --year 2025 \
    --filtro-locality QUITO --all --save

# Hospital específico
python scripts/buscar_ocds.py --buyer "eugenio espejo" --year 2025 --all --save

# Buscar por proveedor sospechoso
python scripts/buscar_ocds.py --query salud --year 2025 \
    --filtro-supplier "ACME" --all
```

`--all` pagina hasta agotar (puede tomar 1–3 min según volumen). Sin `--all` solo trae la primera página (10 filas) y respeta `--limit`.

`--save` guarda el JSON deduplicado en `research/compras-publicas/_busquedas/` para no re-consultar la API en sesiones futuras.

Pega la tabla al usuario y pídele que elija un OCID para profundizar. **No avances al paso 2 con todos los resultados** — sería caro y poco útil.

Si el usuario ya da un OCID, salta directo al paso 2.

### Paso 2 — Detalle del proceso (record)

```bash
python scripts/obtener_record.py --ocid <OCID>
```

Esto:
- Llama a `.../api/record?ocid=<OCID>`
- Guarda `research/compras-publicas/<OCID>/record.json`, `extracto.json` y `resumen.md`
- Imprime el resumen markdown en stdout

Lee el `resumen.md` impreso. **No vuelvas a llamar la API** si vas a referenciar el mismo OCID en pasos siguientes — usa el archivo guardado.

Los campos que el periodista necesita están todos ahí:
- **Entidad pública** (`buyer.name`)
- **Proveedor(es) con RUC** (`awards[].suppliers[].name` + `identifier.id`)
- **Monto** (referencial en `tender.value`, adjudicado en `awards[].value`, contratado en `contracts[].value`)
- **Documentos adjuntos** con URLs en `tender.documents`, `awards.documents`, `contracts.documents`, `contracts.implementation.documents`

### Paso 3 — Menciones públicas en internet

Usa la herramienta `WebSearch` con queries dirigidas. Toma del extracto:
- Nombre de la entidad pública
- Nombre y RUC del proveedor adjudicado
- Título del proceso
- Año

Queries recomendadas (corre 2–4, no más):

1. `"<nombre proveedor>" "<nombre entidad>" contrato OR adjudicación`
2. `"<RUC del proveedor>" site:gob.ec OR site:contraloria.gob.ec`
3. `"<RUC del proveedor>" OR "<nombre proveedor>" site:elcomercio.com OR site:primicias.ec OR site:planv.com.ec OR site:laposta.com.ec OR site:gk.city`
4. `"<título del proceso>" OR "<OCID>"` — busca el OCID literal por si SERCOP o medios lo citaron

Para cada hit relevante, usa `WebFetch` solo en URLs prometedoras y guarda extractos en `research/compras-publicas/<OCID>/menciones.md` con: fuente, fecha, URL, párrafo citado. **No archives páginas enteras** — el archivo es un índice de evidencia, no un mirror.

### Paso 4 — Cruce con Superintendencia de Compañías

Para cada proveedor en el extracto:

```bash
python scripts/supercias_lookup.py companias \
    --ruc <RUC_proveedor> \
    --output-dir research/compras-publicas/<OCID>/supercias
```

Si en `menciones.md` aparece una persona natural sospechosa (representante legal, accionista, intermediario), corre también:

```bash
python scripts/supercias_lookup.py personas \
    --nombre "<Nombre Apellido>" \
    --output-dir research/compras-publicas/<OCID>/supercias
```

Por default el script abre Chromium **visible** y espera **180s** ante fallo de selectores para que el periodista resuelva captcha o navegue manualmente. No agregues flags adicionales salvo que el periodista pida lo contrario (`--headless` para CI/cron, `--wait-manual 0` para no esperar).

El script siempre deja screenshot + HTML como evidencia, incluso si no logra parsear la tabla. Si `status` en el JSON de salida es `manual_required`, díselo al periodista: el navegador quedó abierto durante 180s y tras cerrarse se guardó una segunda evidencia (`*_post_manual_*`) con lo que haya quedado en pantalla.

**Importante:** Supercías cambia selectores y a veces pide captcha. No intentes evadir captchas — si aparece, el flujo headed + wait-manual ya está pensado para que un humano resuelva en el momento.

## Formato del resumen final

Cuando termines los 4 pasos, imprime un resumen ejecutivo en pantalla con esta estructura:

```
## Proceso <OCID>

**Entidad:** <buyer.name>
**Objeto:** <tender.title>
**Monto referencial:** USD <tender.value>
**Estado:** <tender.status>

### Proveedor(es) adjudicado(s)
- <Nombre> (RUC <RUC>) — USD <monto>

### Documentos clave
- <título> — <url>

### Menciones públicas relevantes
- [<medio>, <fecha>] <titular> — <url>

### Cruce con Supercías
- <RUC>: <razón social>, estado <activa/disuelta>, capital <X>, representante legal <Y>
  (evidencia: research/compras-publicas/<OCID>/supercias/companias_ruc_screenshot.png)

### Hilos para seguir
- <una línea por cada anomalía o pista — relación temporal sospechosa, vínculo con otra contratación, etc.>
```

El archivo en `research/compras-publicas/<OCID>/resumen.md` ya tiene la parte de SERCOP; añádele a mano (o pídele a Claude que añada) las secciones de menciones y Supercías.

## Notas de eficiencia

- Si el usuario referencia un OCID que ya está en `research/compras-publicas/<OCID>/`, **no llames a la API**. Lee `resumen.md` y `extracto.json`.
- Búsquedas previas guardadas viven en `research/compras-publicas/_busquedas/`. Antes de paginar 1500 páginas, revisa si hay una búsqueda equivalente ya guardada.
- `buscar_ocds.py` sin `--all` y con `--limit 10` es suficiente para una primera mirada. Usa `--all --save` solo cuando el usuario quiere cobertura completa de un buyer/tema.
- `WebSearch`: máximo 4 queries por proceso. Si quieres más, justifícalo.
- Supercías corre por default con navegador visible y 180s de espera manual. No cambies eso salvo que el periodista lo pida explícitamente.

## Notas para el periodista

- El RUC de personas jurídicas en Ecuador es el identificador único; siempre cita RUC + razón social.
- Los OCIDs de SERCOP empiezan con `ocds-5wno2w-`.
- "Adjudicación" ≠ "contratación" ≠ "ejecución". Diferéncialos en el reportaje.
- Si el monto adjudicado es muy distinto al referencial (>20% arriba o abajo), es señal periodística — déjalo en "Hilos para seguir".

## Escalado masivo

El flujo de Supercías exige resolver un captcha por pestaña. Para una investigación puntual (3–10 empresas) eso son 5–25 minutos de captchas — manejable. Para investigaciones grandes (50+ empresas) hay tres rutas mejores que automatizar el captcha con OCR:

1. **Datos abiertos de Supercías.** [supercias.gob.ec/portalscvs](https://www.supercias.gob.ec/portalscvs/) publica directorios de compañías y estados financieros en CSV. Para análisis de patrones (capital, antigüedad, situación legal) suele bastar sin tocar el portal interactivo. Limitación: no incluye administradores ni accionistas con la profundidad del portal.

2. **Solicitud formal a Supercías como medio.** El régimen ecuatoriano de transparencia (LOTAIP) y el rol de Supercías permiten pedir acceso bulk para periodismo de interés público. Un email institucional a la Dirección de Comunicación con el alcance de la investigación suele destrabar acceso autorizado.

3. **Servicios pagados de captcha solving** (2Captcha, Anti-Captcha y similares). Externalizan la resolución a humanos remotos o modelos privados a ~USD 0.001 por captcha. Te dejan la responsabilidad de uso explícita en el código y los términos del servicio, en lugar de oculta en una integración OCR propia.

**Lo que NO hace esta skill por default**: automatizar el captcha con OCR local. El captcha de Supercías es trivial de OCRear (dígitos pseudo-LED sin distorsión), pero (a) es la señal explícita del operador de "esto es para humanos", (b) si el portal nota tráfico OCR-driven escala el captcha y rompe el acceso para todos, y (c) un reportaje basado en consulta asistida es defensa legal más limpia que uno basado en evasión automatizada. Si en algún caso futuro hay justificación documentada, se puede añadir un flag `--ocr-captcha` con disclaimer — no está implementado a propósito.

## Instalación en otro proyecto

Esta skill vive en este repo MOOC pero es portable. Para usarla en otra investigación:

1. **Copia el paquete** `dist/compras-publicas-ec/` (autocontenido: SKILL.md + scripts + requirements.txt + INSTALL.md) a la raíz del nuevo proyecto, o a `~/.claude/skills/` si la quieres global.
2. Sigue las instrucciones de `INSTALL.md` dentro del paquete: `pip install -r requirements.txt && playwright install chromium`.
3. Ajusta los paths en SKILL.md si el destino no es la raíz del proyecto.

El paquete `dist/compras-publicas-ec/` se regenera con `bash dist/build-compras-publicas.sh` desde la fuente canónica (`skills/compras-publicas-ec/SKILL.md` + `scripts/`). Hay una sola fuente de verdad; el `dist/` es la versión empaquetada para distribución.
