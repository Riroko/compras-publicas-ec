# Instalación · compras-publicas-ec

Skill para investigación periodística sobre compras públicas del Estado ecuatoriano (SERCOP) y cruce con Superintendencia de Compañías. Empaquetada para portarse a otros proyectos.

## Pasos

1. **Coloca este directorio donde tu proyecto reconozca skills**:

   - Para Claude Code en un proyecto específico: copia este directorio dentro de `skills/` en la raíz de tu proyecto, así:
     ```
     mi-proyecto/
       skills/
         compras-publicas-ec/
           SKILL.md
           scripts/
           requirements.txt
           INSTALL.md
     ```

   - Para skills globales: copia el directorio a `~/.claude/skills/compras-publicas-ec/` (Linux/Mac) o `%USERPROFILE%\.claude\skills\compras-publicas-ec\` (Windows).

2. **Instala dependencias Python** (una sola vez por máquina):
   ```bash
   pip install -r requirements.txt
   playwright install chromium
   ```

3. **Ajusta rutas si es necesario**: el SKILL.md asume que los scripts están en `scripts/compras-publicas/` relativos a la raíz del proyecto. Si los scripts viven dentro de `skills/compras-publicas-ec/scripts/`, edita el SKILL.md y reemplaza `scripts/compras-publicas/` por `skills/compras-publicas-ec/scripts/`.

## Cómo se invoca

Una vez instalada, abre Claude Code en el proyecto y di algo como:
- "busca compras públicas sobre [tema] en [año]"
- "dame el detalle del OCID ocds-5wno2w-…"
- "cruza este proceso con Supercías"

Claude detecta el `description` del frontmatter del SKILL.md y carga la skill automáticamente.

## Salidas

Por convención los resultados se guardan en `research/compras-publicas/` relativo a la raíz del proyecto:
- `research/compras-publicas/_busquedas/` — búsquedas SERCOP guardadas (JSON)
- `research/compras-publicas/<OCID>/` — record + resumen markdown por proceso
- `research/compras-publicas/_proveedores/<empresa>-<ruc>/` — evidencia Supercías

## Limitaciones conocidas

- La API SERCOP exige `year` y solo acepta una palabra clave a la vez. La skill maneja esto con filtros locales.
- El portal Supercías exige captcha numérico por pestaña. La skill abre Chromium visible y deja que el periodista resuelva (5 captchas por compañía por default).
- El endpoint OCDS `record` no expone URLs a documentos adjuntos (PDFs); para esos hay que ir al portal SERCOP web.

Detalles completos en `SKILL.md`.
