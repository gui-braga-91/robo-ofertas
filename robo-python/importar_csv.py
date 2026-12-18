"""
Importa o CSV de "Link em Massa" da Shopee (Oferta de Produto -> Obter Link)
e converte pro ofertas.json, pronto pro robo_ofertas.py postar no Telegram.

Não precisa da Open API — funciona com o CSV que a Shopee deixa você baixar hoje.

Uso:
    python importar_csv.py                 # procura o 1º .csv na pasta 'csv'
    python importar_csv.py arquivo.csv     # usa um CSV específico
"""
import csv
import json
import sys
from pathlib import Path

BASE = Path(__file__).parent
CSV_DIR = BASE / "csv"
OFERTAS = BASE / "ofertas.json"

# Cabeçalhos possíveis (a Shopee às vezes muda os nomes/idioma das colunas).
COLS = {
    "link": ["offer link", "link", "link de afiliado", "affiliate link", "short link"],
    "nome": ["product name", "offer name", "nome", "nome do produto", "product"],
    "preco": ["price", "preço", "preco", "sale price", "valor"],
    "foto": ["image", "image link", "imagem", "image url", "picture"],
    "loja": ["shop name", "loja", "store", "seller"],
}


def achar_coluna(cabecalhos, candidatos):
    """Acha o nome real da coluna comparando (sem caixa/acentos aproximados)."""
    baixos = {h.strip().lower(): h for h in cabecalhos}
    for c in candidatos:
        if c in baixos:
            return baixos[c]
    # tentativa parcial (contém)
    for chave, real in baixos.items():
        if any(c in chave for c in candidatos):
            return real
    return None


def importar(caminho):
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        # detecta separador (vírgula ou ponto-e-vírgula)
        amostra = f.read(2048)
        f.seek(0)
        sep = ";" if amostra.count(";") > amostra.count(",") else ","
        leitor = csv.DictReader(f, delimiter=sep)
        cabec = leitor.fieldnames or []
        mapa = {k: achar_coluna(cabec, v) for k, v in COLS.items()}
        if not mapa["link"]:
            sys.exit(f"[ERRO] Não achei a coluna de link. Colunas do CSV: {cabec}")

        itens = []
        for linha in leitor:
            link = (linha.get(mapa["link"]) or "").strip()
            if not link:
                continue
            itens.append({
                "nome": (linha.get(mapa["nome"]) or "").strip() if mapa["nome"] else "",
                "preco_por": (linha.get(mapa["preco"]) or "").strip() if mapa["preco"] else "",
                "link_afiliado": link,
                "foto": (linha.get(mapa["foto"]) or "").strip() if mapa["foto"] else "",
                "loja": (linha.get(mapa["loja"]) or "").strip() if mapa["loja"] else "Shopee",
                "enviada": False,
            })
    return itens, mapa


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    if len(sys.argv) > 1:
        caminho = Path(sys.argv[1])
    else:
        CSV_DIR.mkdir(exist_ok=True)
        csvs = sorted(CSV_DIR.glob("*.csv"))
        if not csvs:
            sys.exit(f"[ERRO] Coloque o CSV da Shopee na pasta: {CSV_DIR}")
        caminho = csvs[0]

    itens, mapa = importar(caminho)
    print(f"Colunas detectadas: {mapa}")
    existentes = json.loads(OFERTAS.read_text(encoding="utf-8")) if OFERTAS.exists() else []
    # evita duplicar pelo link
    ja = {o.get("link_afiliado") for o in existentes}
    novos = [i for i in itens if i["link_afiliado"] not in ja]
    OFERTAS.write_text(json.dumps(existentes + novos, ensure_ascii=False, indent=2),
                       encoding="utf-8")
    print(f"✅ {len(novos)} ofertas importadas de {caminho.name} (ignoradas {len(itens)-len(novos)} repetidas).")


if __name__ == "__main__":
    main()
