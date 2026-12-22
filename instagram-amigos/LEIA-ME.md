# Atividades dos amigos no Instagram

Você loga na janela do navegador e o script lista os posts recentes de quem você segue.
Rode no seu computador, com Node 20 ou mais novo:

```
cd instagram-amigos
npm install
npx playwright install chromium
npm start
```

Opções:

```
npm start -- --dias 7 --max 100
npm start -- --amigos fulano,ciclana
```

O resultado sai no terminal e em `relatorio.html`.

- O script não vê nem guarda sua senha. A sessão logada fica na pasta `sessao/`: não compartilhe. Para sair, apague a pasta.
- Só lê posts do feed "Seguindo". Não mostra curtidas, comentários, stories nem "online agora".
- Os termos do Instagram restringem coleta automatizada, e a conta pode receber bloqueio ou pedido de verificação. Use pouco, por exemplo uma vez por dia.
- Se o Instagram mudar o layout, a leitura pode parar de funcionar.
