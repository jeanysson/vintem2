// Abre o Instagram, espera VOCÊ logar e lista os posts recentes de quem você segue.
// Só leitura: não curte, não comenta, não segue e não abre stories.
import { writeFileSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import path from 'node:path';

const PASTA = path.dirname(fileURLToPath(import.meta.url));
const SITE = 'https://www.instagram.com/';
const FEED = SITE + '?variant=following'; // feed "Seguindo", em ordem cronológica
const PAUSA_MS = 3000;
const MAX_PARADAS = 4; // rolagens seguidas sem post novo antes de encerrar

export function lerOpcoes(args) {
  const { values } = parseArgs({
    args,
    options: {
      dias: { type: 'string', default: '3' },
      max: { type: 'string', default: '60' },
      amigos: { type: 'string', default: '' },
    },
  });
  const dias = Number(values.dias);
  const max = Number(values.max);
  if (!(dias > 0) || !(max > 0)) throw new Error('--dias e --max precisam ser números maiores que zero.');
  const amigos = values.amigos.split(',').map((a) => a.trim().replace(/^@/, '').toLowerCase()).filter(Boolean);
  return { dias, max, amigos };
}

// Roda dentro da página: lê os posts que estão na tela agora.
export function extrairPosts() {
  const posts = [];
  for (const artigo of document.querySelectorAll('article')) {
    const hora = artigo.querySelector('a[href*="/p/"] time[datetime], a[href*="/reel/"] time[datetime]');
    if (!hora) continue; // anúncios e sugestões não têm data com link
    const link = new URL(hora.closest('a').getAttribute('href'), 'https://www.instagram.com');
    const perfil = [...artigo.querySelectorAll('a[href]')]
      .map((a) => new URL(a.getAttribute('href'), link).pathname.match(/^\/([\w.]+)\/$/))
      .find(Boolean);
    if (!perfil) continue;
    const textos = [...artigo.querySelectorAll('h1, span[dir="auto"]')]
      .filter((e) => !e.querySelector('time') && !e.closest('a, button'))
      .map((e) => e.textContent.trim());
    posts.push({
      autor: perfil[1],
      data: hora.getAttribute('datetime'),
      link: link.origin + link.pathname,
      tipo: link.pathname.includes('/reel/') || artigo.querySelector('video') ? 'vídeo' : 'foto',
      legenda: textos.reduce((a, b) => (b.length > a.length ? b : a), '').slice(0, 300),
    });
  }
  return posts;
}

async function esperarLogin(context, page) {
  const logado = async () => (await context.cookies(SITE)).some((c) => c.name === 'sessionid' && c.value);
  if (await logado()) return;
  console.log('Faça login na janela que abriu (senha e 2FA são digitados só lá). Tenho 10 min de paciência...');
  const limite = Date.now() + 10 * 60_000;
  while (!(await logado())) {
    if (Date.now() > limite) throw new Error('Tempo de login esgotado. Rode de novo.');
    await page.waitForTimeout(2000);
  }
  console.log('Login feito. A sessão fica salva para a próxima vez.');
  await page.waitForTimeout(PAUSA_MS);
}

export async function coletar(page, { dias, max, amigos }, pausa = PAUSA_MS) {
  const corte = Date.now() - dias * 86_400_000;
  const vistos = new Map();
  await page.goto(FEED, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('article', { timeout: 30_000 }).catch(() => {});

  let paradas = 0;
  while (paradas < MAX_PARADAS && vistos.size < max) {
    if (/\/(challenge|checkpoint|accounts\/login)/.test(page.url())) {
      throw new Error('O Instagram pediu verificação ou novo login. Resolva pelo app e tente mais tarde.');
    }
    const novos = (await page.evaluate(extrairPosts)).filter((p) => !vistos.has(p.link));
    novos.forEach((p) => vistos.set(p.link, p));
    paradas = novos.length ? 0 : paradas + 1;
    // O feed é cronológico: se tudo que chegou já é antigo, acabou o período.
    if (novos.length && novos.every((p) => Date.parse(p.data) < corte)) break;
    await page.evaluate(() => window.scrollBy(0, window.innerHeight * 1.5));
    await page.waitForTimeout(pausa);
  }

  const posts = [...vistos.values()]
    .slice(0, max)
    .filter((p) => Date.parse(p.data) >= corte)
    .filter((p) => !amigos.length || amigos.includes(p.autor.toLowerCase()))
    .sort((a, b) => Date.parse(b.data) - Date.parse(a.data));
  return { posts, lidos: vistos.size };
}

const esc = (s) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const quando = (d) => new Date(d).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });

export function montarHtml(posts, dias) {
  const porAmigo = new Map();
  for (const p of posts) porAmigo.set(p.autor, [...(porAmigo.get(p.autor) ?? []), p]);
  const blocos = [...porAmigo].map(([autor, lista]) => `<section><h2>@${esc(autor)} <small>${lista.length}</small></h2>
${lista.map((p) => `<p><a href="${esc(p.link)}" target="_blank" rel="noopener">${esc(quando(p.data))} · ${esc(p.tipo)}</a><br>${esc(p.legenda) || '<i>sem legenda</i>'}</p>`).join('\n')}</section>`);
  return `<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Atividades dos amigos</title>
<style>:root{color-scheme:light dark}body{font:16px/1.5 system-ui;max-width:640px;margin:2rem auto;padding:0 1rem}
section{border-top:1px solid #8886;padding:.5rem 0}h2{font-size:1.1rem}small{opacity:.6}p{overflow-wrap:anywhere}</style>
<h1>Atividades dos amigos</h1><p>Últimos ${dias} dia(s): ${posts.length} posts de ${porAmigo.size} perfis.</p>
${blocos.join('\n')}</html>`;
}

async function main() {
  const opcoes = lerOpcoes(process.argv.slice(2));
  const { chromium } = await import('playwright');
  const context = await chromium.launchPersistentContext(path.join(PASTA, 'sessao'), {
    headless: false, locale: 'pt-BR', viewport: null,
  });
  try {
    const page = context.pages()[0] ?? (await context.newPage());
    await page.goto(SITE, { waitUntil: 'domcontentloaded' });
    await esperarLogin(context, page);
    console.log('Lendo o feed...');
    const { posts, lidos } = await coletar(page, opcoes);
    if (!lidos) throw new Error('Não achei nenhum post. O feed está vazio ou o Instagram mudou o layout.');
    for (const p of posts) console.log(`${quando(p.data)}  @${p.autor} (${p.tipo})  ${p.legenda.slice(0, 70).replace(/\s+/g, ' ')}\n    ${p.link}`);
    const saida = path.join(PASTA, 'relatorio.html');
    writeFileSync(saida, montarHtml(posts, opcoes.dias));
    console.log(`\n${posts.length} posts no período (${lidos} lidos). Relatório: ${saida}`);
  } finally {
    await context.close();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((e) => { console.error('Erro: ' + e.message); process.exitCode = 1; });
}
