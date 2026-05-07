#!/usr/bin/env python3
"""Cruce con la Superintendencia de Compañías usando Playwright.

Las páginas de Supercías son JSF pensadas para humanos (sesión, ViewState,
posibles captchas). Este script abre Chromium con Playwright, navega a la
consulta correspondiente, intenta llenar el formulario y guarda evidencia.

Uso:
    # Compañía por RUC o razón social
    python supercias_lookup.py companias --ruc 1791234567001 \
        --output-dir research/compras-publicas/<ocid>/supercias

    python supercias_lookup.py companias --razon-social "ACME S.A." \
        --output-dir research/compras-publicas/<ocid>/supercias

    # Persona natural -> ver compañías relacionadas
    python supercias_lookup.py personas --nombre "Juan Pérez" \
        --output-dir research/compras-publicas/<ocid>/supercias

Requisitos (una vez):
    pip install playwright
    playwright install chromium

Salida: en --output-dir se guardan
    - {modo}_screenshot.png   (captura completa de la página de resultados)
    - {modo}_pagina.html      (HTML completo, por si los selectores cambian)
    - {modo}_resultado.json   (datos extraídos si pudieron parsearse, o
                               un objeto con status="manual_required" si no)

Si el script no logra extraer la tabla de resultados (porque Supercías
cambió selectores o pidió captcha), mantiene el navegador abierto durante
180s con --headed para que el periodista resuelva manualmente y se
guarde la evidencia.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

URL_COMPANIAS = (
    "https://appscvsgen.supercias.gob.ec/consultaCompanias/societario/busquedaCompanias.jsf"
)
URL_PERSONAS = (
    "https://appscvs1.supercias.gob.ec/consultaPersona/consulta_cia_param.zul"
)


def _save_evidence(page, out: Path, prefix: str) -> tuple[Path, Path]:
    out.mkdir(parents=True, exist_ok=True)
    png = out / f"{prefix}_screenshot.png"
    html = out / f"{prefix}_pagina.html"
    page.screenshot(path=str(png), full_page=True)
    html.write_text(page.content(), encoding="utf-8")
    return png, html


def _try_fill(page, candidates: list[str], value: str) -> str | None:
    """Intenta selectores en orden hasta que uno funcione. Devuelve el que funcionó."""
    for sel in candidates:
        try:
            loc = page.locator(sel).first
            if loc.count() and loc.is_visible(timeout=1000):
                loc.fill(value)
                return sel
        except Exception:
            continue
    return None


def _try_click(page, candidates: list[str]) -> str | None:
    for sel in candidates:
        try:
            loc = page.locator(sel).first
            if loc.count() and loc.is_visible(timeout=1000):
                loc.click()
                return sel
        except Exception:
            continue
    return None


_RADIO_VALUES = {"expediente": "1", "ruc": "2", "nombre": "3"}


def _esperar_tabla_resultados(page, timeout_s: int) -> dict | None:
    """Polling cada 2s buscando un panel de resultados con datos REALES.
    Filtra tablas del propio formulario (radios "Expediente/R.U.C./Nombre")
    y solo acepta:
      - Tabla con un RUC de 13 dígitos en alguna celda, o
      - Panel de detalle de compañía con texto sustancial."""
    PALABRAS_FORM = {"EXPEDIENTE", "R.U.C.", "RUC", "NOMBRE", "CONSULTAR",
                     "PARÁMETROS DE BÚSQUEDA", "PARAMETROS DE BUSQUEDA"}
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            rows = page.evaluate(
                """
                (palabras_form) => {
                  const isFormish = (cells) => {
                    const text = cells.flat().join(' ').toUpperCase();
                    let hits = 0;
                    for (const p of palabras_form) if (text.includes(p)) hits++;
                    return hits >= 2;  // 2+ palabras del form = es la tabla del form
                  };
                  const hasRuc13 = (cells) => {
                    const text = cells.flat().join(' ');
                    return /\\b\\d{13}\\b/.test(text);
                  };
                  const tables = Array.from(document.querySelectorAll('table'));
                  for (const t of tables) {
                    const trs = Array.from(t.querySelectorAll('tbody tr, tr'));
                    if (trs.length < 1) continue;
                    const data = [];
                    for (const tr of trs) {
                      const cells = Array.from(tr.querySelectorAll('td')).map(c => c.innerText.trim());
                      if (cells.some(x => x && x.length > 0)) data.push(cells);
                    }
                    if (!data.length) continue;
                    if (isFormish(data)) continue;       // ignora tabla del form
                    if (!hasRuc13(data)) continue;        // requiere RUC 13 dígitos
                    const headers = Array.from(t.querySelectorAll('thead th, thead td'))
                                          .map(c => c.innerText.trim());
                    return { headers, data, fuente: 'tabla' };
                  }
                  // Panel de detalle REAL (post-captcha). Ignoramos el panel
                  // pre-captcha que dice "Compañía seleccionada para consultar".
                  const PALABRAS_DETALLE = ['CAPITAL', 'REPRESENTANTE', 'ACCIONISTA',
                                            'CONSTITUCION', 'CONSTITUCIÓN', 'OBJETO SOCIAL',
                                            'DIRECCION', 'DIRECCIÓN', 'SITUACION', 'SITUACIÓN',
                                            'DOMICILIO'];
                  const candidatos = Array.from(document.querySelectorAll(
                    '[id*="DetalleCompania"], [id*="detalleCompania"], [id*="datosGenerales"], ' +
                    '[id*="pestanaCompania"], [id*="contenidoInformacion"], [id*="paneles"]'
                  ));
                  for (const panel of candidatos) {
                    const txt = (panel.innerText || '').trim().toUpperCase();
                    if (txt.length < 80) continue;
                    if (txt.includes('SELECCIONADA PARA CONSULTAR') && txt.length < 300) continue;
                    let hits = 0;
                    for (const p of PALABRAS_DETALLE) if (txt.includes(p)) hits++;
                    if (hits >= 2) {
                      return { panel_text: panel.innerText.trim(), fuente: 'panel_detalle' };
                    }
                  }
                  return null;
                }
                """,
                list(PALABRAS_FORM),
            )
            if rows:
                return rows
        except Exception:
            pass
        time.sleep(2)
    return None


# Pestañas del menú lateral en consultaCompanias (post-captcha inicial)
PESTANAS_DISPONIBLES = {
    "informacion-general": ("frmMenu:menuInformacionGeneral", "Información general"),
    "administradores-actuales": ("frmMenu:menuAdministradoresActuales", "Administradores actuales"),
    "administradores-anteriores": ("frmMenu:menuAdministradoresAnteriores", "Administradores anteriores"),
    "actos-juridicos": ("frmMenu:menuActosJuridicos", "Actos jurídicos"),
    "accionistas": ("frmMenu:menuAccionistas", "Accionistas"),
    "kardex-accionistas": ("frmMenu:menuKardexAccionistas", "Kárdex de accionistas"),
    "beneficiario-final": ("frmMenu:menuBeneficiariosFinales", "Beneficiario final de accionistas/socios"),
    "informacion-anual": ("frmMenu:menuInformacionAnualPresentada", "Información anual presentada"),
    "documentos-online": ("frmMenu:menuDocumentosOnline", "Documentos online"),
}

# Default razonable para periodismo
PESTANAS_DEFAULT = [
    "informacion-general",
    "administradores-actuales",
    "accionistas",
    "beneficiario-final",
]


def _esperar_detalle_inicial(page, timeout_s: int) -> str | None:
    """Tras el captcha inicial, la página carga la vista de detalle (default
    Administradores actuales). Devuelve el texto del panel principal o None."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            txt = page.evaluate(
                """
                () => {
                  const panel = document.querySelector(
                    '[id*="panelGroupInformacionCompanias"], [id*="frmInformacionCompanias"]'
                  );
                  if (!panel) return null;
                  const t = (panel.innerText || '').trim();
                  // El header con la razón social aparece en cuanto carga la vista
                  if (t.length > 50) return t;
                  return null;
                }
                """
            )
            if txt:
                return txt
        except Exception:
            pass
        time.sleep(2)
    return None


def _extraer_panel(page) -> dict:
    """Extrae texto, tablas y pares label→valor del panel principal.

    Para "Información general" los valores están en <input readonly> dentro
    de celdas de panelgrid (columna1=label, columna2=input), por lo que
    innerText del panel pierde los valores. Aquí los rescatamos en `campos`.
    """
    return page.evaluate(
        """
        () => {
          const panel = document.querySelector('[id*="panelGroupInformacionCompanias"]')
                        || document.querySelector('[id*="frmInformacionCompanias"]');
          if (!panel) return { panel_text: '', tablas: [], campos: {} };
          const text = (panel.innerText || '').trim();

          // 1) Pares label → valor en panelgrids (Información general usa esto)
          const campos = {};
          const inputs = panel.querySelectorAll(
            'input[type="text"][readonly], input[type="text"][disabled], textarea[readonly], textarea[disabled]'
          );
          for (const inp of inputs) {
            const val = (inp.value || '').trim();
            if (!val) continue;
            // Buscar label asociado: subir hasta el <td>, mirar el td hermano anterior con clase columna1
            let td = inp.closest('td');
            if (!td) continue;
            let labelText = '';
            // a) el td anterior contiene el <label>
            const prev = td.previousElementSibling;
            if (prev) {
              const lbl = prev.querySelector('label') || prev;
              labelText = (lbl.innerText || '').trim();
            }
            // b) fallback: <label for="ID-del-input">
            if (!labelText && inp.id) {
              const labelFor = panel.querySelector('label[for="' + CSS.escape(inp.id) + '"]');
              if (labelFor) labelText = (labelFor.innerText || '').trim();
            }
            // c) fallback: aria-label / placeholder
            if (!labelText) labelText = inp.getAttribute('aria-label') || inp.placeholder || '';
            labelText = labelText.replace(/:\\s*$/, '').trim();
            if (!labelText) continue;
            // Si la misma label aparece varias veces, conservar la primera no vacía
            if (!(labelText in campos)) campos[labelText] = val;
          }

          // 2) Tablas (Administradores / Accionistas / Beneficiario final)
          const tablas = [];
          for (const t of panel.querySelectorAll('table')) {
            const headers = Array.from(t.querySelectorAll('thead th, thead td'))
                                  .map(c => c.innerText.trim());
            const rows = Array.from(t.querySelectorAll('tbody tr')).map(tr =>
              Array.from(tr.querySelectorAll('td')).map(c => c.innerText.trim())
            ).filter(r => r.some(x => x));
            if (rows.length) tablas.push({ headers, rows });
          }

          return { panel_text: text, tablas, campos };
        }
        """
    )


def _hash_panel(page) -> str:
    """Hash corto del panel para detectar cuándo cambió tras click+captcha."""
    try:
        return page.evaluate(
            """
            () => {
              const p = document.querySelector('[id*="panelGroupInformacionCompanias"]')
                        || document.querySelector('[id*="frmInformacionCompanias"]');
              if (!p) return '';
              const t = (p.innerText || '').slice(0, 800);
              return t;
            }
            """
        ) or ""
    except Exception:
        return ""


def _visitar_pestana(page, menu_id: str, label: str, timeout_s: int) -> tuple[bool, str]:
    """Click en pestaña, espera al captcha del periodista y a que el header del
    panel coincida con el label esperado.
    Devuelve (ok, motivo)."""
    # Sin acentos para el match (innerText puede normalizar)
    def _sin_acentos(s: str) -> str:
        repl = str.maketrans("ÁÉÍÓÚÑáéíóúñ", "AEIOUNaeioun")
        return s.translate(repl).upper()
    label_norm = _sin_acentos(label)
    # Tomamos las primeras 2 palabras significativas como ancla
    palabras_ancla = [p for p in label_norm.split() if len(p) > 3][:2]
    if not palabras_ancla:
        palabras_ancla = label_norm.split()[:1]

    sel = "#" + menu_id.replace(":", "\\:")
    try:
        page.locator(sel).first.click()
    except Exception as e:
        return False, f"click_error: {e}"

    print(f"  → Click en pestaña '{label}'. Resuelve el captcha y dale Consultar.",
          file=sys.stderr, flush=True)

    deadline = time.time() + timeout_s
    while time.time() < deadline:
        time.sleep(2)
        try:
            txt = page.evaluate(
                """
                () => {
                  const p = document.querySelector('[id*="panelGroupInformacionCompanias"]')
                            || document.querySelector('[id*="frmInformacionCompanias"]');
                  return p ? (p.innerText || '').slice(0, 400) : '';
                }
                """
            ) or ""
        except Exception:
            txt = ""
        txt_norm = _sin_acentos(txt)
        if all(p in txt_norm for p in palabras_ancla):
            time.sleep(1)
            return True, "header_coincide"
    return False, "timeout_o_header_no_coincide"


def lookup_companias(ruc: str | None, razon_social: str | None,
                     out: Path, headed: bool, wait_manual: int,
                     pestanas: list[str]) -> dict:
    from playwright.sync_api import sync_playwright

    if ruc:
        modo, valor, prefix = "ruc", ruc, "companias_ruc"
    else:
        modo, valor, prefix = "nombre", razon_social or "", "companias_razon"

    result: dict = {
        "modo": "companias", "submode": modo, "input": valor,
        "url": URL_COMPANIAS, "pestanas": {},
    }

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not headed)
        ctx = browser.new_context(viewport={"width": 1400, "height": 900})
        page = ctx.new_page()
        page.goto(URL_COMPANIAS, wait_until="networkidle", timeout=60_000)
        try:
            page.bring_to_front()
        except Exception:
            pass

        # 1) Click radio
        radio_idx = 0 if modo == "expediente" else (1 if modo == "ruc" else 2)
        try:
            page.locator(
                f"label[for='frmBusquedaCompanias:tipoBusqueda:{radio_idx}']"
            ).first.click()
            result["selector_radio"] = f"label[for=tipoBusqueda:{radio_idx}]"
        except Exception as e:
            result["radio_error"] = str(e)

        try:
            page.wait_for_load_state("networkidle", timeout=10_000)
        except Exception:
            pass
        time.sleep(1.5)

        # 2) Llenar input. Es un PrimeFaces autocomplete — escribir más despacio
        # y esperar al dropdown para seleccionar el item correcto.
        try:
            inp = page.locator("#frmBusquedaCompanias\\:parametroBusqueda_input").first
            inp.click()
            inp.press_sequentially(valor, delay=80)
            result["selector_input"] = "#frmBusquedaCompanias:parametroBusqueda_input"

            # Esperar dropdown y clickear primer item; fallback a flecha+enter; fallback final Tab.
            seleccionado = False
            try:
                page.locator(
                    ".ui-autocomplete-panel li.ui-autocomplete-item:visible"
                ).first.wait_for(state="visible", timeout=6_000)
                page.locator(
                    ".ui-autocomplete-panel li.ui-autocomplete-item:visible"
                ).first.click()
                seleccionado = True
                result["autocomplete"] = "click_dropdown_item"
            except Exception:
                pass
            if not seleccionado:
                try:
                    page.keyboard.press("ArrowDown")
                    time.sleep(0.3)
                    page.keyboard.press("Enter")
                    seleccionado = True
                    result["autocomplete"] = "arrowdown_enter"
                except Exception:
                    pass
            if not seleccionado:
                page.keyboard.press("Tab")
                result["autocomplete"] = "tab"
            time.sleep(2)  # esperar render del panel "Compañía seleccionada"
        except Exception as e:
            result["input_error"] = str(e)

        print(f"\n[Supercías] {modo} = {valor}", file=sys.stderr, flush=True)
        print(f"[Supercías] Captcha #1 (búsqueda inicial). Resuelve y dale Consultar.",
              file=sys.stderr, flush=True)
        print(f"[Supercías] Pestañas a recorrer: {pestanas}", file=sys.stderr, flush=True)
        print(f"[Supercías] Aparecerán {1 + len(pestanas) - 1} captchas en total "
              f"(1 inicial + uno por pestaña distinta a la default).\n",
              file=sys.stderr, flush=True)

        _save_evidence(page, out, prefix + "_00_pre_captcha")

        # 3) Esperar captcha inicial → vista de detalle. NO asumimos qué pestaña
        # carga por default; visitamos cada pedida explícitamente.
        detalle = _esperar_detalle_inicial(page, wait_manual)
        if not detalle:
            result["status"] = "timeout_captcha_inicial"
            _save_evidence(page, out, prefix + "_99_timeout")
            browser.close()
            return result

        result["razon_social"] = _extraer_razon_social(page) or "—"
        _save_evidence(page, out, prefix + "_01_post_captcha_inicial")

        # 4) Iterar pestañas pedidas. Cada una requiere su propio captcha.
        idx = 2
        for clave in pestanas:
            if clave not in PESTANAS_DISPONIBLES:
                result["pestanas"][clave] = {"status": "pestana_invalida"}
                continue
            menu_id, label = PESTANAS_DISPONIBLES[clave]
            ok, motivo = _visitar_pestana(page, menu_id, label, wait_manual)
            data = _extraer_panel(page) if ok else {"panel_text": "", "tablas": []}
            result["pestanas"][clave] = {**data, "status": "ok" if ok else motivo}
            _save_evidence(page, out, f"{prefix}_{idx:02d}_{clave}")
            idx += 1
            print(f"  {'✓' if ok else '✗'} {clave} ({motivo})",
                  file=sys.stderr, flush=True)

        result["status"] = "ok"
        browser.close()
    return result


def _extraer_razon_social(page) -> str | None:
    try:
        return page.evaluate(
            """
            () => {
              // El header de la vista detalle muestra la razón social en banner azul
              const headers = Array.from(document.querySelectorAll(
                '[id*="DetalleCompania"], h1, h2, .ui-panel-titlebar, [class*="encabezado"]'
              ));
              for (const h of headers) {
                const t = (h.innerText || '').trim();
                if (t.length > 5 && t.length < 200 &&
                    (t.includes('S.A.') || t.includes('CIA') || t.includes('LTDA') || t.includes('S.A.S'))) {
                  return t;
                }
              }
              // Fallback: buscar en cualquier elemento con clase de header
              const t = document.title;
              return t || null;
            }
            """
        )
    except Exception:
        return None


def reextraer_directorio(out: Path) -> dict:
    """Reaplica la extracción a HTMLs ya guardados. No toca Supercías.

    Útil cuando se mejora la lógica de extracción o cuando hay que rehacer
    el JSON sin gastar captchas. Mira archivos *_pagina.html en `out` y
    construye un dict similar al de una corrida real.
    """
    from playwright.sync_api import sync_playwright

    htmls = sorted(out.glob("*_pagina.html"))
    if not htmls:
        return {"error": f"no hay archivos *_pagina.html en {out}"}

    result: dict = {"modo": "reextract", "directorio": str(out), "pestanas": {}}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        for html_path in htmls:
            # Inferir clave de pestaña desde el nombre: companias_ruc_02_informacion-general_pagina.html
            stem = html_path.stem.replace("_pagina", "")
            partes = stem.split("_")
            # Buscar el primer fragmento que coincida con una pestaña conocida
            clave = None
            for parte in partes:
                if parte in PESTANAS_DISPONIBLES:
                    clave = parte
                    break
                # Pestañas con guión: si está partido por _ buscamos juntando 2+ partes
            if not clave:
                # intentar combinaciones (e.g. "informacion-general")
                for k in PESTANAS_DISPONIBLES:
                    if k in stem:
                        clave = k
                        break
            if not clave:
                # Saltar archivos no asociados a pestaña (pre_captcha, timeout, etc.)
                continue
            try:
                page.goto(html_path.resolve().as_uri(), wait_until="domcontentloaded",
                          timeout=15_000)
                data = _extraer_panel(page)
                result["pestanas"][clave] = {**data, "status": "ok",
                                             "fuente": html_path.name}
            except Exception as e:
                result["pestanas"][clave] = {"status": f"error: {e}",
                                             "fuente": html_path.name}
        browser.close()
    return result


def lookup_personas(nombre: str, out: Path, headed: bool, wait_manual: int) -> dict:
    from playwright.sync_api import sync_playwright

    prefix = "personas"
    result: dict = {"modo": "personas", "input": nombre, "url": URL_PERSONAS}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not headed)
        ctx = browser.new_context(viewport={"width": 1400, "height": 900})
        page = ctx.new_page()
        page.goto(URL_PERSONAS, wait_until="networkidle", timeout=60_000)

        # ZK Framework: los inputs no usan id estables. Probamos varios.
        partes = nombre.split()
        if len(partes) >= 2:
            primer_nombre = partes[0]
            primer_apellido = partes[-1]
        else:
            primer_nombre = nombre
            primer_apellido = ""

        # Llenar nombre
        _try_fill(
            page,
            [
                "input[placeholder*='nombre' i]",
                "input[id*='nombre' i]",
                "input.z-textbox >> nth=0",
            ],
            primer_nombre,
        )
        if primer_apellido:
            _try_fill(
                page,
                [
                    "input[placeholder*='apellido' i]",
                    "input[id*='apellido' i]",
                    "input.z-textbox >> nth=1",
                ],
                primer_apellido,
            )

        _try_click(
            page,
            [
                "button:has-text('Buscar')",
                "button:has-text('Consultar')",
                "input[value*='Buscar' i]",
            ],
        )

        try:
            page.wait_for_load_state("networkidle", timeout=30_000)
        except Exception:
            pass
        time.sleep(2)

        _save_evidence(page, out, prefix)

        try:
            rows = page.evaluate(
                """
                () => {
                  const tables = Array.from(document.querySelectorAll('table, .z-listbox'));
                  for (const t of tables) {
                    const trs = Array.from(t.querySelectorAll('tr, .z-listitem'));
                    if (trs.length < 2) continue;
                    const data = trs.map(tr =>
                      Array.from(tr.querySelectorAll('td, .z-listcell')).map(c => c.innerText.trim())
                    ).filter(r => r.some(x => x));
                    if (data.length > 1) return { data };
                  }
                  return null;
                }
                """
            )
            result["tabla"] = rows
        except Exception as e:
            result["tabla_error"] = str(e)

        if not result.get("tabla") and headed and wait_manual > 0:
            result["status"] = "manual_required"
            print("Resolución manual requerida. Tienes "
                  f"{wait_manual}s en el navegador abierto.", file=sys.stderr)
            time.sleep(wait_manual)
            _save_evidence(page, out, prefix + "_post_manual")
        else:
            result["status"] = "ok" if result.get("tabla") else "sin_resultados"

        browser.close()
    return result


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="modo", required=True)

    # Defaults: navegador visible y 180s de espera manual ante fallo de selectores.
    # Pasa --headless o --wait-manual 0 para desactivar.
    def _add_browser_flags(sp):
        sp.add_argument("--headless", action="store_true",
                        help="Corre Chromium sin UI (default: visible)")
        sp.add_argument("--wait-manual", type=int, default=300,
                        help="Segundos de espera por captcha (default: 300 = 5 min; 0 desactiva)")

    pc = sub.add_parser("companias")
    pc.add_argument("--ruc")
    pc.add_argument("--razon-social")
    pc.add_argument("--output-dir", required=True)
    pc.add_argument(
        "--pestanas",
        default=",".join(PESTANAS_DEFAULT),
        help=("Lista separada por coma de pestañas a recorrer. 'all' = todas. "
              f"Disponibles: {','.join(PESTANAS_DISPONIBLES.keys())}. "
              f"Default: {','.join(PESTANAS_DEFAULT)}."),
    )
    _add_browser_flags(pc)

    pp = sub.add_parser("personas")
    pp.add_argument("--nombre", required=True)
    pp.add_argument("--output-dir", required=True)
    _add_browser_flags(pp)

    pr = sub.add_parser("reextract", help="Reaplica la extracción a HTMLs guardados sin tocar Supercías")
    pr.add_argument("--output-dir", required=True,
                    help="Directorio con los *_pagina.html previos")

    args = p.parse_args()
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    headed = not getattr(args, "headless", False)

    if args.modo == "companias":
        if not args.ruc and not args.razon_social:
            p.error("Pasa --ruc o --razon-social")
        if args.pestanas.lower() == "all":
            pestanas = list(PESTANAS_DISPONIBLES.keys())
        else:
            pestanas = [p.strip() for p in args.pestanas.split(",") if p.strip()]
        result = lookup_companias(args.ruc, args.razon_social, out,
                                  headed, args.wait_manual, pestanas)
    elif args.modo == "reextract":
        result = reextraer_directorio(out)
    else:
        result = lookup_personas(args.nombre, out, headed, args.wait_manual)

    out_json = out / f"{args.modo}_resultado.json"
    out_json.write_text(json.dumps(result, indent=2, ensure_ascii=False),
                        encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
