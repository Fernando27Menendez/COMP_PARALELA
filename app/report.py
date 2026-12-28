"""PDF con el consolidado de la última corrida."""
from fpdf import FPDF

from app.generator import money


def crear_pdf(estado):
    c = estado["consolidado"]
    pdf = FPDF()
    pdf.add_page()

    def titulo(texto):
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, texto, new_x="LMARGIN", new_y="NEXT")

    def fila(*celdas):
        pdf.set_font("Helvetica", size=9)
        for texto in celdas:
            pdf.cell(190 / len(celdas), 5.5, str(texto), border=1)
        pdf.ln()

    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 10, "Consolidado de comprobantes electrónicos", new_x="LMARGIN", new_y="NEXT")
    fila("Lote", estado["lote"])
    fila("Comprobantes / tareas", f"{estado['n']} / {estado['tareas']}")
    fila("Tiempo (s)", estado["segundos"])

    titulo("Resultado")
    fila("Procesados", c["procesados"])
    fila("Válidos", c["validos"])
    for motivo, cantidad in c["rechazados"].items():
        fila(f"Rechazados por {motivo}", cantidad)
    fila("Valor de venta (PEN)", money(c["valor_venta"]))
    fila("IGV (PEN)", money(c["igv"]))
    fila("Importe total (PEN)", money(c["importe_total"]))

    titulo("Huella SHA-256 del consolidado")
    pdf.set_font("Courier", size=9)
    pdf.cell(0, 6, estado["huella"], new_x="LMARGIN", new_y="NEXT")

    titulo("Tareas por Worker")
    for worker, w in estado["workers"].items():
        fila(worker, w["tareas"])

    titulo("Total por emisor")
    fila("RUC", "Comprobantes válidos", "Importe total (PEN)")
    for ruc, (cantidad, total) in sorted(c["por_emisor"].items()):
        fila(ruc, cantidad, money(total))
    return bytes(pdf.output())
