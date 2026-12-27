import { html, render, useEffect, useState } from './vendor/htm-preact.js';
import { api, go, isStale, useAction, useRoute, whenSignedOut, whenStale } from './core.js';
import { Failure, Icon } from './ui.js';
import { Boloes } from './pages/boloes.js';
import { Cobertura } from './pages/cobertura.js';
import { Conferir } from './pages/conferir.js';
import { Consultas } from './pages/consultas.js';
import { Gastos, TurboGastos } from './pages/gastos.js';
import { Gerar } from './pages/gerar.js';
import { Historico } from './pages/historico.js';
import { Inicio } from './pages/inicio.js';
import { Resultados } from './pages/resultados.js';
import { TurboCobertura, TurboConferir, TurboConsultas, TurboGerar, TurboHistorico, TurboInicio, TurboResultados } from './pages/turbo.js';

const PAGES = {
  inicio: ['Início', Inicio],
  gerar: ['Gerar', Gerar],
  conferir: ['Conferir', Conferir],
  consultas: ['Consultas', Consultas],
  cobertura: ['Cobertura', Cobertura],
  historico: ['Histórico', Historico],
  resultados: ['Resultados', Resultados],
  boloes: ['Bolões', Boloes],
  gastos: ['Gastos', Gastos],
};
// A Lotofácil Turbo tem menu e telas próprios, em #/turbo/...
const TURBO = {
  inicio: ['Início', TurboInicio],
  gerar: ['Gerar', TurboGerar],
  conferir: ['Conferir', TurboConferir],
  consultas: ['Consultas', TurboConsultas],
  cobertura: ['Cobertura', TurboCobertura],
  historico: ['Histórico', TurboHistorico],
  resultados: ['Resultados', TurboResultados],
  gastos: ['Gastos', TurboGastos],
};
const THEME = 'lotoia-tema';

const Logo = ({ light }) => html`<img class="logo" src="img/logo-${light ? 'claro' : 'escuro'}.png" width="600" height="213" alt="LotoIA" />`;

function Login({ light, onSigned }) {
  const signing = useAction();
  const submit = (event) => {
    event.preventDefault();
    const form = new FormData(event.target);
    signing.run(async () => {
      const user = await api('login', { email: form.get('email'), password: form.get('password') });
      if (isStale()) location.reload();
      else onSigned(user);
    });
  };
  return html`<main class="login"><form class="box stack" onSubmit=${submit}>
    <${Logo} light=${light} />
    <h2>Entrar no painel</h2>
    <div><label class="lab" for="email">E-mail</label><input id="email" name="email" class="field" type="email" autocomplete="username" required /></div>
    <div><label class="lab" for="password">Senha</label><input id="password" name="password" class="field" type="password" autocomplete="current-password" required /></div>
    <${Failure}>${signing.error}<//>
    <button class="btn" disabled=${signing.busy}>${signing.busy ? 'Entrando…' : 'Entrar'}</button>
  </form></main>`;
}

// Trocar de tela já atualiza; o aviso serve a quem está no meio de algo.
function Update() {
  const [stale, setStale] = useState(isStale);
  useEffect(() => {
    whenStale(() => setStale(true));
    const back = () => { if (document.visibilityState === 'visible') api('me').catch(() => {}); };
    document.addEventListener('visibilitychange', back);
    return () => document.removeEventListener('visibilitychange', back);
  }, []);
  return stale && html`<div class="note head" role="status" style="margin-bottom: 20px"><span>O painel foi atualizado.</span><button type="button" class="btn" onClick=${() => location.reload()}>Atualizar agora</button></div>`;
}

function Panel({ light, flip, onLeave }) {
  const route = useRoute();
  const turbo = route[0] === 'turbo';
  const [name = 'inicio', ...rest] = turbo ? route.slice(1) : route;
  const pages = turbo ? TURBO : PAGES;
  const page = Object.hasOwn(pages, name) ? name : 'inicio';
  const View = pages[page][1];
  const leaving = useAction();
  useEffect(() => { document.title = `${pages[page][0]} · ${turbo ? 'Lotofácil Turbo' : 'LotoIA'}`; }, [page, turbo]);
  return html`<div class="app">
    <header class="side"><div class="side-in">
      <${Logo} light=${light} />
      ${turbo && html`<p class="where"><strong>Lotofácil Turbo</strong><br /><a href="#/inicio">Voltar à Lotofácil</a></p>`}
      <nav class="menu" aria-label="Menu">${Object.entries(pages).map(([key, [label]]) => html`<a key=${key} class="nav" href=${`#/${turbo ? 'turbo/' : ''}${key}`} aria-current=${key === page ? 'page' : 'false'}><${Icon} name=${key} /><span>${label}</span></a>`)}</nav>
      <div class="tools">
        <button type="button" class="nav" onClick=${flip}><${Icon} name="tema" /><span>${light ? 'Fundo escuro' : 'Fundo claro'}</span></button>
        <button type="button" class="nav" disabled=${leaving.busy} onClick=${() => leaving.run(async () => { await api('logout', {}); onLeave(); })}><${Icon} name="sair" /><span>Sair</span></button>
      </div>
    </div></header>
    <main class="main"><${Update} /><${View} key=${`${turbo}-${page}`} route=${rest} /></main>
  </div>`;
}

function App() {
  const [user, setUser] = useState(undefined);
  const [failure, setFailure] = useState(null);
  const [light, setLight] = useState(() => localStorage.getItem(THEME) === 'claro');
  useEffect(() => {
    whenSignedOut(() => setUser(null));
    api('me').then(setUser, (error) => setFailure(error.message));
  }, []);
  useEffect(() => {
    document.documentElement.classList.toggle('claro', light);
    localStorage.setItem(THEME, light ? 'claro' : 'escuro');
  }, [light]);
  if (user) return html`<${Panel} light=${light} flip=${() => setLight((on) => !on)} onLeave=${() => { go('inicio'); setUser(null); }} />`;
  if (user === null) return html`<${Login} light=${light} onSigned=${setUser} />`;
  return failure ? html`<main class="login"><${Failure}>${failure}<//></main>` : null;
}

render(html`<${App} />`, document.body);
