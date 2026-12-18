import os, time, hashlib, json, urllib.request, urllib.error

ENV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "credenciais", ".env")
cfg = {}
for line in open(ENV, encoding="utf-8"):
    s = line.strip()
    if not s or s.startswith("#") or "=" not in s:
        continue
    k, v = s.split("=", 1)
    cfg[k.strip()] = v.strip()

app_id = cfg.get("SHOPEE_APP_ID", "")
secret = cfg.get("SHOPEE_APP_SECRET", "")
if not app_id or not secret:
    print("ERRO: SHOPEE_APP_ID ou SHOPEE_APP_SECRET vazio no .env")
    raise SystemExit
print("App ID: %s...%s | secret carregado (len=%d)" % (app_id[:4], app_id[-2:], len(secret)))

ENDPOINT = "https://open-api.affiliate.shopee.com.br/graphql"

# Query de teste: puxar 3 ofertas (Get Offer List)
query = ("query{shopeeOfferV2(page:1,limit:3){nodes{offerName commissionRate "
         "imageUrl offerLink originalLink} pageInfo{page limit hasNextPage}}}")
payload = json.dumps({"query": query})

ts = int(time.time())
base = app_id + str(ts) + payload + secret
signature = hashlib.sha256(base.encode()).hexdigest()
auth = "SHA256 Credential=%s, Timestamp=%d, Signature=%s" % (app_id, ts, signature)

req = urllib.request.Request(
    ENDPOINT, data=payload.encode(),
    headers={"Content-Type": "application/json", "Authorization": auth})
try:
    with urllib.request.urlopen(req, timeout=60) as r:
        resp = json.load(r)
    print("\n=== RESPOSTA ===")
    if resp.get("errors"):
        print("ERROS:", json.dumps(resp["errors"], ensure_ascii=False, indent=2)[:600])
    data = (resp.get("data") or {}).get("shopeeOfferV2") or {}
    nodes = data.get("nodes") or []
    if nodes:
        print("OK! Puxou %d ofertas:" % len(nodes))
        for n in nodes:
            print("  - %s | comissao %s | %s" % (
                (n.get("offerName") or "?")[:40], n.get("commissionRate"), n.get("offerLink")))
    else:
        print("Sem ofertas na resposta. Bruto:", json.dumps(resp, ensure_ascii=False)[:500])
except urllib.error.HTTPError as e:
    print("HTTP", e.code, "->", e.read().decode()[:500])
except Exception as ex:
    print("ERRO:", ex)
