// Quanto foi apostado, quanto voltou e o saldo, mês a mês.
import { html, useState } from '../vendor/htm-preact.js';
import { cards, day, downloadCsv, money, plural, useApi } from '../core.js';
import { Big, Load, Select } from '../ui.js';

const CAIXA = { path: 'money', base: '#/historico', where: 'Abra um lote, toque em Apostar e marque "Já joguei" em cada cartão que você pagou na Caixa.' };
const TURBO = { path: 'turbo/money', base: '#/turbo/historico', where: 'Abra um lote no Histórico, escolha o valor por cartão e toque em "Já joguei".' };

const MONTHS = ['Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho', 'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro'];
const monthName = (key) => `${MONTHS[Number(key.slice(5)) - 1]} de ${key.slice(0, 4)}`;
const signed = (value) => `${value > 0 ? '+' : ''}${money(value)}`;
// Na tabela, sem o R$: as quatro colunas cabem no celular.
const plain = (value) => value.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const signedPlain = (value) => `${value > 0 ? '+' : ''}${plain(value)}`;
const tone = (value) => (value > 0 ? 'good' : value < 0 ? 'warn' : '');
const unknownText = (n) => plural(n, 'prêmio a divulgar', 'prêmios a divulgar');

const status = (bet) => {
  if (bet.unknown) return [unknownText(bet.unknown), 'warn'];
  if (bet.back) return [money(bet.back), 'good'];
  return bet.waiting ? ['Esperando sorteio', 'warn'] : ['Sem prêmio', 'muted'];
};

const Month = ({ month }) => html`<section class="box stack">
  <h2>${monthName(month.month)}</h2>
  <div class="row" style="gap: 20px 48px">
    <${Big} value=${money(month.spent)}>apostado em ${cards(month.cards)}<//>
    <${Big} value=${money(month.back)}>voltou em prêmios<//>
    <${Big} value=${html`<span class=${tone(month.balance)}>${signed(month.balance)}</span>`}>saldo do mês<//>
  </div>
  ${month.waiting > 0 && html`<p class="note">${money(month.waiting)} ainda esperam sorteio. O saldo pode mudar.</p>`}
  ${month.unknown > 0 && html`<p class="note">${unknownText(month.unknown)}: o valor entra no saldo quando a Caixa publicar.</p>`}
</section>`;

const Bets = ({ bets, base }) => html`<section class="box stack" style="flex: 1.4 1 380px">
  <h2>Apostas do mês</h2>
  <div>${bets.map((bet) => html`<div key=${bet.lot} style="display: flex; gap: 16px; align-items: center; padding: 12px 0; border-top: 1px solid var(--line)">
    <div style="flex: 1"><a href="${base}/${bet.lot}" style="color: inherit; font-weight: 700">Lote ${bet.lot}</a><p class="muted small">${cards(bet.cards)} de ${bet.size}${bet.contest ? `, concurso ${bet.contest}` : ''}, em ${day(bet.at)}</p></div>
    <div style="text-align: right; flex: none; max-width: 50%"><strong class=${status(bet)[1]}>${status(bet)[0]}</strong><p class="muted small">apostado ${money(bet.spent)}</p></div>
  </div>`)}</div>
</section>`;

const History = ({ months, total }) => html`<section class="box stack" style="flex: 1 1 380px">
  <div class="head"><h2>Mês a mês, em R$</h2><button type="button" class="chip" onClick=${() => downloadCsv('gastos', ['Mês', 'Apostado', 'Prêmios', 'Saldo'], months.map((m) => [monthName(m.month), money(m.spent), money(m.back), money(m.balance)]))}>Baixar CSV</button></div>
  <div class="scroll"><table>
    <thead><tr><th scope="col">Mês</th><th scope="col">Apostado</th><th scope="col">Prêmios</th><th scope="col">Saldo</th></tr></thead>
    <tbody>${months.map((m) => html`<tr key=${m.month}><th scope="row" style="font-weight: 600">${MONTHS[Number(m.month.slice(5)) - 1].slice(0, 3)}/${m.month.slice(0, 4)}</th><td>${plain(m.spent)}</td><td>${plain(m.back)}</td><td class=${tone(m.balance)}>${signedPlain(m.balance)}</td></tr>`)}
      <tr><th scope="row">Total</th><td><strong>${plain(total.spent)}</strong></td><td><strong>${plain(total.back)}</strong></td><td><strong class=${tone(total.balance)}>${signedPlain(total.balance)}</strong></td></tr></tbody>
  </table></div>
</section>`;

function Ledger({ data, lottery }) {
  const [picked, setPicked] = useState(null);
  const { months, total } = data;
  if (!months.length) return html`<section class="box stack"><h2>Nenhuma aposta marcada ainda</h2><p class="muted">${lottery.where}</p><div><a class="btn" href=${lottery.base}>Abrir o Histórico</a></div></section>`;
  const month = months.find((m) => m.month === picked) ?? months[0];
  return html`
    ${months.length > 1 && html`<div style="max-width: 280px"><${Select} id="month" label="Mês" options=${months.map((m) => [m.month, monthName(m.month)])} value=${month.month} onPick=${setPicked} /></div>`}
    <${Month} month=${month} />
    <div class="row"><${Bets} bets=${month.bets} base=${lottery.base} /><${History} months=${months} total=${total} /></div>
    <p class="muted small">Só entra o que você marcou com "Já joguei". O prêmio conta no mês da aposta.${lottery === CAIXA && ' Os cartões de bolão ficam em Bolões.'}</p>`;
}

const Money = ({ lottery, title }) => {
  const view = useApi(lottery.path);
  return html`<div class="page"><h1>${title}</h1><${Load} from=${view}>${(data) => html`<${Ledger} data=${data} lottery=${lottery} />`}<//></div>`;
};

export const Gastos = () => html`<${Money} lottery=${CAIXA} title="Gastos e prêmios" />`;
export const TurboGastos = () => html`<${Money} lottery=${TURBO} title="Gastos e prêmios da Lotofácil Turbo" />`;
