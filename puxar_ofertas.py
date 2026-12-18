# -*- coding: utf-8 -*-
"""
Puxa ofertas da Shopee (por NICHO) + gera um GANCHO especifico de cada produto com o Gemini,
mira no publico da Gabi (maes/donas de casa/mulheres). Salva em robo-python/ofertas.json.
"""
import os, sys, time, hashlib, json, random, urllib.request, urllib.error, datetime
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = os.path.dirname(os.path.abspath(__file__))
ENV = os.path.join(BASE, "credenciais", ".env")
OUT = os.path.join(BASE, "robo-python", "ofertas.json")
HIST = os.path.join(BASE, "robo-python", "enviados-historico.json")  # links ja enviados (nunca repete)
GEMINI_ENV2 = os.path.join(BASE, "..", "YOUTUBE", "automacao", ".env")  # fallback da chave Gemini

# ---- NICHOS do publico da Gabi: feminino / mae / dona de casa / crianca / bebe ----
NICHOS = [
    # Publico feminino / dona de casa
    "roupa feminina", "maquiagem", "roupa de academia feminina",
    "utensilios de cozinha", "organizador de casa",
    "acessorio feminino", "calcado feminino",
    "cama mesa e banho", "beleza e cuidados", "bolsa feminina",
    # Criancas (0-12 anos)
    "roupa infantil menina", "roupa infantil menino", "roupa de bebe",
    "brinquedo infantil", "mochila escolar infantil",
    # Bebe / Mae gestante
    "fralda descartavel", "mamadeira", "chupeta", "carrinho de bebe",
    "produtos para amamentacao", "roupa para gestante",
    # Variedade feminina adicional
    "perfume feminino", "cuidados cabelo",
]
VARRER_TODOS = True        # True = varre TODAS as categorias; False = sorteia algumas
NICHOS_POR_RODADA = 3      # (usado so quando VARRER_TODOS = False)
PRODUTOS_POR_NICHO = 3     # quantos produtos de cada nicho (3 = 36 ofertas por rodada com 12 nichos)

# ---- Data de hoje (pra ligar/desligar modos sozinho, sem precisar lembrar) ----
HOJE = datetime.date.today()

# ---- MODO 10.10 — ativa ganchos de urgência para o dia D (sexta 10/10/2026) ----
MODO_1010 = False  # evento 10.10 passou

# ---- MODO 12.12 — gancho de urgência no FESTIVAL 12.12 (vespera 11/12 + dia 12/12) ----
# Liga/desliga SOZINHO pela data: nichos normais recebem ganchos "SÓ HOJE / menor preço do ano".
# Os nichos natalinos continuam com gancho de Natal (o 12.12 nao atropela o Natal).
MODO_1212 = datetime.date(2026, 12, 11) <= HOJE <= datetime.date(2026, 12, 12)

# ---- MODO DIA DAS CRIANÇAS — foco em roupa/brinquedo infantil (semana 07-12/10) ----
# Quando True: pega 6 ofertas de nichos infantis (vs 3 dos outros) + ganchos especiais
# Pra ligar: True na semana que leva ao dia 12/10
MODO_DIA_CRIANCAS = False  # DESLIGADO 12/10 - Dia das Crianças passou, ritmo normal

NICHOS_INFANTIS = ["roupa infantil", "brinquedo infantil"]
PRODUTOS_POR_NICHO_INFANTIL = 6  # usado só quando MODO_DIA_CRIANCAS = True

# ---- MODO NATAL — mescla ofertas natalinas com as normais (nov/dez) ----
# Quando True: adiciona nichos de natal (~10 ofertas a mais) + ganchos natalinos,
# SEM esquecer os nichos das mães/casa. Desligar depois do Natal.
MODO_NATAL = True

NICHOS_NATAL = [
    "arvore de natal", "decoracao natalina", "guirlanda de natal",
    "enfeite de natal", "pisca pisca natal", "papai noel decoracao",
    "presente de natal", "toalha de natal", "pijama de natal familia",
    "caneca de natal",
]
PRODUTOS_POR_NICHO_NATAL = 1  # 1 por nicho natal × 10 nichos = ~10 ofertas natalinas a mais

def load_env(path):
    d = {}
    if not os.path.exists(path):
        return d
    for line in open(path, encoding="utf-8"):
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        d[k.strip()] = v.strip()
    return d

cfg = load_env(ENV)
app_id = cfg.get("SHOPEE_APP_ID", "")
secret = cfg.get("SHOPEE_APP_SECRET", "")

# ---- GANCHOS por tipo de produto (mira no publico da Gabi: maes/mulheres/casa) ----
REGRAS = [
    (["infantil", "bebe", "bebê", "menino", "menina", "crianç", "crianc", "kids"],
     ["\U0001f476 Enxoval fofo e em conta!", "\U0001f9d2 Seu pequeno vai amar!",
      "\U0001f455 Conjuntinho lindo pra criançada!", "\U0001f380 Charme pros pequenos!"]),
    (["maquiagem", "batom", "base ", "corretivo", "rímel", "rimel", "pó ", "sombra",
      "skincare", "sérum", "serum", "hidratante", "perfume"],
     ["\U0001f484 Beleza que você merece!", "✨ Realce sua beleza gastando pouco!",
      "\U0001f48b Make novo em conta!"]),
    (["academia", "fitness", "legging", "top fitness", "treino", "esportiv"],
     ["\U0001f4aa Bora treinar com estilo!", "\U0001f3cb️‍♀️ Look fitness que motiva!",
      "\U0001f525 Arrase na academia!"]),
    (["organiz", "rack", "cabide", "cesto", "prateleira", "gaveteiro", "nicho"],
     ["\U0001f3e0 Casa organizada muda tudo!", "\U0001f5c2️ Organize com estilo!",
      "✨ Adeus bagunça!"]),
    (["cozinha", "panela", "mixer", "picador", "moedor", "batedor", "fogão", "utensil", "utensíl", "forma "],
     ["\U0001f373 Facilita demais na cozinha!", "\U0001f469‍\U0001f373 Sua cozinha merece isso!",
      "\U0001f52a Praticidade que economiza tempo!"]),
    (["cama", "lençol", "lencol", "toalha", "edredom", "cobertor", "banho", "enxoval"],
     ["\U0001f6cf️ Aconchego pra sua casa!", "\U0001f9fa Renove o enxoval em conta!",
      "✨ Conforto que você merece!"]),
    (["sapato", "sandalia", "sandália", "tênis", "tenis", "calçad", "calcad", "rasteir", "salto"],
     ["\U0001f460 Passo com estilo!", "\U0001f45f Conforto e estilo pros pés!",
      "✨ Seu look pede esse calçado!"]),
    (["bolsa", "carteira", "mochila", "necess"],
     ["\U0001f45c A bolsa que completa o look!", "✨ Estilo pra levar pra todo lado!"]),
    (["blusa", "camisa", "vestido", "cropped", "cacharrel", "saia", "calça fem", "conjunto fem",
      "moda fem", "roupa fem", "feminin"],
     ["\U0001f45a Renove o guarda-roupa gastando pouco!", "✨ Look novo sem pesar no bolso!",
      "\U0001f457 Arrase com essa peça!"]),
    (["brinco", "colar", "anel", "xuxinha", "acessório", "acessorio", "bijou", "pulseira", "presilha"],
     ["\U0001f48d Se joga nesse acessório!", "✨ Beleza que cabe no bolso!",
      "\U0001f496 Um toque de charme no look!"]),
    (["limpeza", "detergente", "esponja", "vassoura", "rodo", "pano"],
     ["\U0001f9fd Casa brilhando sem esforço!", "✨ Limpeza fácil e rápida!"]),
]
DEFAULT = ["\U0001f525 Achadinho imperdível!", "\U0001f60d Corre que é oferta!",
           "\U0001f4a5 Preço que vale a pena!"]

# Ganchos por NICHO (sinal limpo — sabemos qual categoria buscamos)
GANCHOS_POR_NICHO = {
    "roupa feminina": ["👚 Renove o guarda-roupa gastando pouco!", "✨ Look novo sem pesar no bolso!", "👗 Arrase com essa peça!"],
    "maquiagem": ["💄 Beleza que você merece!", "✨ Realce sua beleza gastando pouco!", "💋 Make novo em conta!"],
    "roupa de academia feminina": ["💪 Bora treinar com estilo!", "🏋️‍♀️ Look fitness que motiva!", "🔥 Arrase na academia!"],
    "utensilios de cozinha": ["🍳 Facilita demais na cozinha!", "👩‍🍳 Sua cozinha merece isso!", "🔪 Praticidade que economiza tempo!"],
    "organizador de casa": ["🏠 Casa organizada muda tudo!", "🗂️ Organize com estilo!", "✨ Adeus bagunça!"],
    "roupa infantil": ["👶 Enxoval fofo e em conta!", "🧒 Seu pequeno vai amar!", "👕 Conjuntinho lindo pra criançada!"],
    "brinquedo infantil": ["🧸 Diversão garantida pros pequenos!", "🎁 Presente que encanta a criançada!", "🚂 Alegria que cabe no bolso!"],
    "acessorio feminino": ["💍 Se joga nesse acessório!", "✨ Beleza que cabe no bolso!", "💖 Um toque de charme no look!"],
    "calcado feminino": ["👠 Passo com estilo!", "👟 Conforto e estilo pros pés!", "✨ Seu look pede esse calçado!"],
    "cama mesa e banho": ["🛏️ Aconchego pra sua casa!", "🧺 Renove o enxoval em conta!", "✨ Conforto que você merece!"],
    "beleza e cuidados": ["💆‍♀️ Cuide de você gastando pouco!", "✨ Autocuidado em conta!", "💖 Sua pele merece!"],
    "bolsa feminina": ["👜 A bolsa que completa o look!", "✨ Estilo pra levar pra todo lado!", "💼 Praticidade com charme!"],
}

GANCHOS_1010 = [
    "🔥 10.10 SHOPEE — SÓ HOJE!",
    "⏰ ÚLTIMAS HORAS! Preço 10.10",
    "💥 EVENTO 10.10 — corre que acaba!",
    "🎊 10.10 ao vivo! Garantiu, levou!",
    "🚨 OFERTA RELÂMPAGO 10.10",
    "⚡ 10.10 explodindo — não deixa passar!",
    "💎 Achadinho DO DIA 10.10!",
    "🛍️ Festival 10.10 — menor preço do ano!",
]

GANCHOS_1212 = [
    "🔥 12.12 — MENOR PREÇO DO ANO!",
    "⏰ FESTIVAL 12.12, só hoje esse preço!",
    "💥 12.12 ao vivo — corre que acaba!",
    "🚨 OFERTA RELÂMPAGO 12.12",
    "⚡ 12.12 explodindo, não deixa passar!",
    "💎 Achadinho DO DIA 12.12!",
    "🛍️ 12.12 Shopee — garantiu, levou!",
    "🎯 Preço 12.12 — última chance do ano!",
]

GANCHOS_DIA_CRIANCAS = [
    "🧸 Dia das Crianças chegando! Presente TOP",
    "🎁 Pros pequenos! Dia das Crianças 12/10",
    "👶 Presentão com desconto pra criançada!",
    "🚂 Dia das Crianças sem gastar muito!",
    "🎉 Garantiu agora, entrega antes do dia 12!",
    "💝 Dia das Crianças mega em conta!",
    "🧒 Pros filhos amarem — Dia das Crianças!",
    "🌟 Presente CERTO pro Dia das Crianças!",
]

GANCHOS_NATAL = [
    "🎄 Natal chegando! Garante já!",
    "🎅 Deixa a casa no clima de Natal!",
    "✨ Decoração de Natal em conta!",
    "🎁 Presente de Natal perfeito!",
    "🔔 Natal mágico sem gastar muito!",
    "⭐ Prepare o Natal da família!",
    "🎄 Entrega antes do Natal — corre!",
    "❤️ Natal mais lindo e barato!",
]

def gancho(nome, nicho=""):
    # 0a) MODO 10.10 tem prioridade MAX quando ligado
    if MODO_1010:
        return random.choice(GANCHOS_1010)
    # 0b) MODO DIA DAS CRIANÇAS — só pra nichos infantis
    if MODO_DIA_CRIANCAS and nicho in NICHOS_INFANTIS:
        return random.choice(GANCHOS_DIA_CRIANCAS)
    # 0c) MODO NATAL — só pra nichos natalinos (Natal manda, nem no 12.12 some)
    if MODO_NATAL and nicho in NICHOS_NATAL:
        return random.choice(GANCHOS_NATAL)
    # 0d) MODO 12.12 — urgência pros nichos NÃO-natalinos no festival 12.12
    if MODO_1212:
        return random.choice(GANCHOS_1212)
    # 1) o NICHO que buscamos (sinal limpo) tem prioridade
    if nicho in GANCHOS_POR_NICHO:
        return random.choice(GANCHOS_POR_NICHO[nicho])
    # 2) fallback: palavras do nome do produto
    n = (nome or "").lower()
    for chaves, frases in REGRAS:
        if any(k in n for k in chaves):
            return random.choice(frases)
    return random.choice(DEFAULT)

SHOPEE = "https://open-api.affiliate.shopee.com.br/graphql"

def shopee_query(keyword, limit, page=None):
    # Rotacao aleatoria entre paginas 1-3: traz variedade sem perder qualidade dos top vendidos
    if page is None:
        page = random.randint(1, 3)
    q = ('query{productOfferV2(keyword:"%s",page:%d,limit:%d,sortType:2){nodes{'
         'productName price priceDiscountRate imageUrl offerLink shopName '
         'commissionRate ratingStar sales}}}' % (keyword, page, limit))
    payload = json.dumps({"query": q})
    ts = int(time.time())
    sign = hashlib.sha256((app_id + str(ts) + payload + secret).encode()).hexdigest()
    auth = "SHA256 Credential=%s, Timestamp=%d, Signature=%s" % (app_id, ts, sign)
    req = urllib.request.Request(SHOPEE, data=payload.encode(),
        headers={"Content-Type": "application/json", "Authorization": auth})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            resp = json.load(r)
        return (resp.get("data") or {}).get("productOfferV2", {}).get("nodes") or []
    except Exception as e:
        print("  [erro shopee %s]" % keyword, e)
        return []

def gancho_gemini(nome):
    if not gem_key:
        return ""
    prompt = ("Voce e copywriter de um grupo de ofertas no WhatsApp cujo publico sao MAES, "
              "donas de casa e mulheres. Crie UMA frase curta e chamativa (no maximo 8 palavras) "
              "com 1 emoji no inicio, destacando o beneficio/uso do produto abaixo pra esse publico. "
              "Nao use aspas, nao explique, responda SO a frase.\nProduto: " + nome)
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]})
    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent?key=" + gem_key
    req = urllib.request.Request(url, data=body.encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            j = json.load(r)
        return j["candidates"][0]["content"]["parts"][0]["text"].strip().strip('"')
    except Exception as e:
        print("  [erro gemini]", e)
        return ""

# Carrega o historico de links JA enviados (pra nao repetir oferta)
# Compatibilidade: aceita formato antigo (lista de strings) e novo (lista de objetos {link, nome, nicho, data})
def load_hist():
    try:
        raw = json.load(open(HIST, encoding="utf-8"))
        return set(x["link"] if isinstance(x, dict) else x for x in raw)
    except Exception:
        return set()
enviados = load_hist()
print("Historico: %d ofertas ja enviadas (serao puladas)\n" % len(enviados))

ofertas = []
if VARRER_TODOS:
    nichos = NICHOS[:]
    random.shuffle(nichos)  # embaralha a ordem so pra variar
else:
    nichos = random.sample(NICHOS, min(NICHOS_POR_RODADA, len(NICHOS)))
# MODO NATAL: adiciona os nichos natalinos à varredura (mescla com os normais)
if MODO_NATAL:
    nichos = nichos + NICHOS_NATAL
print("Varrendo %d nichos:" % len(nichos), ", ".join(nichos), "\n")
for nicho in nichos:
    # Nichos infantis puxam mais no MODO_DIA_CRIANCAS; natalinos puxam PRODUTOS_POR_NICHO_NATAL
    if MODO_DIA_CRIANCAS and nicho in NICHOS_INFANTIS:
        limit = PRODUTOS_POR_NICHO_INFANTIL
    elif MODO_NATAL and nicho in NICHOS_NATAL:
        limit = PRODUTOS_POR_NICHO_NATAL
    else:
        limit = PRODUTOS_POR_NICHO
    for n in shopee_query(nicho, limit):
        nome = n.get("productName", "")
        disc = n.get("priceDiscountRate") or 0
        try:
            preco_por = float(n.get("price"))
            preco_de = round(preco_por / (1 - disc/100.0), 2) if disc else ""
        except Exception:
            preco_por, preco_de = n.get("price"), ""
        link = n.get("offerLink", "")
        # PULA ofertas que ja foram enviadas antes (historico permanente)
        if link and link in enviados:
            continue
        ch = gancho(nome, nicho)
        ofertas.append({
            "chamada": ch,
            "nome": nome,
            "preco_de": preco_de,
            "preco_por": preco_por,
            "link_afiliado": link,
            "foto": n.get("imageUrl", ""),
            "loja": n.get("shopName", ""),
            "obs": ("%.0f%% OFF" % disc) if disc else "",
            "nicho": nicho,                                   # pra priorizar infantil no Dia das Criancas
            "infantil": nicho in NICHOS_INFANTIS,             # flag de prioridade
            "natal": nicho in NICHOS_NATAL,                   # flag de prioridade natalina
            "enviada": False,
        })
        print("  * [%s] %s\n    gancho: %s\n" % (nicho, nome[:45], ch))

json.dump(ofertas, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("Salvo %d ofertas NOVAS em ofertas.json (ja filtrou %d repetidas)" % (len(ofertas), len(enviados)))
