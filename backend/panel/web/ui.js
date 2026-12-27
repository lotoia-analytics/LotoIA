// Peças de tela repetidas nas páginas.
import { html, useEffect, useState } from './vendor/htm-preact.js';
import { cards, dec, money, plural, seq, two } from './core.js';

const PATHS = {
  inicio: 'M3 11l9-8 9 8v9a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z',
  gerar: 'M12 5v14M5 12h14',
  conferir: 'M4 12l5 5L20 6',
  consultas: 'M20 20l-4-4M18 11a7 7 0 1 1-14 0 7 7 0 0 1 14 0z',
  cobertura: 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z',
  historico: 'M4 12a8 8 0 1 0 3-6M4 4v4h4M12 8v4l3 2',
  boloes: 'M9 11a3.500 3.500 0 1 0 0-7 3.500 3.500 0 0 0 0 7zM2.500 20a6.500 6.500 0 0 1 13 0M16 4.500a3.500 3.500 0 0 1 0 6.500M18.500 14.500a6.500 6.500 0 0 1 3 5.500',
  gastos: 'M12 3v18M16.500 7H10a2.500 2.500 0 0 0 0 5h4a2.500 2.500 0 0 1 0 5H7',
  resultados: 'M4 6h16M4 12h16M4 18h10',
  tema: 'M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0zM12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.500 1.500M17.500 17.500L19 19M5 19l1.500-1.500M17.500 6.500L19 5',
  sair: 'M10 4H5v16h5M15 8l4 4-4 4M19 12H9',
};
export const Icon = ({ name }) => html`<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d=${PATHS[name]} /></svg>`;

export const Chips = ({ label, options, value, onPick }) => html`<div class="chips" role="group" aria-label=${label}>
  ${options.map(([id, text]) => html`<button key=${id} type="button" class="chip ${id === value ? 'on' : ''}" aria-pressed=${String(id === value)} onClick=${() => onPick(id)}>${text}</button>`)}
</div>`;

export const Tabs = ({ label, options, value }) => html`<nav class="chips" aria-label=${label}>
  ${options.map(([path, text]) => html`<a key=${path} class="chip ${path === value ? 'on' : ''}" aria-current=${path === value ? 'page' : 'false'} href="#/${path}">${text}</a>`)}
</nav>`;

export const Select = ({ id, label, options, value, onPick }) => html`<div>
  <label class="lab" for=${id}>${label}</label>
  <select id=${id} class="field" value=${value} onChange=${(event) => onPick(event.target.value)}>
    ${options.map(([key, text]) => html`<option key=${key} value=${key} selected=${String(key) === String(value)}>${text}</option>`)}
  </select>
</div>`;

export const Failure = ({ children }) => children ? html`<p class="note bad" role="alert">${children}</p>` : null;

// Mostra o carregamento e o erro de uma leitura; o resto da tela só cuida dos dados.
export function Load({ from, children }) {
  if (from.error && !from.loading) return html`<div class="stack"><${Failure}>${from.error}<//><div><button type="button" class="btn soft" onClick=${from.reload}>Tentar de novo</button></div></div>`;
  if (!from.data) return html`<p class="loading" role="status">Carregando…</p>`;
  return html`<div class="page" aria-busy=${String(from.loading)}>${children(from.data)}</div>`;
}

export const Big = ({ value, children }) => html`<div><p class="big">${value}</p><p class="muted">${children}</p></div>`;

export const Grid25 = ({ state }) => html`<div class="grid25">
  ${seq(1, 25).map((n) => html`<span key=${n} class="ball ${state(n)}">${two(n)}</span>`)}
</div>`;

// Volante com o total de cada linha e coluna. Os botões contornam as dezenas de um grupo.
export function Board({ numbers, groups, onToggle }) {
  const [picked, setPicked] = useState(null);
  const group = groups.find(({ key }) => key === picked);
  const count = (members) => members.filter((n) => numbers.includes(n)).length;
  const cell = (n) => {
    const kind = `ball ${numbers.includes(n) ? 'hit' : ''} ${group?.numbers.includes(n) ? 'ring' : ''}`;
    return onToggle
      ? html`<button key=${n} type="button" class=${kind} aria-pressed=${String(numbers.includes(n))} onClick=${() => onToggle(n)}>${two(n)}</button>`
      : html`<span key=${n} class=${kind}>${two(n)}</span>`;
  };
  const five = seq(0, 4);
  return html`<div class="stack">
    <div class="grid25 totals">
      ${five.map((row) => html`${five.map((column) => cell(5 * row + column + 1))}<span class="total" aria-label="Linha ${row + 1}: ${count(five.map((c) => 5 * row + c + 1))}">${count(five.map((c) => 5 * row + c + 1))}</span>`)}
      ${five.map((column) => html`<span class="total" aria-label="Coluna ${column + 1}: ${count(five.map((r) => 5 * r + column + 1))}">${count(five.map((r) => 5 * r + column + 1))}</span>`)}
    </div>
    <${Chips} label="Contornar no volante" options=${groups.map(({ key, label, numbers: members }) => [key, `${label} ${count(members)}`])} value=${picked} onPick=${(key) => setPicked(key === picked ? null : key)} />
  </div>`;
}

export const Numbers = ({ numbers, drawn }) => html`<span class="nums">
  ${numbers.map((n) => html`<span key=${n} class="num ${drawn?.includes(n) ? 'hit' : ''}">${two(n)}</span>`)}
</span>`;

// Copia os cartões, um por linha: "01 05 10". Com `text`, copia o texto como está.
export function Copy({ cards: list, text, label, kind = 'btn soft' }) {
  const [said, setSaid] = useState(null);
  useEffect(() => {
    if (!said) return undefined;
    const timer = setTimeout(() => setSaid(null), 2500);
    return () => clearTimeout(timer);
  }, [said]);
  const copy = () => Promise.resolve()
    .then(() => navigator.clipboard.writeText(text ?? list.map((numbers) => numbers.map(two).join(' ')).join('\n')))
    .then(() => setSaid({ text: 'Copiado ✓' }), () => setSaid({ text: 'Não copiou' }));
  return html`<button type="button" class=${kind} aria-live="polite" onClick=${copy}>${said?.text ?? label}</button>`;
}

export const Bar = ({ share, thin }) => html`<span class="bar ${thin ? 'thin' : ''}"><span style=${{ width: `${Math.min(100, 100 * share)}%` }}></span></span>`;

export const Bars = ({ rows, width = 110 }) => html`<div class="stack" style="gap: 10px">
  ${rows.map(({ label, share, text }) => html`<div key=${label} class="bar-line"><span style="width: ${width}px; flex: none">${label}</span><${Bar} share=${share} /><strong style="min-width: 52px; text-align: right">${text}</strong></div>`)}
</div>`;

export const insideCount = (checks) => checks.filter((check) => check.inside).length;
export const insideText = (checks) => `${insideCount(checks)} de ${checks.length} padrões na faixa normal`;

export const Checks = ({ checks }) => html`<div class="checks">
  ${checks.map((check) => html`<div key=${check.key} class="check">
    <p class="muted small">${check.label}</p>
    <p><strong>${check.value}</strong> <span class=${check.inside ? 'good' : 'warn'} style="font-weight: 600">${check.inside ? 'na faixa' : 'fora'}</span></p>
    <p class="muted small">Normal: ${check.low} a ${check.high}</p>
  </div>`)}
</div>`;

const SHOWN_AT_FIRST = 8;

// Resultado em destaque: os premiados de um lado, o cartão escolhido no volante do outro.
export function Result({ subtitle, prized, value, drawn, showLot }) {
  const [picked, setPicked] = useState(null);
  const [all, setAll] = useState(false);
  const id = (card) => `${card.lot}-${card.card}`;
  const current = prized.find((card) => id(card) === picked) ?? prized[0];
  const shown = all ? prized : prized.slice(0, SHOWN_AT_FIRST);
  const title = prized.length
    ? `${plural(prized.length, 'cartão premiado', 'cartões premiados')}. O melhor fez ${prized[0].hits}.`
    : 'Nenhum cartão premiado.';
  const state = (n) => {
    if (!current) return drawn.includes(n) ? 'hit' : '';
    if (!current.numbers.includes(n)) return '';
    return drawn.includes(n) ? 'hit' : 'played';
  };
  return html`<section class="box row" style="gap: 32px">
    <div class="stack" style="flex: 1.3 1 330px">
      <p class="muted">${subtitle}</p>
      <h1 style="font-size: clamp(27px, 5vw, 40px)">${title}</h1>
      ${prized.length > 0 && html`<p class="good" style="font-size: 20px; font-weight: 700">Prêmio somado: ${money(value)}</p>`}
      <div class="stack" style="gap: 4px">
        ${shown.map((card) => html`<button key=${id(card)} type="button" class="pick ${card === current ? 'on' : ''}" aria-pressed=${String(card === current)} onClick=${() => setPicked(id(card))}>
          <strong style="flex: 1 1 90px">Cartão ${card.card}${showLot && html`<span class="muted small" style="font-weight: 500"> do lote ${card.lot}</span>`}</strong>
          <span class="good" style="font-weight: 700">${card.hits} acertos</span>
          <span style="min-width: 92px; text-align: right; white-space: nowrap">${money(card.value)}</span>
        </button>`)}
        ${shown.length < prized.length && html`<button type="button" class="btn soft" onClick=${() => setAll(true)}>Ver os ${prized.length} premiados</button>`}
      </div>
    </div>
    <div class="stack" style="flex: 1 1 290px; align-items: center">
      <h2>${current ? `Cartão ${current.card}: ${current.hits} acertos` : 'Dezenas sorteadas'}</h2>
      <${Grid25} state=${state} />
      <p class="muted small">${current ? 'Cheia: acertou. Só contorno: jogou e não saiu.' : 'As 15 dezenas do concurso.'}</p>
    </div>
  </section>`;
}

export const LotResult = ({ lot }) => html`<${Result} key=${lot.id} subtitle="Concurso ${lot.contest}, lote ${lot.id} com ${cards(lot.cards)} de ${lot.size} dezenas" prized=${lot.prized_cards} value=${lot.value} drawn=${lot.drawn} />`;

export const cycleText = ({ missing, last }, noun = 'concurso') => {
  if (!missing.length) return `Ciclo fechado no ${noun} ${last}`;
  return `${missing.length === 1 ? 'Falta 1 dezena' : `Faltam ${missing.length} dezenas`} para fechar o ciclo: ${missing.map(two).join(', ')}`;
};
export const cycleNote = ({ missing, first, length, mean, longest }, noun = 'concurso') => [
  missing.length ? `Ciclo aberto no ${noun} ${first}, há ${plural(length, noun, `${noun}s`)}.` : `O próximo ${noun} abre outro ciclo.`,
  'Um ciclo fecha quando as 25 dezenas já saíram.',
  mean && `Em média leva ${dec(mean)} ${noun}s; o mais longo levou ${longest}.`,
].filter(Boolean).join(' ');
