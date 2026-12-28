"""Generador determinista de comprobantes electrónicos (facturas SUNAT) en XML/SOAP simulados.

Uso:  python -m app.generator --n 20000 --seed 42 --out data/
"""
import argparse
import hashlib
import os
import random

from app import config

NS_SOAP = "http://schemas.xmlsoap.org/soap/envelope/"
NS_CPE = "http://pcd.edu.pe/cpe/v1"
IGV_RATES = (18, 18, 18, 0)   # % de IGV (0 % = operación exonerada, ~25 % de líneas)
NUM_EMISORES = 50
TIPO_FACTURA = "01"           # catálogo SUNAT: 01 = factura


def digito_verificador(base10):
    """Dígito verificador del RUC (módulo 11, pesos de SUNAT)."""
    pesos = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
    s = sum(int(d) * p for d, p in zip(base10, pesos))
    r = 11 - (s % 11)
    return 0 if r == 10 else 1 if r == 11 else r


def ruc_emisor(k):
    base = f"20{51_000_000 + k * 7_919:08d}"      # 10 dígitos: 20 + 8
    return base + str(digito_verificador(base))   # 11 dígitos


def money(cents):
    """Entero en céntimos -> texto con 2 decimales (sin usar float)."""
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}{cents // 100}.{cents % 100:02d}"


def firma(ident, ruc, total):
    return hashlib.sha256(f"{ident}|{ruc}|{total}".encode()).hexdigest()


def make_document(i, seed=config.SEED, invalid_ratio=config.INVALID_RATIO):
    rng = random.Random(seed * 1_000_003 + i)   # RNG propio por comprobante
    ruc = ruc_emisor(rng.randrange(NUM_EMISORES))
    serie = f"F{rng.randint(1, 5):03d}"
    correlativo = i + 1
    ident = f"{ruc}-{TIPO_FACTURA}-{serie}-{correlativo:08d}"
    fecha = f"2026-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"

    valor_venta = igv = 0
    lines = []
    for _ in range(rng.randint(1, 8)):
        qty = rng.randint(1, 20)
        price = rng.randint(50, 80_000)                 # céntimos
        desc = rng.choice((0, 0, 0, rng.randint(0, price // 10)))
        rate = rng.choice(IGV_RATES)
        base = qty * price - desc
        valor_venta += base
        igv += (base * rate + 50) // 100                # redondeo entero
        lines.append(
            f"<detalle><codigo>P{rng.randint(1, 9999):04d}</codigo><cantidad>{qty}</cantidad>"
            f"<valorUnitario>{money(price)}</valorUnitario><descuento>{money(desc)}</descuento>"
            f"<tasaIgv>{rate}</tasaIgv></detalle>"
        )
    total = valor_venta + igv
    declared_total = total
    sig = firma(ident, ruc, money(total))

    # Comprobantes con errores (deterministas)
    if rng.random() < invalid_ratio:
        if rng.random() < 0.5:
            declared_total = total + rng.randint(1, 500)        # totales no cuadran
            sig = firma(ident, ruc, money(declared_total))
        else:
            sig = hashlib.sha256(sig.encode()).hexdigest()     # firma alterada

    return (
        f'<soapenv:Envelope xmlns:soapenv="{NS_SOAP}" xmlns:cpe="{NS_CPE}"><soapenv:Header/>'
        f'<soapenv:Body><cpe:factura version="2.1">'
        f"<emisor><ruc>{ruc}</ruc><razonSocial>EMPRESA {ruc[2:10]} S.A.C.</razonSocial></emisor>"
        f"<identificacion><id>{ident}</id><tipo>{TIPO_FACTURA}</tipo><serie>{serie}</serie>"
        f"<correlativo>{correlativo:08d}</correlativo><fechaEmision>{fecha}</fechaEmision>"
        f"<moneda>PEN</moneda></identificacion>"
        f"<totales><valorVenta>{money(valor_venta)}</valorVenta><igv>{money(igv)}</igv>"
        f"<importeTotal>{money(declared_total)}</importeTotal></totales>"
        f"<detalles>{''.join(lines)}</detalles><firma>{sig}</firma>"
        f"</cpe:factura></soapenv:Body></soapenv:Envelope>"
    )


def generate_batch(n, seed=config.SEED, invalid_ratio=config.INVALID_RATIO):
    return [make_document(i, seed, invalid_ratio) for i in range(n)]


def load_dir(path):
    files = sorted(f for f in os.listdir(path) if f.endswith(".xml"))
    out = []
    for f in files:
        with open(os.path.join(path, f), encoding="utf-8") as fh:
            out.append(fh.read())
    return out


def main():
    ap = argparse.ArgumentParser(description="Genera comprobantes electrónicos XML/SOAP simulados")
    ap.add_argument("--n", type=int, default=config.NUM_TASKS)
    ap.add_argument("--seed", type=int, default=config.SEED)
    ap.add_argument("--invalid-ratio", type=float, default=config.INVALID_RATIO)
    ap.add_argument("--out", default="data")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for i in range(a.n):
        with open(os.path.join(a.out, f"comprobante_{i:06d}.xml"), "w", encoding="utf-8") as fh:
            fh.write(make_document(i, a.seed, a.invalid_ratio))
    print(f"{a.n} comprobantes escritos en {a.out}/")


if __name__ == "__main__":
    main()
