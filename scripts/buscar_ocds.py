#!/usr/bin/env python3
"""Búsqueda en SERCOP (search_ocds).

La API tiene limitaciones reales descubiertas durante el desarrollo:
- year es OBLIGATORIO; sin él la API devuelve total=0
- search y buyer aceptan UNA sola palabra; frases ("hospital quito") devuelven 0
- search + buyer no se combinan: la API ignora el segundo filtro
- Las páginas pueden devolver OCIDs duplicados; dedup local es necesario
- region/province se ignoran

Por eso este script ofrece:
- --query / --buyer  (un solo filtro contra la API; year siempre va)
- --filtro-buyer / --filtro-locality / --filtro-supplier  (filtros locales)
- --all para paginar hasta agotar y deduplicar por OCID
- --save para escribir resultados a research/compras-publicas/_busquedas/

Uso típico:
    python buscar_ocds.py --buyer "eugenio espejo" --year 2025 --all --save
    python buscar_ocds.py --buyer hospital --year 2025 --filtro-locality QUITO --all
    python buscar_ocds.py --query salud --year 2025 --limit 20
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import requests

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

API = "https://datosabiertos.compraspublicas.gob.ec/PLATAFORMA/api/search_ocds"


def _session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = "Mozilla/5.0 periodismo-ec/compras-publicas-skill"
    return s


def _build_params(query: str | None, buyer: str | None, year: int, page: int) -> dict:
    p: dict = {"year": year, "page": page}
    # API solo respeta uno; preferimos buyer si ambos vinieron
    if buyer:
        p["buyer"] = buyer
    elif query:
        p["search"] = query
    return p


def buscar_pagina(sess, query, buyer, year, page) -> dict:
    r = sess.get(API, params=_build_params(query, buyer, year, page), timeout=20)
    r.raise_for_status()
    return r.json()


def _aplica_filtros(rows, fb, fl, fs) -> list:
    fb = (fb or "").upper()
    fl = (fl or "").upper()
    fs = (fs or "").upper()
    out = []
    for row in rows:
        if fb and fb not in (row.get("buyer") or "").upper():
            continue
        if fl and fl not in (row.get("locality") or "").upper():
            continue
        if fs and fs not in (row.get("suppliers") or "").upper():
            continue
        out.append(row)
    return out


def recolectar(sess, query, buyer, year, all_pages, limit,
               fb, fl, fs, verbose) -> list:
    """Recorre páginas, deduplica por OCID y aplica filtros locales."""
    seen: set = set()
    acc: list = []

    first = buscar_pagina(sess, query, buyer, year, 1)
    total = first.get("total", 0)
    pages = first.get("pages", 0)
    if verbose:
        print(f"# API: total={total}, pages={pages}", file=sys.stderr)
    rows = first.get("data") or []
    for r in _aplica_filtros(rows, fb, fl, fs):
        ocid = r.get("ocid")
        if ocid and ocid not in seen:
            seen.add(ocid)
            acc.append(r)

    if all_pages and pages > 1:
        for page in range(2, pages + 1):
            try:
                d = buscar_pagina(sess, query, buyer, year, page)
            except Exception as e:
                print(f"# p{page} ERROR {e}", file=sys.stderr)
                continue
            for r in _aplica_filtros(d.get("data") or [], fb, fl, fs):
                ocid = r.get("ocid")
                if ocid and ocid not in seen:
                    seen.add(ocid)
                    acc.append(r)
            if verbose and page % 10 == 0:
                print(f"# p{page}/{pages} acumulado únicos={len(acc)}",
                      file=sys.stderr)
            time.sleep(0.1)  # cortesía con la API
    elif not all_pages:
        acc = acc[:limit]

    return acc


def fmt_money(amount, currency="USD") -> str:
    if amount is None or amount == "":
        return "—"
    try:
        return f"{currency} {float(amount):,.0f}"
    except (TypeError, ValueError):
        return str(amount)


def imprimir_tabla(rows: list) -> None:
    if not rows:
        print("Sin resultados tras filtros.", file=sys.stderr)
        return

    print(f"Resultados únicos: {len(rows)}\n")
    for i, row in enumerate(rows, 1):
        print(f"[{i}] OCID: {row.get('ocid','—')}")
        print(f"    Entidad:    {row.get('buyer','—')}")
        print(f"    Localidad:  {row.get('locality','—')}, {row.get('region','—')}")
        proveedor = row.get("suppliers") or "—"
        print(f"    Proveedor:  {proveedor[:120]}")
        titulo = row.get("title") or row.get("description") or "—"
        if isinstance(titulo, str):
            titulo = titulo[:120]
        print(f"    Título:     {titulo}")
        print(f"    Monto:      {fmt_money(row.get('amount'))}")
        print(f"    Tipo:       {row.get('internal_type','—')}")
        print(f"    Fecha:      {row.get('date','—')}")
        print()


def imprimir_resumen_entidades(rows: list) -> None:
    """Vista útil para periodismo: agregar por entidad."""
    if not rows:
        return
    por_entidad: dict[str, list] = {}
    for r in rows:
        por_entidad.setdefault(r.get("buyer", "—"), []).append(r)
    print("Resumen por entidad (n procesos, suma de montos):", file=sys.stderr)
    items = sorted(por_entidad.items(),
                   key=lambda kv: sum(float(r.get("amount") or 0) for r in kv[1]),
                   reverse=True)
    for buyer, group in items:
        suma = sum(float(r.get("amount") or 0) for r in group)
        print(f"  [{len(group):3d} procs, {fmt_money(suma):>20s}]  {buyer}",
              file=sys.stderr)
    print("", file=sys.stderr)


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--query", help="Palabra (UNA) buscada por la API en title/description")
    g.add_argument("--buyer", help="Palabra (UNA) buscada por la API en el nombre del buyer")
    p.add_argument("--year", type=int, required=True, help="Año (obligatorio en la API)")
    p.add_argument("--page", type=int, default=1, help="Página inicial si no usas --all")
    p.add_argument("--limit", type=int, default=10, help="Máx. filas si no usas --all")
    p.add_argument("--all", action="store_true",
                   help="Pagina hasta agotar y deduplica por OCID (puede tomar minutos)")
    p.add_argument("--filtro-buyer", help="Filtro local: substring en buyer (case-insensitive)")
    p.add_argument("--filtro-locality", help="Filtro local: substring en locality")
    p.add_argument("--filtro-supplier", help="Filtro local: substring en suppliers")
    p.add_argument("--save", action="store_true",
                   help="Guarda los resultados a research/compras-publicas/_busquedas/")
    p.add_argument("--save-name", help="Nombre del archivo de salida (default: derivado)")
    p.add_argument("--json", action="store_true", help="Imprime JSON en bruto en stdout")
    p.add_argument("--quiet", action="store_true", help="Sin mensajes de progreso")
    args = p.parse_args()

    sess = _session()
    rows = recolectar(
        sess, args.query, args.buyer, args.year,
        args.all, args.limit,
        args.filtro_buyer, args.filtro_locality, args.filtro_supplier,
        verbose=not args.quiet,
    )

    if args.save:
        out = Path("research/compras-publicas/_busquedas")
        out.mkdir(parents=True, exist_ok=True)
        if args.save_name:
            name = args.save_name
        else:
            base = (args.buyer or args.query or "busqueda").replace(" ", "-").lower()
            extra = []
            if args.filtro_buyer: extra.append("fb-" + args.filtro_buyer.replace(" ", "-").lower())
            if args.filtro_locality: extra.append("fl-" + args.filtro_locality.replace(" ", "-").lower())
            if args.filtro_supplier: extra.append("fs-" + args.filtro_supplier.replace(" ", "-").lower())
            extra_s = ("-" + "-".join(extra)) if extra else ""
            name = f"{base}-{args.year}{extra_s}.json"
        path = out / name
        path.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"# Guardado: {path} ({len(rows)} filas únicas)", file=sys.stderr)

    if args.json:
        json.dump(rows, sys.stdout, indent=2, ensure_ascii=False)
        print()
    else:
        imprimir_resumen_entidades(rows)
        imprimir_tabla(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
