// Lotofácil Turbo (da Lotobanca): telas próprias, sem nada da Caixa.
import { html, useEffect, useState } from '../vendor/htm-preact.js';
import { api, cards, day, go, lotText, money, oneIn, pct, plural, seq, two, useAction, useApi } from '../core.js';
import { Bar, Big, Chips, Copy, Failure, Grid25, Load, Numbers, Select } from '../ui.js';
import { Cobertura } from './cobertura.js';
import { Consultas, TURBO } from './consultas.js';
import { clock, Lotteries, openSlots, useNow, when } from './loterias.js';

const LIVE = 'https://turbo.lotobanca.com/lototurbo/ao-vivo';
const BET = 'https://turbo.lotobanca.com/loto-turbo/bilhetes/novo';
const REFRESH = 20000; // O resultado sai em menos de 1 minuto.
const WINDOWS = [20, 50, 100, 300].map((n) => [n, String(n)]);

const drawName = ({ number, at }) => `${number ? `Sorteio ${number}, ` : ''}${day(at)} às ${clock(new Date(at))}`;
const lotDraws = (lot) => (lot.draws === 1 ? `Sorteio de ${day(lot.first)}, ${clock(new Date(lot.first))}` : `${lot.draws} sorteios, de ${day(lot.first)}, ${clock(new Date(lot.first))}, a ${day(lot.last)}, ${clock(new Date(lot.last))}`);
const perReal = (lot) => `${money(lot.prize_per_real)} para cada R$ 1 por cartão`;
const situation = (lot) => {
  if (lot.prized) return [plural(lot.prized, 'prêmio', 'prêmios'), 'good'];
  if (lot.done < lot.draws) return [lot.done ? `${lot.done} de ${lot.draws} conferidos` : 'A conferir', 'warn'];
  return ['Sem prêmio', 'muted'];
};

// Relê sozinho, porque os resultados chegam pela extensão enquanto a tela está aberta.
function useLive(path) {
  const view = useApi(path);
  useEffect(() => { const timer = setInterval(view.reload, REFRESH); return () => clearInterval(timer); }, [view.reload]);
  return view;
}

const Outside = ({ href, kind = 'btn', children }) => html`<a class=${kind} href=${href} target="_blank" rel="noopener noreferrer">${children}</a>`;

function Next({ slots }) {
  const now = useNow(1000);
  const [next, ...later] = openSlots(slots, now);
  if (!next) return null;
  const seconds = Math.max(0, Math.floor((new Date(next.at) - now) / 1000));
  const left = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60];
  return html`<section class="box row" style="gap: 24px 48px">
    <div class="stack" style="flex: 1 1 300px">
      <p class="muted">Tempo para apostar no próximo sorteio</p>
      <p class="countdown" role="timer">${(left[0] ? left : left.slice(1)).map(two).join(':')}</p>
      <p><strong>${next.number ? `Sorteio ${next.number}, ` : 'Sorteio '}${when(new Date(next.at), now)}</strong>. Aposte com folga: o site pode recusar nos últimos minutos.</p>
      <div class="chips"><a class="btn" href="#/turbo/gerar">Gerar jogos</a><${Outside} href=${BET} kind="btn soft">Apostar na Lotobanca<//></div>
    </div>
    <div class="stack" style="flex: 1 1 300px">
      <h2>Próximos horários</h2>
      <ul class="slots">${later.slice(0, 7).map((slot) => html`<li key=${slot.at}><strong>${clock(new Date(slot.at))}</strong><span class="muted small">${slot.number ? `Sorteio ${slot.number}` : 'Previsto'}</span></li>`)}</ul>
    </div>
  </section>`;
}

const Latest = ({ draw, missing }) => html`<section class="box row" style="gap: 32px">
  <div class="stack" style="flex: 1.3 1 320px">
    <h1>${draw ? `Último resultado: sorteio ${draw.number}` : 'Nenhum resultado ainda'}</h1>
    ${draw && html`<p class="muted">${day(draw.at)} às ${clock(new Date(draw.at))}.</p>`}
    ${(!draw || missing > 0) && html`<p class="note">${draw ? `${missing === 1 ? 'Falta ler 1 sorteio' : `Faltam ler ${missing} sorteios`}. ` : ''}Abra a Lotofácil Turbo ao vivo no Chrome do computador e deixe a aba aberta: a extensão traz os resultados.</p>`}
    <div class="chips"><${Outside} href=${LIVE} kind="btn soft">Abrir a Lotofácil Turbo ao vivo<//><a class="chip" href="#/turbo/resultados">Ver todos os resultados</a></div>
  </div>
  ${draw && html`<div style="flex: 1 1 290px"><${Grid25} state=${(n) => (draw.numbers.includes(n) ? 'hit' : '')} /></div>`}
</section>`;

const LotButton = ({ lot, on }) => html`<button type="button" class="pick ${on ? 'on' : ''}" aria-pressed=${String(Boolean(on))} onClick=${() => go('turbo', 'historico', lot.id)}>
  <span style="flex: 1 1 170px"><strong>Lote ${lot.id}</strong><br /><span class="muted small">${cards(lot.cards)} de ${lot.size}. ${lotDraws(lot)}</span></span>
  <span style="text-align: right; margin-left: auto"><strong class=${situation(lot)[1]}>${situation(lot)[0]}</strong>${lot.best !== null && html`<br /><span class="muted small">melhor ${lot.best}</span>`}</span>
</button>`;

const lastCheck = ({ last_check: draw }) => `${drawName(draw)}: ${draw.best === 15 ? '15 acertos' : `o melhor fez ${draw.best} acertos`}`;
const CheckedLot = ({ lot }) => html`<div class="head" style="padding: 12px 0; border-top: 1px solid var(--line)">
  <div style="flex: 1 1 220px"><p style="font-weight: 700">${lotText(lot)}</p><p class="muted">${lastCheck(lot)}</p></div>
  <strong class=${situation(lot)[1]}>${situation(lot)[0]}</strong>
  <a class="chip" href="#/turbo/historico/${lot.id}">Ver cartões</a>
</div>`;

const Prizes = ({ sizes }) => html`<section class="box stack" style="flex: 1.4 1 380px">
  <h2>Só paga com 15 acertos</h2>
  <div class="scroll"><table><thead><tr><th scope="col">Cartão</th><th scope="col">Paga por R$ 1</th><th scope="col">Chance</th></tr></thead>
    <tbody>${sizes.map((row) => html`<tr key=${row.size}><th scope="row" style="font-weight: 600">${row.size} dezenas</th><td>${money(row.prize)}</td><td>${oneIn(row.one_in)}</td></tr>`)}</tbody></table></div>
  <p class="muted small">Tabela da Lotobanca lida em 25/12/2026. Confira no site antes de apostar.</p>
</section>`;

export function TurboInicio() {
  const home = useLive('turbo');
  return html`<${Load} from=${home}>${(data) => html`
    <${Lotteries} active="turbo" caixa=${data.caixa} turbo=${data.slots} reload=${home.reload} />
    <${Next} slots=${data.slots} />
    <${Latest} draw=${data.latest} missing=${data.missing} />
    <div class="row">
      <section class="box stack" style="flex: 1 1 320px">
        <h2>Lotes esperando sorteio</h2>
        ${data.waiting.length ? html`<div class="stack" style="gap: 4px">${data.waiting.map((lot) => html`<${LotButton} key=${lot.id} lot=${lot} />`)}</div>` : html`<p class="muted">Nenhum lote da Lotofácil Turbo esperando.</p>`}
        ${data.checked.length > 0 && html`<h2>Últimos conferidos</h2><div>${data.checked.map((lot) => html`<${CheckedLot} key=${lot.id} lot=${lot} />`)}</div>`}
        ${data.totals.checked > 0 && html`<p class="muted">Até agora: ${plural(data.totals.prized, 'prêmio', 'prêmios')} em ${plural(data.totals.checked, 'cartão conferido', 'cartões conferidos')}. O melhor fez ${data.totals.best}.</p>`}
      </section>
      <${Prizes} sizes=${data.sizes} />
    </div>
  `}<//>`;
}

const STEP = 5;

function Form({ options, onCreated }) {
  const [typed, setTyped] = useState('10');
  const [size, setSize] = useState(options.sizes[0].size);
  const [draws, setDraws] = useState('1');
  const [first, setFirst] = useState('');
  const now = useNow(5000);
  const making = useAction();
  const slots = openSlots(options.slots, now);
  // Se o horário escolhido fechou, vale o próximo.
  const start = slots.find((slot) => slot.at === first) ?? slots[0];
  const limit = (n) => Math.min(options.max_cards, Math.max(1, Math.trunc(n) || 1));
  const quantity = limit(Number(typed));
  const move = (step) => setTyped(String(limit(quantity === 1 && step > 0 ? step : quantity + step)));
  const picked = options.sizes.find((row) => row.size === size);
  const create = () => making.run(async () => onCreated(await api('turbo/lots', { quantity, size, draws: Number(draws), first: start.at })));
  return html`<section class="box stack" style="flex: 1 1 290px">
    <h2><label for="quantity">Quantos cartões</label></h2>
    <div style="display: flex; align-items: center; gap: 10px">
      <button type="button" class="btn soft" aria-label="Menos cartões" onClick=${() => move(-STEP)}>−</button>
      <input id="quantity" class="field" style="max-width: 96px; text-align: center; font-size: 24px; font-weight: 700" type="number" inputmode="numeric" min="1" max=${options.max_cards} value=${typed} onInput=${(event) => setTyped(event.target.value)} onBlur=${() => setTyped(String(quantity))} />
      <button type="button" class="btn soft" aria-label="Mais cartões" onClick=${() => move(STEP)}>+</button>
    </div>
    <h2>Dezenas por cartão</h2>
    <${Chips} label="Dezenas por cartão" options=${options.sizes.map((row) => [row.size, String(row.size)])} value=${size} onPick=${setSize} />
    <${Select} id="first" label="A partir do sorteio" options=${slots.map((slot, i) => [slot.at, `${when(new Date(slot.at), now)}${i ? '' : ' (o próximo)'}`])} value=${start?.at} onPick=${setFirst} />
    <${Select} id="draws" label="Em quantos sorteios seguidos" options=${seq(1, options.max_draws).map((n) => [n, String(n)])} value=${draws} onPick=${setDraws} />
    <p class="muted">Só 15 acertos paga: chance de <strong style="color: var(--ink)">${oneIn(picked.one_in)}</strong> por cartão, ${money(picked.prize)} por R$ 1.</p>
    <${Failure}>${making.error}<//>
    <button type="button" class="btn" disabled=${making.busy || !start} onClick=${create}>${making.busy ? 'Gerando…' : `Gerar ${cards(quantity)}`}</button>
  </section>`;
}

const Created = ({ lot }) => html`<section class="box stack" style="flex: 2.2 1 420px" aria-live="polite">
  ${lot ? html`<h2>${lotText(lot)}</h2><p class="muted">${lotDraws(lot)}. A conferência é automática.</p>
    <div class="chips"><${Copy} key=${lot.id} kind="btn" cards=${lot.all_cards} label="Copiar lote" /><${Outside} href=${BET} kind="btn soft">Apostar na Lotobanca<//></div>
    <p class="muted small">Lá, abra a aba Importar e cole. Confira as dezenas e o sorteio antes de pagar.</p>
    <div class="stack" style="gap: 10px">${lot.all_cards.map((card, i) => html`<div key=${i} class="card-line"><strong style="width: 32px">${i + 1}</strong><${Numbers} numbers=${card} /></div>`)}</div>`
    : html`<h2>Seus cartões aparecem aqui</h2><p class="muted">Eles ficam separados dos lotes da Caixa.</p>`}
</section>`;

export function TurboGerar() {
  const options = useLive('turbo');
  const [lot, setLot] = useState(null);
  return html`<div class="page"><h1>Gerar jogos da Lotofácil Turbo</h1><${Load} from=${options}>${(data) => html`<div class="row"><${Form} options=${data} onCreated=${setLot} /><${Created} lot=${lot} /></div>`}<//></div>`;
}

function Check({ lot }) {
  const drawn = lot.checks.filter((check) => check.drawn.length);
  const [at, setAt] = useState(null);
  const shown = drawn.find((check) => check.at === at) ?? drawn[drawn.length - 1];
  const rows = lot.all_cards.map((numbers, i) => ({ card: i + 1, numbers, hits: shown?.hits[i] }));
  if (shown) rows.sort((a, b) => b.hits - a.hits || a.card - b.card);
  return html`
    ${lot.draws > 1 && drawn.length > 0 && html`<${Select} id="check" label="Sorteio conferido" options=${drawn.map((check) => [check.at, `${drawName(check)}: melhor ${Math.max(...check.hits)}`])} value=${shown.at} onPick=${setAt} />`}
    ${shown ? html`<div class="stack tight"><p class="muted">${drawName(shown)}</p><${Numbers} numbers=${shown.drawn} drawn=${shown.drawn} /></div>` : html`<p class="note">Esperando o resultado. Ele chega pela extensão.</p>`}
    <div class="stack" style="gap: 12px">${rows.map((row) => html`<div key=${row.card} class="card-line"><strong>Cartão ${row.card}</strong><${Numbers} numbers=${row.numbers} drawn=${shown?.drawn} />${shown && html`<span class=${row.hits === 15 ? 'good' : 'muted'} style="font-weight: 700">${row.hits} acertos${row.hits === 15 ? ', premiado' : ''}</span>`}</div>`)}</div>`;
}

function Stake({ lot, onSaved }) {
  const [stake, setStake] = useState(lot.stakes[0]);
  const saving = useAction();
  const save = (value) => saving.run(async () => { await api(`turbo/lots/${lot.id}/bet`, { stake: value }); onSaved(); });
  const times = `${cards(lot.cards)}${lot.draws > 1 ? ` × ${lot.draws} sorteios` : ''}`;
  return html`<div class="tile stack" style="gap: 10px">
    ${lot.stake
      ? html`<div class="head"><p><span class="good" style="font-weight: 700">✓ Apostado</span>: ${times} a ${money(lot.stake)}, total ${money(lot.spent)}</p><button type="button" class="chip" disabled=${saving.busy} onClick=${() => save(null)}>Desfazer</button></div>`
      : html`<p style="font-weight: 700">Apostou este lote? Quanto em cada cartão?</p>
        <${Chips} label="Valor por cartão" options=${lot.stakes.map((n) => [n, `R$ ${n}`])} value=${stake} onPick=${setStake} />
        <p class="muted small">${times}: ${money(stake * lot.cards * lot.draws)} no total. O painel só anota; a aposta é paga na Lotobanca.</p>
        <div><button type="button" class="btn" disabled=${saving.busy} onClick=${() => save(stake)}>${saving.busy ? 'Salvando…' : 'Já joguei'}</button></div>`}
    <${Failure}>${saving.error}<//>
  </div>`;
}

const Detail = ({ id }) => {
  const view = useLive(`turbo/lots/${id}`);
  return html`<section class="box" style="flex: 1.8 1 420px"><${Load} from=${view}>${(lot) => html`
    <div class="stack tight"><h2>${lotText(lot)}</h2><p class="muted">Gerado em ${day(lot.date)}. ${lotDraws(lot)}.</p>
      ${lot.done > 0 && html`<p class=${situation(lot)[1]} style="font-weight: 700">${lot.prized ? `${plural(lot.prized, 'prêmio', 'prêmios')}: ${perReal(lot)}` : `Nenhum prêmio. O melhor fez ${lot.best} acertos.`}</p>`}</div>
    <div class="chips"><${Copy} key=${lot.id} kind="chip" cards=${lot.all_cards} label="Copiar lote" /><a class="chip" href="#/turbo/cobertura/${lot.id}">Ver cobertura</a></div>
    <${Stake} key=${`stake-${lot.id}`} lot=${lot} onSaved=${view.reload} />
    <${Check} key=${`check-${lot.id}`} lot=${lot} />`}<//></section>`;
};

const WaitingLot = ({ lot, now }) => {
  const at = new Date(lot.pending);
  return html`<div class="head" style="padding: 12px 0; border-top: 1px solid var(--line)">
    <div style="flex: 1 1 220px"><p style="font-weight: 700">${lotText(lot)}</p><p class="muted">${at > now ? `Espera o sorteio de ${when(at, now)}` : `O sorteio de ${when(at, now)} já passou. Falta chegar o resultado`}.</p></div>
    <a class="chip" href="#/turbo/historico/${lot.id}">Ver cartões</a>
  </div>`;
};

export function TurboConferir() {
  const lots = useLive('turbo/lots');
  const home = useLive('turbo');
  const checking = useAction();
  const [message, setMessage] = useState(null);
  const now = useNow(5000);
  const check = () => checking.run(async () => {
    setMessage(null);
    const { latest, missing } = await api('turbo');
    lots.reload();
    home.reload();
    if (missing) setMessage(`${missing === 1 ? 'Falta 1 resultado' : `Faltam ${missing} resultados`}. Deixe a Lotofácil Turbo ao vivo aberta no Chrome do computador: a extensão traz.`);
    else setMessage(latest ? `Tudo conferido até o sorteio ${latest.number}.` : 'Nenhum resultado chegou ainda.');
  });
  return html`<div class="page"><h1>Conferir resultados da Lotofácil Turbo</h1>
    <section class="box stack">
      <${Load} from=${home}>${({ latest }) => html`<div class="head"><h2>${latest ? `${drawName(latest)}, o último resultado` : 'Nenhum resultado ainda'}</h2><button type="button" class="btn" disabled=${checking.busy} onClick=${check}>${checking.busy ? 'Conferindo…' : 'Conferir agora'}</button></div>
        ${latest && html`<${Numbers} numbers=${latest.numbers} drawn=${latest.numbers} />`}`}<//>
      <p class="muted">A conferência é automática, quando o resultado chega. Só 15 acertos paga.</p>
      ${message && html`<p class="note" role="status">${message}</p>`}
      <${Failure}>${checking.error}<//>
      <div><${Outside} href=${LIVE} kind="chip">Abrir a Lotofácil Turbo ao vivo<//></div>
    </section>
    <${Load} from=${lots}>${(all) => {
      const waiting = all.filter((lot) => lot.pending);
      const checked = all.filter((lot) => lot.last_check).sort((a, b) => new Date(b.last_check.at) - new Date(a.last_check.at));
      return html`
        ${waiting.length > 0 && html`<section class="box stack"><h2>Esperando o resultado</h2><div>${waiting.map((lot) => html`<${WaitingLot} key=${lot.id} lot=${lot} now=${now} />`)}</div></section>`}
        <section class="box stack"><h2>Já conferidos</h2>${checked.length ? html`<div>${checked.map((lot) => html`<${CheckedLot} key=${lot.id} lot=${lot} />`)}</div>` : html`<p class="muted">Nenhum lote conferido ainda.</p>`}</section>`;
    }}<//>
  </div>`;
}

export const TurboConsultas = ({ route }) => html`<${Consultas} route=${route} lottery=${TURBO} />`;
export const TurboCobertura = ({ route }) => html`<${Cobertura} route=${route} base="turbo/" />`;

export function TurboHistorico({ route }) {
  const lots = useLive('turbo/lots');
  return html`<div class="page"><h1>Histórico da Lotofácil Turbo</h1><${Load} from=${lots}>${(all) => {
    const current = all.find((lot) => String(lot.id) === route[0]) ?? all[0];
    if (!current) return html`<section class="box stack"><p class="muted">Nenhum lote da Lotofácil Turbo ainda.</p><div><a class="btn" href="#/turbo/gerar">Gerar jogos</a></div></section>`;
    return html`<div class="row">
      <section class="box stack" style="flex: 1 1 340px; gap: 4px; padding: 14px">${all.map((lot) => html`<${LotButton} key=${lot.id} lot=${lot} on=${lot === current} />`)}</section>
      <${Detail} key=${current.id} id=${current.id} />
    </div>`;
  }}<//></div>`;
}

export function TurboResultados() {
  const [window, setWindow] = useState(50);
  const view = useLive(`turbo/draws?window=${window}`);
  return html`<div class="page"><h1>Resultados da Lotofácil Turbo</h1><${Load} from=${view}>${(data) => (data.stored === 0
    ? html`<p class="note">Nenhum resultado ainda. Abra a Lotofácil Turbo ao vivo no Chrome com a extensão. <a href=${LIVE} target="_blank" rel="noopener noreferrer">Abrir</a></p>`
    : html`<div class="stack tight"><p class="muted">Quantos sorteios olhar</p><${Chips} label="Quantos sorteios olhar" options=${WINDOWS} value=${window} onPick=${setWindow} /></div>
      <section class="box stack"><h2>Dezenas nos últimos ${data.draws.length} sorteios</h2>
        <div class="tiles">${data.numbers.map((row) => html`<div key=${row.number} class="tile">
          <p style="display: flex; justify-content: space-between; align-items: baseline"><strong>${two(row.number)}</strong><span style="font-weight: 700">${pct(row.share, 0)}</span></p>
          <${Bar} thin share=${row.share} /><p class="muted small">saiu ${plural(row.count, 'vez', 'vezes')}, atraso ${row.delay}</p></div>`)}</div>
        <p class="muted small">Sair muito ou atrasar não muda a chance no próximo sorteio.</p></section>
      <section class="box stack"><h2>Sorteios</h2><div class="scroll"><table style="min-width: 620px">
        <thead><tr><th scope="col">Sorteio</th><th scope="col">Dia</th><th scope="col">Hora</th><th scope="col">Dezenas</th></tr></thead>
        <tbody>${data.draws.map((draw) => html`<tr key=${draw.number}><th scope="row">${draw.number}</th><td>${day(draw.at)}</td><td>${clock(new Date(draw.at))}</td><td>${draw.numbers.map(two).join(' ')}</td></tr>`)}</tbody>
      </table></div></section>`)}<//></div>`;
}
