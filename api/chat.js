// Função de servidor (Vercel). Guarda a chave da IA em segredo e conversa com a Anthropic.
// O navegador chama /api/chat — nunca vê a chave.

export default async function handler(req, res) {
  if (req.method !== "POST") {
    return res.status(405).json({ error: "Use POST" });
  }
  if (!process.env.ANTHROPIC_API_KEY) {
    return res.status(500).json({ error: "Falta configurar ANTHROPIC_API_KEY nas variáveis de ambiente." });
  }

  try {
    const upstream = await fetch("https://api.anthropic.com/v1/messages", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "x-api-key": process.env.ANTHROPIC_API_KEY,
        "anthropic-version": "2023-06-01",
      },
      body: JSON.stringify({
        // Modelo: "claude-sonnet-5" é equilibrado. Para gastar menos, troque por
        // "claude-haiku-4-5-20251001". Para o mais inteligente, "claude-opus-4-8".
        model: "claude-sonnet-5",
        ...req.body,
      }),
    });

    const data = await upstream.json();
    return res.status(upstream.status).json(data);
  } catch (err) {
    return res.status(500).json({ error: "Falha ao falar com a IA", detail: String(err) });
  }
}
