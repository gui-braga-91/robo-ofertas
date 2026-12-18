// Diagnóstico: confirma se o ID do grupo bate e se o envio realmente entrega.
const path = require("path");
const { Client, LocalAuth } = require("whatsapp-web.js");

const GRUPO = process.argv[2]; // passar o id @g.us OU deixa vazio pra tentar achar por nome
const client = new Client({
  authStrategy: new LocalAuth({ dataPath: path.join(__dirname, ".sessao") }),
  puppeteer: { headless: true, args: ["--no-sandbox", "--disable-setuid-sandbox"] },
});

client.on("ready", async () => {
  console.log("conectado. meu numero:", client.info?.wid?._serialized);

  // 1) tenta achar o grupo pelo nome, direto no store do WhatsApp Web
  try {
    const achados = await client.pupPage.evaluate(() => {
      const out = [];
      const store = window.Store;
      if (store && store.Chat && store.Chat.getModelsArray) {
        for (const c of store.Chat.getModelsArray()) {
          if (c.isGroup) out.push({ id: c.id._serialized, name: c.formattedTitle || c.name });
        }
      }
      return out;
    });
    console.log(`\nGrupos no store (${achados.length}):`);
    achados.forEach((g) => console.log(`  • ${g.name}  ->  ${g.id}`));
  } catch (e) {
    console.log("[nao consegui ler o store]", e.message);
  }

  // 2) se passou um id, tenta enviar e mostra o resultado real
  if (GRUPO) {
    try {
      const chat = await client.getChatById(GRUPO);
      console.log(`\ngetChatById OK -> nome: ${chat.name}`);
      const msg = await chat.sendMessage("🔎 diagnóstico de envio " + new Date().toLocaleTimeString());
      console.log("enviado. msg id:", msg?.id?._serialized || "(sem id!)");
    } catch (e) {
      console.log("[ERRO no envio]", e.message);
    }
  }
  await client.destroy();
  process.exit(0);
});

client.initialize();
