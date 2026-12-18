"""
Robô de Ofertas — posta promoções no Telegram automaticamente.
Não precisa de API da Shopee. Você cola as ofertas em 'ofertas.json'
(com seu link de afiliado) e o robô monta a mensagem e envia.

Uso:
    python robo_ofertas.py              -> envia a próxima oferta pendente
    python robo_ofertas.py --todas      -> envia todas as pendentes
    python robo_ofertas.py --teste      -> só mostra a mensagem, NÃO envia
"""
import json, os, sys, time, urllib.parse, urllib.request
from pathlib import Path

# Console do Windows costuma ser cp1252 e quebra com emoji; força UTF-8.
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = Path(__file__).parent
ENV = BASE.parent / "credenciais" / ".env"
OFERTAS = BASE / "ofertas.json"


def carregar_env():
    """Lê o arquivo .env (chave=valor) sem depender de biblioteca externa."""
    dados = {}
    if not ENV.exists():
        print(f"[ERRO] Falta o arquivo de chaves: {ENV}")
        print("       Copie 'credenciais/.env.exemplo' para 'credenciais/.env' e preencha.")
        sys.exit(1)
    for linha in ENV.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, _, valor = linha.partition("=")
        dados[chave.strip()] = valor.strip()
    return dados


def montar_legenda(oferta):
    """Monta o texto vendedor da promoção."""
    def reais(v):  # formata preço no padrão BR: 1234.5 -> "1.234,50"
        return f"{float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    nome = oferta["nome"]
    de = oferta.get("preco_de")
    por = oferta["preco_por"]
    link = oferta["link_afiliado"]
    loja = oferta.get("loja", "")

    linhas = [f"🔥 *{nome}*", ""]
    if de:
        try:
            desc = round((1 - float(por) / float(de)) * 100)
            linhas.append(f"~De R$ {reais(de)}~")
            linhas.append(f"✅ *Por R$ {reais(por)}*  ({desc}% OFF)")
        except (ValueError, ZeroDivisionError):
            linhas.append(f"✅ *R$ {por}*")
    else:
        linhas.append(f"✅ *R$ {por}*")
    linhas += ["", "⚡ Estoque limitado — corre!", "", f"🛒 {link}"]
    if loja:
        linhas.append(f"\n🏪 {loja}")
    return "\n".join(linhas)


def enviar_telegram(env, oferta, apenas_teste=False):
    token = env.get("TELEGRAM_BOT_TOKEN")
    chat_id = env.get("TELEGRAM_CHAT_ID")
    legenda = montar_legenda(oferta)

    if apenas_teste:
        print("\n----- PRÉVIA DA MENSAGEM -----")
        print(legenda)
        print("------------------------------\n")
        return True

    if not token or not chat_id:
        print("[ERRO] Preencha TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID no .env")
        sys.exit(1)

    foto = oferta.get("foto")
    if foto:
        url = f"https://api.telegram.org/bot{token}/sendPhoto"
        payload = {"chat_id": chat_id, "photo": foto,
                   "caption": legenda, "parse_mode": "Markdown"}
    else:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        payload = {"chat_id": chat_id, "text": legenda, "parse_mode": "Markdown"}

    dados = urllib.parse.urlencode(payload).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=dados)) as r:
            ok = json.load(r).get("ok", False)
            print("✅ Enviada!" if ok else "⚠️ Telegram recusou.")
            return ok
    except Exception as e:
        print(f"[ERRO ao enviar] {e}")
        return False


def main():
    teste = "--teste" in sys.argv
    todas = "--todas" in sys.argv
    env = carregar_env()

    if not OFERTAS.exists():
        print(f"[ERRO] Falta o arquivo de ofertas: {OFERTAS}")
        sys.exit(1)

    ofertas = json.loads(OFERTAS.read_text(encoding="utf-8"))
    pendentes = [o for o in ofertas if not o.get("enviada")]
    if not pendentes:
        print("Nenhuma oferta pendente. Adicione ofertas em ofertas.json.")
        return

    alvos = pendentes if todas else pendentes[:1]
    for o in alvos:
        if enviar_telegram(env, o, apenas_teste=teste) and not teste:
            o["enviada"] = True
            time.sleep(3)  # evita flood no Telegram

    if not teste:
        OFERTAS.write_text(json.dumps(ofertas, ensure_ascii=False, indent=2),
                           encoding="utf-8")


if __name__ == "__main__":
    main()
