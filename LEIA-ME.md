# cauri — app pronto pra publicar

App já com a identidade do **cauri** (a concha que foi uma das primeiras
moedas da humanidade): paleta verde-semente + dourado, logo, textos e favicon.

Se você JÁ tem a versão anterior no ar, é rápido: atualize 3 arquivos.
Do zero, siga o guia completo abaixo.

--------------------------------------------------------------------
## JÁ TENHO NO AR (só atualizar a marca)
--------------------------------------------------------------------
No GitHub: "Add file" > "Upload files" e envie por cima:
  1. App.jsx      (o app rebrandeado)
  2. index.html   (novo título e favicon)
  3. icon.svg     (novo ícone — a concha-cauri)
"Commit changes". A Vercel reconstrói sozinha em ~1 min.

--------------------------------------------------------------------
## DO ZERO
--------------------------------------------------------------------
### Parte A - site no ar
1. Conta grátis: https://github.com/signup
2. "+" > "New repository", nome "cauri", Public, "Create repository".
3. "uploading an existing file".
4. Arraste os arquivos SOLTOS (index.html, main.jsx, App.jsx, icon.svg,
   package.json, vite.config.js, package-lock.json). NÃO a pasta "api".
5. "Commit changes".
6. https://vercel.com/signup > "Continue with GitHub".
7. "Add New..." > "Project" > importe "cauri" > "Deploy".
8. Em ~1 min sai o link .vercel.app.

### Parte B - ligar o assistente
1. Chave: https://console.anthropic.com > Billing (US$ 5) > API Keys >
   Create Key (copie sk-ant-...).
2. GitHub: "Add file" > "Create new file", nome exatamente api/chat.js
   (a barra cria a pasta). Cole o conteúdo do api/chat.js. Commit.
3. Vercel: Settings > Environment Variables >
   Key ANTHROPIC_API_KEY, Value sua chave > Save.
4. Deployments > deploy do topo > "..." > Redeploy.

--------------------------------------------------------------------
## Marca (resumo)
--------------------------------------------------------------------
- Cores: verde-semente #16624A, dourado #C98717, espresso #241A12,
  fundo aveia #F5F1E8. Modo escuro incluso.
- Fontes: Bricolage Grotesque, Inter, JetBrains Mono (via Google Fonts).
- Gastar menos com IA: em api/chat.js troque "claude-sonnet-5" por
  "claude-haiku-4-5-20251001".
