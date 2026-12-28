"""Lógica de negocio pura: sin Redis, sin red y sin estado compartido.

La usan igual la versión secuencial y los Workers; por eso una diferencia entre
ambas solo podría venir de la distribución, nunca del cálculo.
"""
import hashlib
import json
import xml.etree.ElementTree as ET

from app import config
from app.generator import NS_CPE, NS_SOAP, firma, money

MOD_SELLO = 2 ** 256
MOTIVOS = ("XML", "TOTALES", "FIRMA")   # causas de rechazo


def a_centimos(texto):
    """'123.45' -> 12345, sin pasar por float."""
    entero, decimales = texto.split(".")
    if len(decimales) != 2:
        raise ValueError(f"monto inválido: {texto}")
    return int(entero) * 100 + int(decimales)


def sello(xml, rondas=config.SIGN_ROUNDS):
    """SHA-256 encadenado: cada ronda depende de la anterior (carga de CPU)."""
    h = xml.encode()
    for _ in range(rondas):
        h = hashlib.sha256(h).digest()
    return int.from_bytes(h, "big")


def validar(xml):
    """Devuelve (motivo, ruc, venta, igv, total). motivo None = comprobante válido."""
    try:
        f = ET.fromstring(xml).find(f"{{{NS_SOAP}}}Body/{{{NS_CPE}}}factura")
        ruc = f.findtext("emisor/ruc")
        ident = f.findtext("identificacion/id")
        venta = igv = 0
        for d in f.iterfind("detalles/detalle"):
            base = (int(d.findtext("cantidad")) * a_centimos(d.findtext("valorUnitario"))
                    - a_centimos(d.findtext("descuento")))
            venta += base
            igv += (base * int(d.findtext("tasaIgv")) + 50) // 100   # igual que el generador
        declarado = tuple(a_centimos(f.findtext(f"totales/{c}"))
                          for c in ("valorVenta", "igv", "importeTotal"))
        firma_declarada = f.findtext("firma")
    except (ET.ParseError, AttributeError, TypeError, ValueError):
        return "XML", None, 0, 0, 0      # ilegible o incompleto: se rechaza, no tumba al Worker

    if declarado != (venta, igv, venta + igv):
        return "TOTALES", ruc, 0, 0, 0
    if firma_declarada != firma(ident, ruc, money(venta + igv)):
        return "FIRMA", ruc, 0, 0, 0
    return None, ruc, venta, igv, venta + igv


# ---------- Reducción ----------

def vacio():
    """Elemento neutro: combinar(vacio(), x) == x."""
    return {
        "procesados": 0, "validos": 0,
        "rechazados": {m: 0 for m in MOTIVOS},
        "valor_venta": 0, "igv": 0, "importe_total": 0,     # céntimos, solo válidos
        "por_emisor": {},                                   # ruc -> [cantidad, total]
        "suma_sellos": f"{0:064x}",
    }


def procesar_lote(xmls, rondas=config.SIGN_ROUNDS):
    """Map + reducción local: resume muchos comprobantes en un solo parcial."""
    r = vacio()
    sellos = 0
    for xml in xmls:
        r["procesados"] += 1
        sellos += sello(xml, rondas)     # también en los rechazados: costo uniforme
        motivo, ruc, venta, igv, total = validar(xml)
        if motivo:
            r["rechazados"][motivo] += 1
            continue
        r["validos"] += 1
        r["valor_venta"] += venta
        r["igv"] += igv
        r["importe_total"] += total
        e = r["por_emisor"].setdefault(ruc, [0, 0])
        e[0] += 1
        e[1] += total
    r["suma_sellos"] = f"{sellos % MOD_SELLO:064x}"
    return r


def combinar(a, b):
    """Suma dos parciales. Asociativa y conmutativa: no importa el orden de llegada."""
    r = {k: a[k] + b[k] for k in ("procesados", "validos", "valor_venta", "igv", "importe_total")}
    r["rechazados"] = {m: a["rechazados"][m] + b["rechazados"][m] for m in MOTIVOS}
    r["por_emisor"] = {ruc: list(v) for ruc, v in a["por_emisor"].items()}
    for ruc, (cantidad, total) in b["por_emisor"].items():
        e = r["por_emisor"].setdefault(ruc, [0, 0])
        e[0] += cantidad
        e[1] += total
    suma = (int(a["suma_sellos"], 16) + int(b["suma_sellos"], 16)) % MOD_SELLO
    r["suma_sellos"] = f"{suma:064x}"
    return r


def huella(consolidado):
    """SHA-256 del JSON canónico (claves ordenadas, sin espacios)."""
    canonico = json.dumps(consolidado, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonico.encode()).hexdigest()
