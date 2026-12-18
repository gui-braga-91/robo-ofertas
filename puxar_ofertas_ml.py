# -*- coding: utf-8 -*-
"""
Puxa ofertas do MERCADO LIVRE (por NICHO), monta o link de afiliado no padrao
/p/MLB...?matt_word=TAG&matt_tool=TOOL e APPENDA em robo-python/ofertas.json
(mesma fila do Shopee).

Como busca (v2 — 04/11/2026, a busca publica /sites/MLB/search foi fechada pelo ML):
  1. token via client_credentials (ML_CLIENT_ID/ML_CLIENT_SECRET do credenciais/.env)
  2. nicho -> categoria  (/sites/MLB/domain_discovery/search)
  3. categoria -> MAIS VENDIDOS (/highlights/MLB/category/{cat})
  4. produto -> preco de/por (/products/{id}/items)  -> filtra desconto minimo

Uso:  python puxar_ofertas_ml.py           (grava na fila)
      python puxar_ofertas_ml.py --teste   (so mostra, NAO grava)

Tag de afiliado: SUA_TAG_AQUI | matt_tool: 22161553 (conta da Gabriela)
"""
import os, sys, json, random, urllib.request, urllib.parse, urllib.error, time

MODO_TESTE = "--teste" in sys.argv
# Teto de ofertas ML por rodada. O puxar_ofertas.py (Shopee) RECRIA a fila a cada rodada
# e o robo sorteia entre as pendentes -> sem teto o ML dominaria o grupo.
# Uso: --max 8  (0 = sem teto)
MAX_POR_RODADA = 5
if "--max" in sys.argv:
    MAX_POR_RODADA = int(sys.argv[sys.argv.index("--max") + 1])

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "robo-python", "ofertas.json")
HIST = os.path.join(BASE, "robo-python", "enviados-historico.json")

# ---- Config de afiliado ML ----
AFF_TAG = "SUA_TAG_AQUI"
AFF_TOOL = "22161553"

# ---- Nichos ML (pega os da Gabi + ELETRONICOS/ELETRODOMESTICOS novos) ----
NICHOS = [
    # Casa / utilidade / cozinha (ML tem muito desconto)
    "air fryer", "cafeteira", "liquidificador", "ventilador",
    "aspirador robo", "panela eletrica", "batedeira", "sanduicheira",
    "jogo de panelas", "organizador de closet", "cesto de roupa",
    "faqueiro", "ferro de passar",
    # Eletronico (ticket medio + alta demanda)
    "fone bluetooth", "smartwatch", "caixa de som bluetooth",
    "carregador rapido", "mouse gamer", "suporte celular",
    # Feminino / beleza (compat com publico Gabi)
    "maquiagem", "perfume feminino", "secador de cabelo",
    "prancha cabelo", "cuidados cabelo",
    # Mae / bebe
    "fralda descartavel", "mamadeira", "carrinho de bebe",
    "brinquedo educativo",
    # Natal (mescla com Shopee)
    "decoracao natalina", "presente de natal", "pisca pisca natal",
]
PRODUTOS_POR_NICHO = 2        # 2 x 31 = ~62 brutos antes dos filtros
DESCONTO_MINIMO = 20          # soh entra se tiver >= 20% off
TOP_MAIS_VENDIDOS = 15        # olha so os N primeiros mais vendidos da categoria
# (a API nova nao devolve qtd vendida nem nota -> "estar no top mais vendidos" substitui
#  os antigos filtros VENDAS_MINIMAS / RATING_MINIMO)

# ---- Ganchos (seguindo tom do puxar_ofertas.py) ----
GANCHOS_ML = [
    "🧡 Oferta imperdivel no Mercado Livre!",
    "💥 Caiu o preco, corre!",
    "🛒 Achadinho ML do dia!",
    "🔥 Cupom + Pix, aproveita!",
    "✨ Preco que vale a pena!",
    "🚀 Entrega rapida FULL!",
    "💰 Economia de verdade!",
    "⭐ Mais vendido com desconto!",
]

GANCHOS_POR_NICHO = {
    "air fryer": "🍟 Comida crocante sem oleo!",
    "cafeteira": "☕ Cafe fresquinho todo dia!",
    "liquidificador": "🥤 Vitamina e suco na hora!",
    "ventilador": "🌬️ Alivia esse calor!",
    "aspirador robo": "🤖 Faxina sozinho!",
    "panela eletrica": "🍲 Jantar prontinho!",
    "fone bluetooth": "🎧 Som top sem fio!",
    "smartwatch": "⌚ Relogio inteligente barato!",
    "caixa de som bluetooth": "🔊 Festa onde quiser!",
    "maquiagem": "💄 Make nova sem gastar muito!",
    "perfume feminino": "🌸 Cheirinho irresistivel!",
    "secador de cabelo": "💁 Cabelo de salao em casa!",
    "fralda descartavel": "👶 Economia pro bebe!",
    "decoracao natalina": "🎄 Natal com estilo!",
    "presente de natal": "🎁 Presente certeiro!",
}

def gancho(nome, nicho=""):
    if nicho in GANCHOS_POR_NICHO:
        return GANCHOS_POR_NICHO[nicho]
    return random.choice(GANCHOS_ML)

# ---- Monta link de afiliado ML ----
def link_afiliado(product_id):
    base = f"https://www.mercadolivre.com.br/p/{product_id}"
    return f"{base}?matt_word={AFF_TAG}&matt_tool={AFF_TOOL}&forceInApp=true"

# ---- Credenciais + token (client_credentials, vale 6h) ----
API = "https://api.mercadolibre.com"

def ler_env():
    env = {}
    try:
        for linha in open(os.path.join(BASE, "credenciais", ".env"), encoding="utf-8"):
            linha = linha.strip()
            if linha and not linha.startswith("#") and "=" in linha:
                k, v = linha.split("=", 1)
                env[k.strip()] = v.strip()
    except FileNotFoundError:
        pass
    return env

def pegar_token():
    env = ler_env()
    cid, sec = env.get("ML_CLIENT_ID"), env.get("ML_CLIENT_SECRET")
    if not cid or not sec:
        print("[ERRO] Falta ML_CLIENT_ID / ML_CLIENT_SECRET em credenciais/.env")
        sys.exit(1)
    data = urllib.parse.urlencode({"grant_type": "client_credentials",
                                   "client_id": cid, "client_secret": sec}).encode()
    req = urllib.request.Request(f"{API}/oauth/token", data=data, headers={
        "Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)["access_token"]
    except urllib.error.HTTPError as e:
        print(f"[ERRO] token ML recusado ({e.code}): {e.read()[:200]!r}")
        sys.exit(1)

TOKEN = None

def ml_get(path):
    req = urllib.request.Request(API + path, headers={
        "Authorization": f"Bearer {TOKEN}", "Accept": "application/json",
        "User-Agent": "achadinhos-bot/2.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code not in (404,):
            print(f"  [erro ML {e.code}] {path.split('?')[0]}")
        return None
    except Exception as e:
        print(f"  [erro ML] {path.split('?')[0]}: {e}")
        return None

def categoria_do_nicho(nicho):
    d = ml_get(f"/sites/MLB/domain_discovery/search?limit=1&q={urllib.parse.quote(nicho)}")
    return (d[0]["category_id"], d[0].get("domain_id")) if d else (None, None)

def mais_vendidos(cat):
    h = ml_get(f"/highlights/MLB/category/{cat}") or {}
    return [c["id"] for c in h.get("content", []) if c.get("type") == "PRODUCT"][:TOP_MAIS_VENDIDOS]

def melhor_oferta(product_id):
    """Entre os vendedores do produto, pega o de MAIOR desconto real."""
    r = ml_get(f"/products/{product_id}/items") or {}
    melhor = None
    for it in r.get("results", []):
        por, de = it.get("price"), it.get("original_price")
        if not por or not de or de <= por:
            continue
        desc = round((1 - por / de) * 100)
        if not melhor or desc > melhor["desc"]:
            melhor = {"por": por, "de": de, "desc": desc,
                      "frete": bool((it.get("shipping") or {}).get("free_shipping")),
                      "full": (it.get("shipping") or {}).get("logistic_type") == "fulfillment"}
    return melhor

# ---- Historico (pra nao repetir) ----
def load_hist():
    try:
        raw = json.load(open(HIST, encoding="utf-8"))
        return set(x["link"] if isinstance(x, dict) else x for x in raw)
    except Exception:
        return set()

# ---- Carrega ofertas ja na fila (pra nao sobrescrever Shopee) ----
def load_fila():
    try:
        return json.load(open(OUT, encoding="utf-8"))
    except Exception:
        return []

enviados = load_hist()
fila = load_fila()
links_na_fila = set(x.get("link_afiliado", "") for x in fila)
print(f"Historico: {len(enviados)} ofertas ja enviadas (serao puladas)")
print(f"Fila atual: {len(fila)} ofertas pendentes (nao sobrescrever)\n")

nichos = NICHOS[:]
random.shuffle(nichos)
print(f"Varrendo {len(nichos)} nichos ML: {', '.join(nichos)}\n")

TOKEN = pegar_token()
print("Token ML ok.\n")

# NOTA (dez/2026): o ML fechou TODO acesso a PRECO pro token de app (403 PolicyAgent) e
# a pagina publica tambem (serve pagina-muro pra robo). Entao as ofertas ML vao SEM preco:
# nome + foto + link de afiliado + "ver preco no link". Usamos os MAIS VENDIDOS de cada
# categoria (highlights, que ainda responde). Se o ML reabrir o preco, basta voltar a usar
# melhor_oferta() (continua no arquivo). Nada de inventar preco.
novas = []
cats_vistas = set()
por_nicho = 1 if MAX_POR_RODADA else PRODUTOS_POR_NICHO   # com teto: 1 por nicho = mais variedade
for nicho in nichos:
    if MAX_POR_RODADA and len(novas) >= MAX_POR_RODADA:
        break
    cat, dominio = categoria_do_nicho(nicho)
    if not cat:
        print(f"  [{nicho}] sem categoria, pulando")
        continue
    if cat in cats_vistas:          # 2 nichos que caem na mesma categoria -> nao repete
        continue
    cats_vistas.add(cat)

    aprovadas_do_nicho = 0
    for pos, pid in enumerate(mais_vendidos(cat), 1):
        if aprovadas_do_nicho >= por_nicho:
            break
        link = link_afiliado(pid)
        if link in enviados or link in links_na_fila:   # dedup historico + fila
            continue

        prod = ml_get(f"/products/{pid}")
        time.sleep(0.2)
        if not prod:
            continue
        # categoria do ML eh larga (faqueiro -> veio Aperol): exige mesmo TIPO de produto
        if dominio and prod.get("domain_id") and prod["domain_id"] != dominio:
            continue
        nome = prod.get("name", "")
        if "feminino" in nicho and "masculin" in nome.lower():
            continue
        fotos = prod.get("pictures") or []
        foto = fotos[0].get("url", "") if fotos else ""
        if not nome or not foto:
            continue
        if foto.startswith("http://"):
            foto = "https://" + foto[7:]  # WhatsApp prefere https

        ch = gancho(nome, nicho)
        item_out = {
            "chamada": ch,
            "nome": nome,
            "preco_de": "",           # ML bloqueou preco -> vai sem de/por
            "preco_por": "",
            "preco_texto": "👉 Ver o preço no link 👇",   # linha no lugar do preco
            "link_afiliado": link,
            "foto": foto,
            "loja": "Mercado Livre",
            "obs": f"🔝 Top {pos} mais vendidos do Mercado Livre",
            "nicho": nicho,
            "fonte": "ml",            # <-- marca a origem (robo mistura shopee + ml)
            "vendas": f"top {pos} mais vendidos",
            "natal": "natal" in nicho,        # entra no balanceamento de Natal do enviar.js
            "infantil": nicho in ("brinquedo educativo", "mamadeira", "carrinho de bebe", "fralda descartavel"),
            "enviada": False,
        }
        novas.append(item_out)
        links_na_fila.add(link)
        aprovadas_do_nicho += 1
        print(f"  * [{nicho}] {nome[:50]}  |  top {pos} mais vendidos\n    gancho: {ch}")
    time.sleep(0.3)

if MODO_TESTE:
    print(f"\n[--teste] {len(novas)} ofertas encontradas. NADA gravado na fila.")
    sys.exit(0)

# APPENDA na fila existente (nao sobrescreve o que Shopee pos)
fila.extend(novas)
json.dump(fila, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print(f"\nSalvo {len(novas)} ofertas NOVAS do ML (fila total: {len(fila)})")
