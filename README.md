# Robô de Ofertas

Automação que busca promoções em marketplaces (Shopee/Mercado Livre) e publica
em grupo de WhatsApp com link de afiliado. Portfólio — **sem credenciais nem dados reais**.

## Estrutura
- `puxar_ofertas.py` / `puxar_ofertas_ml.py` — coleta e monta o link de afiliado
- `robo-python/` — robô, cliente da API e importação de CSV
- `robo-whatsapp/` — envio via Baileys (Node.js)

## Como configurar
1. Copie `.env.exemplo` para `.env` e preencha com as suas chaves.
2. Troque `SUA_TAG_AQUI` pela sua tag de afiliado.
3. `pip install -r requirements` e, na pasta robo-whatsapp, `npm install`.

> Credenciais, sessão do WhatsApp e listas de ofertas ficam fora do repositório (ver `.gitignore`).
