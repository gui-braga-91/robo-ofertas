"""
Integração com a Shopee Affiliate Open API (GraphQL).
⚠️ SÓ FUNCIONA depois que a Shopee liberar o acesso (App ID + Secret no .env).
Enquanto isso, use o robo_ofertas.py com links colados à mão.

O que faz:
    - busca ofertas (Get Offer List) e grava em ofertas.json pronto pro robô postar.

Uso:
    python shopee_api.py --buscar 10          # busca 10 ofertas (comissão alta)
    python shopee_api.py --buscar 10 --palavra "cozinha"
"""
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).parent
ENV = BASE.parent / "credenciais" / ".env"
OFERTAS = BASE / "ofertas.json"
ENDPOINT = "https://open-api.affiliate.shopee.com.br/graphql"


def carregar_env():
    dados = {}
    if not ENV.exists():
        sys.exit(f"[ERRO] Falta {ENV}. Copie .env.exemplo para .env e preencha.")
    for linha in ENV.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if linha and not linha.startswith("#") and "=" in linha:
            k, _, v = linha.partition("=")
            dados[k.strip()] = v.strip()
    return dados


def chamar_api(app_id, secret, payload_dict):
    """Assina e envia uma requisição GraphQL à Open API da Shopee."""
    payload = json.dumps(payload_dict, separators=(",", ":"))
    ts = int(time.time())
    base = f"{app_id}{ts}{payload}{secret}"
    sig = hashlib.sha256(base.encode()).hexdigest()
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"SHA256 Credential={app_id}, Timestamp={ts}, Signature={sig}",
    }
    req = urllib.request.Request(ENDPOINT, data=payload.encode(), headers=headers)
    with urllib.request.urlopen(req) as r:
        return json.load(r)


def get_offer_list(app_id, secret, limit=10, keyword="", sort_type=2):
    """sort_type: 1=mais recentes, 2=maior comissão."""
    kw = f'keyword: "{keyword}", ' if keyword else ""
    query = f"""{{
      shopeeOfferV2({kw}sortType: {sort_type}, page: 1, limit: {limit}) {{
        nodes {{ commissionRate imageUrl offerLink originalLink offerName }}
        pageInfo {{ page limit hasNextPage }}
      }}
    }}"""
    resp = chamar_api(app_id, secret, {"query": query})
    if "errors" in resp:
        sys.exit(f"[ERRO API] {resp['errors']}")
    return resp["data"]["shopeeOfferV2"]["nodes"]


def gerar_link_curto(app_id, secret, url_produto, sub_ids=None):
    """Converte um link de produto no seu link de afiliado curto (/sec/).
    Mutation generateShortLink confirmada na doc oficial."""
    subs = json.dumps(sub_ids) if sub_ids else "[]"
    query = ('mutation{generateShortLink(input:{originUrl:"%s",subIds:%s}){shortLink}}'
             % (url_produto, subs))
    resp = chamar_api(app_id, secret, {"query": query})
    if "errors" in resp:
        sys.exit(f"[ERRO API] {resp['errors']}")
    return resp["data"]["generateShortLink"]["shortLink"]


def para_ofertas_json(nodes):
    """Converte a resposta da API no formato que o robo_ofertas.py entende."""
    itens = []
    for n in nodes:
        itens.append({
            "nome": n.get("offerName", ""),
            "preco_por": "",  # a offer list não traz preço; preencher se usar product API
            "link_afiliado": n.get("offerLink") or n.get("originalLink", ""),
            "foto": n.get("imageUrl", ""),
            "comissao": n.get("commissionRate", ""),
            "loja": "Shopee",
            "enviada": False,
        })
    return itens


def main():
    if "--buscar" not in sys.argv:
        print(__doc__)
        return
    i = sys.argv.index("--buscar")
    limit = int(sys.argv[i + 1]) if len(sys.argv) > i + 1 else 10
    keyword = ""
    if "--palavra" in sys.argv:
        keyword = sys.argv[sys.argv.index("--palavra") + 1]

    env = carregar_env()
    app_id, secret = env.get("SHOPEE_APP_ID"), env.get("SHOPEE_APP_SECRET")
    if not app_id or not secret:
        sys.exit("[ERRO] SHOPEE_APP_ID / SHOPEE_APP_SECRET vazios no .env "
                 "(a Shopee ainda precisa liberar seu acesso à Open API).")

    nodes = get_offer_list(app_id, secret, limit, keyword)
    novas = para_ofertas_json(nodes)
    existentes = json.loads(OFERTAS.read_text(encoding="utf-8")) if OFERTAS.exists() else []
    OFERTAS.write_text(json.dumps(existentes + novas, ensure_ascii=False, indent=2),
                       encoding="utf-8")
    print(f"✅ {len(novas)} ofertas adicionadas em ofertas.json")


if __name__ == "__main__":
    main()
