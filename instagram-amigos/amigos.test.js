// Usa uma página falsa no lugar do Instagram: não acessa a rede.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { coletar, lerOpcoes, montarHtml } from './amigos.js';

const { chromium } = createRequire(import.meta.url)('playwright');
const horas = (h) => new Date(Date.now() - h * 3_600_000).toISOString();
const post = (autor, id, h, legenda) => `<article style="height:900px"><a href="/${autor}/"><span dir="auto">${autor}</span></a>
<a href="/${autor}/p/${id}/"><time datetime="${horas(h)}">x</time></a><span dir="auto">${legenda}</span></article>`;

test('coleta com rolagem, ignora anúncio e antigos, filtra amigos', async () => {
  const inicio = post('ana', 'A1', 1, 'Praia hoje') + '<article><a href="/loja/">loja</a> Patrocinado</article>';
  const depois = post('beto', 'B1', 5, 'Churrasco') + post('caio', 'C1', 500, 'Antigo');
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    await page.route('**/*', (r) => r.fulfill({ contentType: 'text/html', body: `<body>${inicio}<div style="height:2000px"></div>
<script>addEventListener('scroll',()=>document.body.insertAdjacentHTML('beforeend',${JSON.stringify(depois)}),{once:true})</script>` }));
    const { posts, lidos } = await coletar(page, lerOpcoes([]), 100);
    assert.equal(lidos, 3);
    assert.deepEqual(posts.map((p) => [p.autor, p.legenda]), [['ana', 'Praia hoje'], ['beto', 'Churrasco']]);
    assert.equal(posts[0].link, 'https://www.instagram.com/ana/p/A1/');
    const so = await coletar(page, lerOpcoes(['--amigos', '@Beto']), 100);
    assert.deepEqual(so.posts.map((p) => p.autor), ['beto']);
  } finally { await browser.close(); }
});

test('relatório escapa HTML da legenda e opções inválidas falham', () => {
  const html = montarHtml([{ autor: 'ana', data: horas(1), link: 'https://x/', tipo: 'foto', legenda: '<script>1</script>' }], 3);
  assert.ok(!html.includes('<script>'));
  assert.throws(() => lerOpcoes(['--dias', 'abc']));
});
