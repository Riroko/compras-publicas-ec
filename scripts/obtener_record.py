#!/usr/bin/env python3
"""Detalle completo de un proceso por OCID (record).

Uso:
    python obtener_record.py --ocid ocds-5wno2w-xxxx
    python obtener_record.py --ocid ocds-... --output-dir research/compras-publicas

Guarda el JSON crudo en <output-dir>/<ocid>/record.json y un resumen
markdown en <output-dir>/<ocid>/resumen.md. Imprime el resumen en stdout.

El resumen extrae los campos OCDS pedidos para una investigación periodística:
entidad pública, proveedor(es) con RUC, monto contratado y documentos adjuntos.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlencode

import requests

# Windows console (cp1252) rompe con caracteres como → o emojis. Forzamos UTF-8.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

API = "https://datosabiertos.compraspublicas.gob.ec/PLATAFORMA/api/record"


def obtener(ocid: str) -> dict:
    r = requests.get(f"{API}?{urlencode({'ocid': ocid})}", timeout=30)
    r.raise_for_status()
    return r.json()


def _get(d: dict | None, *path, default=None):
    cur = d
    for p in path:
        if cur is None:
            return default
        if isinstance(cur, list):
            cur = cur[p] if isinstance(p, int) and 0 <= p < len(cur) else default
        else:
            cur = cur.get(p) if isinstance(cur, dict) else default
    return cur if cur is not None else default


def fmt_money(amount, currency="USD") -> str:
    if amount is None:
        return "—"
    try:
        return f"{currency} {float(amount):,.2f}"
    except (TypeError, ValueError):
        return str(amount)


def extraer(record: dict) -> dict:
    """Devuelve un dict con los campos clave para el resumen."""
    # Endpoint OCDS estándar: { records: [{ compiledRelease: {...} }] }
    rel = (
        _get(record, "records", 0, "compiledRelease")
        or _get(record, "releases", 0)
        or record
    )

    ocid = _get(rel, "ocid", default="—")
    buyer = _get(rel, "buyer", "name", default="—")
    buyer_id = _get(rel, "buyer", "id", default=None)

    tender_title = _get(rel, "tender", "title", default="—")
    tender_desc = _get(rel, "tender", "description", default="")
    tender_amount = _get(rel, "tender", "value", "amount")
    tender_currency = _get(rel, "tender", "value", "currency", default="USD")
    tender_status = _get(rel, "tender", "status", default="—")

    awards = _get(rel, "awards", default=[]) or []
    proveedores = []
    for a in awards:
        for s in (a.get("suppliers") or []):
            proveedores.append({
                "nombre": s.get("name", "—"),
                "ruc": _get(s, "identifier", "id") or s.get("id", "—"),
                "monto_award": _get(a, "value", "amount"),
                "currency": _get(a, "value", "currency", default="USD"),
                "status": a.get("status", "—"),
                "date": a.get("date", "—"),
            })

    contracts = _get(rel, "contracts", default=[]) or []
    contratos = []
    for c in contracts:
        contratos.append({
            "id": c.get("id", "—"),
            "title": c.get("title", "—"),
            "amount": _get(c, "value", "amount"),
            "currency": _get(c, "value", "currency", default="USD"),
            "period_start": _get(c, "period", "startDate"),
            "period_end": _get(c, "period", "endDate"),
            "status": c.get("status", "—"),
        })

    # Documentos vienen en varios sitios en OCDS. Recolectamos todos.
    docs: list[dict] = []
    for path in (
        ("planning", "documents"),
        ("tender", "documents"),
    ):
        ds = _get(rel, *path, default=[]) or []
        for d in ds:
            docs.append({**d, "_section": ".".join(path)})
    for a in awards:
        for d in (a.get("documents") or []):
            docs.append({**d, "_section": "awards.documents"})
    for c in contracts:
        for d in (c.get("documents") or []):
            docs.append({**d, "_section": "contracts.documents"})
        for impl in [c.get("implementation") or {}]:
            for d in (impl.get("documents") or []):
                docs.append({**d, "_section": "contracts.implementation.documents"})

    return {
        "ocid": ocid,
        "buyer": {"name": buyer, "id": buyer_id},
        "tender": {
            "title": tender_title,
            "description": tender_desc,
            "amount": tender_amount,
            "currency": tender_currency,
            "status": tender_status,
        },
        "proveedores": proveedores,
        "contratos": contratos,
        "documentos": docs,
    }


def render_md(s: dict) -> str:
    lines = []
    lines.append(f"# Proceso {s['ocid']}\n")
    lines.append("## Entidad pública\n")
    lines.append(f"- **Nombre:** {s['buyer']['name']}")
    if s["buyer"]["id"]:
        lines.append(f"- **ID:** {s['buyer']['id']}")
    lines.append("")
    lines.append("## Objeto de la contratación\n")
    lines.append(f"- **Título:** {s['tender']['title']}")
    if s["tender"]["description"]:
        lines.append(f"- **Descripción:** {s['tender']['description']}")
    lines.append(f"- **Estado:** {s['tender']['status']}")
    lines.append(f"- **Monto referencial:** {fmt_money(s['tender']['amount'], s['tender']['currency'])}")
    lines.append("")

    lines.append("## Proveedores adjudicados\n")
    if not s["proveedores"]:
        lines.append("_Sin adjudicaciones registradas._\n")
    else:
        lines.append("| Proveedor | RUC | Monto adjudicado | Estado | Fecha |")
        lines.append("|---|---|---|---|---|")
        for p in s["proveedores"]:
            lines.append(
                f"| {p['nombre']} | {p['ruc']} | "
                f"{fmt_money(p['monto_award'], p['currency'])} | "
                f"{p['status']} | {p['date']} |"
            )
        lines.append("")

    lines.append("## Contratos\n")
    if not s["contratos"]:
        lines.append("_Sin contratos registrados._\n")
    else:
        for c in s["contratos"]:
            lines.append(f"- **{c['id']}** — {c['title']} — "
                         f"{fmt_money(c['amount'], c['currency'])} "
                         f"({c['period_start']} → {c['period_end']}) [{c['status']}]")
        lines.append("")

    lines.append("## Documentos adjuntos\n")
    if not s["documentos"]:
        lines.append("_Sin documentos en el record._\n")
    else:
        for d in s["documentos"]:
            t = d.get("title") or d.get("documentType") or "documento"
            url = d.get("url") or "—"
            lines.append(f"- **[{d['_section']}]** {t} — {url}")
        lines.append("")

    return "\n".join(lines)


def imprimir_resumen(s: dict) -> None:
    print(render_md(s))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ocid", required=True)
    p.add_argument("--output-dir", default="research/compras-publicas",
                   help="Directorio raíz donde se crea <ocid>/")
    p.add_argument("--json", action="store_true", help="Imprime el JSON crudo")
    p.add_argument("--no-save", action="store_true", help="No escribe archivos")
    args = p.parse_args()

    record = obtener(args.ocid)
    if args.json:
        json.dump(record, sys.stdout, indent=2, ensure_ascii=False)
        print()
        return 0

    resumen = extraer(record)
    md = render_md(resumen)

    if not args.no_save:
        out = Path(args.output_dir) / args.ocid.replace("/", "_")
        out.mkdir(parents=True, exist_ok=True)
        (out / "record.json").write_text(
            json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        (out / "resumen.md").write_text(md, encoding="utf-8")
        (out / "extracto.json").write_text(
            json.dumps(resumen, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(f"# Guardado en: {out}\n", file=sys.stderr)

    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
