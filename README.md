# compras-publicas-ec

Skill de Claude Code para investigación periodística sobre compras públicas del Estado ecuatoriano. Combina las dos APIs OCDS de SERCOP (búsqueda y record), búsqueda web automatizada de menciones públicas, y cruce con la Superintendencia de Compañías vía Playwright.

## Qué hace

Dado un tema o un OCID (Open Contracting ID) de SERCOP, esta skill:

1. Busca procesos de contratación en `datosabiertos.compraspublicas.gob.ec` y resume entidad pública, proveedor, monto y documentos.
2. Recupera el detalle completo del proceso por OCID (entidad con RUC, proveedores adjudicados con RUC, contratos, montos referenciales vs. adjudicados).
3. Busca menciones públicas del proceso o del proveedor en medios ecuatorianos y portales gubernamentales.
4. Cruza el RUC del proveedor con la Superintendencia de Compañías y extrae información general (capital, dirección, situación legal, fecha de constitución), administradores actuales, accionistas y beneficiario final.

Pensada para periodistas que cubren contratación pública, salud, infraestructura, defensa o cualquier sector con compras significativas del Estado en Ecuador.

## Instalación

Esta skill funciona dentro de [Claude Code](https://claude.com/claude-code).

### Como skill de proyecto

```bash
# desde la raíz de tu proyecto
git clone https://github.com/Riroko/compras-publicas-ec.git skills/compras-publicas-ec
cd skills/compras-publicas-ec
pip install -r requirements.txt
playwright install chromium
```

### Como skill global (cualquier sesión de Claude Code)

```bash
git clone https://github.com/Riroko/compras-publicas-ec.git ~/.claude/skills/compras-publicas-ec
cd ~/.claude/skills/compras-publicas-ec
pip install -r requirements.txt
playwright install chromium
```

Detalles en [INSTALL.md](INSTALL.md).

## Cómo se invoca

Una vez instalada, abre Claude Code en tu proyecto y di algo como:

- `busca compras públicas sobre hospitales en Quito en 2025`
- `dame el detalle del OCID ocds-5wno2w-SIE-HCAM-2025-097-54651`
- `cruza al proveedor con Supercías`

Claude detecta el `description` del frontmatter de [`SKILL.md`](SKILL.md) y carga la skill automáticamente.

## Salidas

Por convención los resultados se guardan en `research/compras-publicas/` relativo a la raíz del proyecto:

- `research/compras-publicas/_busquedas/` — búsquedas SERCOP guardadas (JSON)
- `research/compras-publicas/<OCID>/` — record + resumen markdown por proceso
- `research/compras-publicas/_proveedores/<empresa>-<ruc>/` — evidencia Supercías (screenshots, HTML, JSON estructurado)

Esa carpeta queda excluida del git de la skill — los datos son del reportaje, no del código.

## Limitaciones conocidas

- **API SERCOP**: `year` es obligatorio, los filtros aceptan una sola palabra y no se componen (la skill maneja esto con dedup y filtros locales). Más detalle en SKILL.md.
- **Documentos adjuntos**: el endpoint OCDS `record` no expone URLs a los pliegos PDF; para esos hay que ir al portal SERCOP web por OCID.
- **Captcha de Supercías**: el portal exige un captcha numérico por pestaña (típicamente 5 captchas por compañía). La skill abre Chromium visible y deja al periodista resolverlos. **No se intenta evadir el captcha por OCR** — ver la sección "Escalado masivo" de SKILL.md para alternativas en investigaciones masivas.

## Estructura del repo

```
.
├── SKILL.md                  # frontmatter + instrucciones para Claude
├── INSTALL.md                # guía de instalación detallada
├── README.md                 # este archivo
├── requirements.txt          # dependencias Python
├── LICENSE                   # MIT
└── scripts/
    ├── buscar_ocds.py        # API SERCOP search_ocds, dedup + filtros locales
    ├── obtener_record.py     # API SERCOP record, parser OCDS
    ├── supercias_lookup.py   # Playwright contra portal Supercías
    └── README.md             # detalle de uso de cada script
```

## Contribuir

Pull requests bienvenidos. Cosas concretas que ayudarían:

- Detección de cambios de selectores en Supercías (el portal cambia ocasionalmente).
- Mejoras en el parser OCDS para campos no cubiertos.
- Presets de búsqueda comunes (sectores: salud, infraestructura, defensa).

## Licencia

[MIT](LICENSE) — uso libre, incluyendo comercial. Si lo usas en un reportaje publicado, una mención al repo es apreciada pero no obligatoria.
