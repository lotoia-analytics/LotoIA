// Bolões entre conhecidos: cotas, quem pagou, envio das apostas e do resultado no WhatsApp.
import { html, useEffect, useState } from '../vendor/htm-preact.js';
import { api, betPath, cards, dec, go, money, oneIn, pct, plural, seq, useAction, useApi } from '../core.js';
import { Bar, Big, Chips, Copy, Failure, Load, Select } from '../ui.js';

// Menor cota que a tela sugere.
const MIN_QUOTA = 5;
const MIN_SOLD = 5;
const REFRESH_MS = 10000;
const DELIVERY = { enviado: ['enviado', 'good'], na_fila: ['na fila', 'muted'], falhou: ['não chegou', 'warn'] };
const quotasText = (n) => plural(n, 'cota', 'cotas');

// 65999990000 vira (65) 99999-0000.
const phoneText = (phone) => phone.replace(/^(\d\d)(\d{5})(\d{4})$/, '($1) $2-$3');

const situation = (pool) => {
  if (pool.checked) return pool.won ? [`Prêmio: ${money(pool.prize)}`, 'good'] : ['Sem prêmio', 'muted'];
  return pool.closed ? ['Esperando o sorteio', 'warn'] : ['Montando', 'warn'];
};

const quotaPrice = (cost, count) => Math.ceil(Math.round(100 * cost) / count) / 100;
// Divisões sem centavo sobrando e a partir de R$ 5, da cota maior para a menor.
const splits = (cost, max) => seq(2, max).filter((n) => Math.round(100 * cost) % n === 0 && cost / n >= MIN_QUOTA).slice(-4);

function NewPool({ lots, max }) {
  const [lot, setLot] = useState(() => lots[0]?.id);
  const [quotas, setQuotas] = useState('10');
  const [least, setLeast] = useState(String(MIN_SOLD));
  const making = useAction();
  if (!lots.length) return html`<section class="box stack"><h2>Novo bolão</h2><p class="muted">Gere um lote de 15 a 20 dezenas para um concurso que ainda não saiu. Ele aparece aqui.</p><div><a class="btn" href="#/gerar">Gerar jogos</a></div></section>`;
  const chosen = lots.find((row) => row.id === Number(lot)) ?? lots[0];
  const count = Math.trunc(Number(quotas));
  // O mínimo digitado nunca passa do total de cotas.
  const minimum = Math.min(Math.trunc(Number(least)), count);
  const create = (event) => {
    event.preventDefault();
    const name = new FormData(event.target).get('name');
    making.run(async () => go('boloes', (await api('pools', { name, lot: chosen.id, quotas: count, min_quotas: minimum })).id));
  };
  return html`<form class="box stack" onSubmit=${create}>
    <h2>Novo bolão</h2>
    <div class="fields">
      <div><label class="lab" for="pname">Nome</label><input id="pname" name="name" class="field" maxlength="60" placeholder="Família" required /></div>
      <${Select} id="plot" label="Lote" options=${lots.map((row) => [row.id, `Lote ${row.id}: ${cards(row.cards)} de ${row.size}, concurso ${row.contest}`])} value=${chosen.id} onPick=${setLot} />
      <div><label class="lab" for="pquotas">Cotas</label><input id="pquotas" class="field" type="number" inputmode="numeric" min="1" max=${max} value=${quotas} onInput=${(event) => setQuotas(event.target.value)} required /></div>
      <div><label class="lab" for="pmin">Mínimo de cotas</label><input id="pmin" class="field" type="number" inputmode="numeric" min="1" max=${max} value=${least} onInput=${(event) => setLeast(event.target.value)} required /></div>
    </div>
    ${splits(chosen.cost, max).length > 0 && html`<div class="chips" role="group" aria-label="Sugestões de divisão">${splits(chosen.cost, max).map((n) => html`<button key=${n} type="button" class="chip ${n === count ? 'on' : ''}" aria-pressed=${String(n === count)} onClick=${() => setQuotas(String(n))}>${n} de ${money(chosen.cost / n)}</button>`)}</div>`}
    ${count >= 1 && count <= max && html`<p>O lote custa ${money(chosen.cost)}. Cada cota sai por <strong>${money(quotaPrice(chosen.cost, count))}</strong>.${minimum >= 1 && ` As apostas só são enviadas com ${plural(minimum, 'cota vendida', 'cotas vendidas')} ou mais.`}</p>`}
    <${Failure}>${making.error}<//>
    <div><button class="btn" disabled=${making.busy}>${making.busy ? 'Criando…' : 'Criar bolão'}</button></div>
  </form>`;
}

const drawText = (at) => new Date(at).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo', weekday: 'short', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });

// Um quadro por bolão, com o que se conta a quem quer entrar.
function Showcase({ pool, next }) {
  const upcoming = pool.contest === next.contest;
  const free = pool.quotas - pool.taken;
  return html`<a class="door stack" style="gap: 12px" href="#/boloes/${pool.id}">
    <div class="head" style="gap: 4px 12px"><strong style="font-size: 19px">${pool.name}</strong><strong class="small ${situation(pool)[1]}">${situation(pool)[0]}</strong></div>
    <div><p>Concurso ${pool.contest}${upcoming ? `, ${drawText(next.at)}` : ''}</p>
      ${upcoming && next.estimate && html`<p class="good" style="font-weight: 700">Prêmio estimado: ${money(next.estimate)}</p>`}
      <p class="muted small">${cards(pool.cards)} de ${pool.size} dezenas</p></div>
    <div><p>${pool.closed ? 'Cotas fechadas' : free ? html`<strong>${plural(free, 'cota livre', 'cotas livres')}</strong> de ${pool.quotas}` : 'Todas as cotas têm dono'}, ${money(pool.price)} cada</p>
      <${Bar} share=${pool.closed ? 1 : pool.taken / pool.quotas} thin=${true} />
      <p class="small ${pool.missing > 0 ? 'warn' : 'muted'}">${pool.missing > 0 ? `Falta receber ${money(pool.missing)}` : pool.people ? 'Todos pagaram' : 'Ninguém entrou ainda'}</p></div>
  </a>`;
}

function Simulator({ max }) {
  const prices = useApi('prices');
  const [amount, setAmount] = useState('20');
  const [size, setSize] = useState(15);
  const [quotas, setQuotas] = useState('10');
  const count = Math.trunc(Number(amount));
  const shares = Math.trunc(Number(quotas));
  const valid = count >= 1 && count <= 100 && shares >= 1 && shares <= max;
  return html`<section class="box stack"><h2>Simulador</h2><${Load} from=${prices}>${({ sizes }) => {
    const row = sizes.find((one) => one.size === size);
    const cost = row.price * count;
    return html`
      <div class="fields">
        <div><label class="lab" for="samount">Cartões</label><input id="samount" class="field" type="number" inputmode="numeric" min="1" max="100" value=${amount} onInput=${(event) => setAmount(event.target.value)} /></div>
        <div><label class="lab" for="squotas">Cotas</label><input id="squotas" class="field" type="number" inputmode="numeric" min="1" max=${max} value=${quotas} onInput=${(event) => setQuotas(event.target.value)} /></div>
      </div>
      <${Chips} label="Dezenas por cartão" options=${sizes.map((one) => [one.size, `${one.size} dezenas`])} value=${size} onPick=${setSize} />
      ${valid ? html`<div class="row" style="gap: 20px 48px" aria-live="polite">
        <${Big} value=${money(cost)}>custo do bolão<//>
        <${Big} value=${money(quotaPrice(cost, shares))}>cada cota<//>
        <${Big} value=${chanceText(1 - (1 - row.chance) ** count)}>de chance de algum prêmio<//>
        <${Big} value=${oneIn(row.one_in / count)}>chance dos 15 acertos<//>
      </div><p class="muted small">Quase todo prêmio é de 11 ou 12 acertos, que paga pouco. A chance de algum prêmio é aproximada: muda se os cartões forem parecidos.</p>`
        : html`<p class="note bad">Use de 1 a 100 cartões e de 1 a ${max} cotas.</p>`}`;
  }}<//></section>`;
}

const chanceText = (share) => (share > 0.999 ? 'mais de 99,9%' : pct(share));
const signed = (value) => `${value > 0 ? '+' : ''}${dec(value, 2)}`;

const History = ({ people }) => html`<section class="box stack">
  <h2>Quanto cada um gastou, em R$</h2>
  <div class="scroll"><table>
    <thead><tr><th scope="col">Nome</th><th scope="col">Gastou</th><th scope="col">Voltou</th><th scope="col">Saldo</th></tr></thead>
    <tbody>${people.map((person) => html`<tr key=${person.name}><th scope="row" style="font-weight: 600; white-space: normal">${person.name}<br /><span class="muted small" style="font-weight: 400">${plural(person.pools, 'bolão', 'bolões')}</span></th><td>${dec(person.spent, 2)}</td><td>${dec(person.back, 2)}</td><td class=${person.back > person.spent ? 'good' : person.back < person.spent ? 'warn' : ''}>${signed(person.back - person.spent)}</td></tr>`)}</tbody>
  </table></div>
  <p class="muted small">Só os bolões já enviados.${people.some((person) => person.waiting) ? ' Os que esperam o sorteio já contam no gasto.' : ''}${people.some((person) => person.unknown) ? ' Há prêmio sem valor publicado, ainda fora da conta.' : ''}</p>
</section>`;

function PersonForm({ start, room, locked, label, busy, onSave, onCancel, id }) {
  const save = (event) => {
    event.preventDefault();
    const { target } = event;
    const form = new FormData(target);
    onSave({ name: form.get('name'), phone: form.get('phone'), quotas: locked ? start.quotas : Number(form.get('quotas')) }, () => target.reset());
  };
  return html`<form class="stack" onSubmit=${save}>
    <div class="fields">
      <div><label class="lab" for="${id}-name">Nome</label><input id="${id}-name" name="name" class="field" maxlength="60" value=${start.name} required /></div>
      <div><label class="lab" for="${id}-phone">WhatsApp</label><input id="${id}-phone" name="phone" class="field" type="tel" inputmode="tel" placeholder="65 99999-0000" value=${start.phone && phoneText(start.phone)} required /></div>
      ${!locked && html`<div><label class="lab" for="${id}-quotas">Cotas</label><input id="${id}-quotas" name="quotas" class="field" type="number" inputmode="numeric" min="1" max=${room} value=${start.quotas} required /></div>`}
    </div>
    <div class="chips"><button class="btn" disabled=${busy}>${label}</button>${onCancel && html`<button type="button" class="btn soft" onClick=${onCancel}>Cancelar</button>`}</div>
  </form>`;
}

const Sent = ({ what, state }) => state && html`<span class="small ${DELIVERY[state][1]}">${what}: ${DELIVERY[state][0]}</span>`;

function Person({ pool, person, act, busy }) {
  const [editing, setEditing] = useState(false);
  const path = `members/${person.id}`;
  if (editing) return html`<div class="person"><${PersonForm} id="m${person.id}" start=${person} room=${person.quotas + pool.quotas - pool.taken} locked=${pool.closed} label="Salvar" busy=${busy} onCancel=${() => setEditing(false)} onSave=${(body) => act(path, body, () => setEditing(false))} /></div>`;
  return html`<div class="person">
    <div><strong>${person.name}</strong><p class="muted small">${phoneText(person.phone)}</p>
      <div style="display: flex; flex-wrap: wrap; gap: 0 14px"><${Sent} what="Apostas" state=${person.bets} /><${Sent} what="Resultado" state=${person.result} /></div></div>
    <div><strong>${quotasText(person.quotas)}</strong><p class="muted small">${money(person.due)}</p></div>
    ${pool.won > 0 && html`<div><strong class="good">${money(person.share)}</strong><p class="muted small">parte do prêmio</p></div>`}
    <div class="chips">
      <button type="button" class="chip ${person.paid ? 'on' : ''}" aria-pressed=${String(person.paid)} disabled=${busy} onClick=${() => act(`${path}/paid`, { paid: !person.paid })}>${person.paid ? '✓ Pagou' : 'Marcar pago'}</button>
      <button type="button" class="chip" disabled=${busy} onClick=${() => setEditing(true)}>Editar</button>
      ${!pool.closed && html`<button type="button" class="chip" disabled=${busy} onClick=${() => act(`${path}/remove`, {})}>Tirar</button>`}
    </div>
  </div>`;
}

function People({ pool, act, busy }) {
  const free = pool.quotas - pool.taken;
  const add = (body, done) => act('members', body, done);
  return html`<section class="box stack" style="flex: 1.6 1 420px">
    <div class="head"><h2>Participantes</h2><span class=${free && !pool.closed ? 'warn' : 'muted'}>${free && pool.closed ? `${quotasText(free)} de ${pool.quotas} com você` : free ? `${plural(free, 'cota livre', 'cotas livres')} de ${pool.quotas}` : `${quotasText(pool.quotas)}, todas com dono`}</span></div>
    ${pool.members.length > 0 && html`<div>${pool.members.map((person) => html`<${Person} key=${person.id} pool=${pool} person=${person} act=${act} busy=${busy} />`)}</div>`}
    ${!pool.closed && free > 0 && html`
      ${pool.known.length > 0 && html`<div class="stack" style="gap: 8px"><p class="muted small">De outros bolões, toque para pôr:</p><div class="chips">${pool.known.map((person) => html`<button key=${person.phone} type="button" class="chip" disabled=${busy} onClick=${() => add({ ...person, quotas: Math.min(person.quotas, free) })}>+ ${person.name}</button>`)}</div></div>`}
      <${PersonForm} id="new" start=${{ quotas: 1 }} room=${free} label="Pôr no bolão" busy=${busy} onSave=${add} />`}
  </section>`;
}

const Step = ({ n, done, title, children }) => html`<div class="step ${done ? 'done' : ''}"><i>${done ? '✓' : n}</i><div class="stack" style="gap: 8px"><strong>${title}</strong>${children}</div></div>`;

function Steps({ pool, act, busy }) {
  const [asking, setAsking] = useState(false);
  const free = pool.quotas - pool.taken;
  const enough = pool.taken >= pool.min_quotas;
  const some = pool.placed > 0;
  const part = some && pool.placed < pool.cards;
  const failed = pool.members.some((person) => (pool.checked ? person.result : person.bets) === 'falhou');
  const people = plural(pool.people, 'pessoa', 'pessoas');
  return html`<section class="box stack" style="flex: 1 1 320px; gap: 20px">
    <h2>Andamento</h2>
    <${Step} n="1" done=${enough} title="Vender as cotas"><p class="small ${enough ? 'muted' : 'warn'}">${enough
      ? free ? `Mínimo de ${pool.min_quotas} atingido. ${free === 1 ? 'A cota livre fica' : `As ${free} cotas livres ficam`} com você.` : 'Todas as cotas têm dono.'
      : `Vendidas ${pool.taken} de no mínimo ${pool.min_quotas}. Falta vender ${quotasText(pool.min_quotas - pool.taken)} para poder enviar.`}</p><//>
    <${Step} n="2" done=${some && !part} title="Registrar no app da Caixa"><p class="muted small">${some && !part ? `${cards(pool.cards)}, ${money(pool.cost)}.` : `${pool.placed} de ${cards(pool.cards)} marcados. Depois de pagar no app, marque aqui: só os marcados vão para o grupo.`}</p>
      ${(!some || part) && !pool.drawn_already && html`<div class="chips"><button type="button" class="chip" disabled=${busy} onClick=${() => act('placed', {})}>Já registrei todos</button><a class="chip" href=${betPath(pool.lot)}>Um por um</a></div>`}<//>
    <${Step} n="3" done=${pool.closed} title="Enviar as apostas no WhatsApp">
      ${pool.closed ? html`<p class="muted small">As cotas estão fechadas.</p>`
        : pool.drawn_already ? html`<p class="warn small">O concurso ${pool.contest} já saiu.</p>`
        : asking ? html`${part && html`<p class="note bad">Só ${pool.placed} de ${cards(pool.cards)} foram marcados. O bolão fica com esses, e cada cota passa a ${money(pool.marked_price)}.</p>`}<p>Mandar a mensagem agora para ${people}? Depois disso as cotas não mudam${free ? `, e ${free === 1 ? 'a livre fica' : `as ${free} livres ficam`} com você` : ''}.</p><div class="chips"><button type="button" class="btn" disabled=${busy} onClick=${() => act('send', {}, () => setAsking(false))}>Sim, enviar</button><button type="button" class="btn soft" onClick=${() => setAsking(false)}>Ainda não</button></div>`
        : html`<div><button type="button" class="btn" disabled=${busy || !enough || !some || !pool.people} onClick=${() => setAsking(true)}>Enviar para ${people}</button></div>`}<//>
    <${Step} n="4" done=${pool.checked} title="Resultado"><p class="muted small">${pool.checked
      ? pool.won ? `${plural(pool.won, 'cartão premiado', 'cartões premiados')}. Prêmio: ${money(pool.prize)}.` : `O melhor cartão fez ${pool.best} acertos.`
      : `Vai sozinho para todos depois do concurso ${pool.contest}, com os acertos e a parte de cada um.`}</p><//>
    ${failed && html`<div class="note bad stack" style="gap: 10px"><p>Alguém não recebeu. Confira o número e tente de novo.</p><div><button type="button" class="btn" disabled=${busy} onClick=${() => act('retry', {})}>Tentar de novo</button></div></div>`}
  </section>`;
}

const Message = ({ pool }) => pool.message && html`<section class="box stack">
  <div class="head"><h2>${pool.checked ? 'Mensagem do resultado' : 'Mensagem das apostas'}</h2><${Copy} key=${pool.message} kind="chip" text=${pool.message} label="Copiar" /></div>
  <p class="muted small">Exemplo de ${pool.members[0].name}. Cada um recebe com o próprio nome e as próprias cotas.</p>
  <pre class="message">${pool.message}</pre>
</section>`;

function Remove({ pool, act, busy }) {
  const [asking, setAsking] = useState(false);
  if (pool.closed) return null;
  if (!asking) return html`<div><button type="button" class="chip" onClick=${() => setAsking(true)}>Excluir bolão</button></div>`;
  return html`<div class="note head"><span>Excluir "${pool.name}" e os participantes dele? O lote continua no Histórico.</span><div class="chips"><button type="button" class="btn" disabled=${busy} onClick=${() => act('delete', {}, () => go('boloes'))}>Excluir</button><button type="button" class="btn soft" onClick=${() => setAsking(false)}>Cancelar</button></div></div>`;
}

function PoolPage({ start, reload }) {
  const [pool, setPool] = useState(start);
  const saving = useAction();
  useEffect(() => setPool(start), [start]);
  const queued = pool.members.some((person) => person.bets === 'na_fila' || person.result === 'na_fila');
  useEffect(() => {
    if (!queued) return undefined;
    const timer = setInterval(reload, REFRESH_MS);
    return () => clearInterval(timer);
  }, [queued, reload]);
  const act = (path, body, done) => saving.run(async () => {
    const saved = await api(`pools/${pool.id}/${path}`, body);
    if (saved.members) setPool(saved);
    done?.();
  });
  const parts = { pool, act, busy: saving.busy };
  return html`
    <div class="stack tight"><h1>Bolão ${pool.name}</h1><p class="muted">Concurso ${pool.contest}, <a href="#/historico/${pool.lot}" style="color: inherit">lote ${pool.lot}</a> com ${cards(pool.cards)} de ${pool.size} dezenas</p></div>
    <section class="box row" style="gap: 20px 48px">
      <${Big} value=${money(pool.cost)}>custo das apostas<//>
      <${Big} value=${money(pool.price)}>cada cota<//>
      <${Big} value=${html`<span class=${pool.missing > 0 ? 'warn' : 'good'}>${money(pool.missing)}</span>`}>falta receber<//>
      ${pool.won > 0 && html`<${Big} value=${html`<span class="good">${money(pool.prize)}</span>`}>prêmio do bolão<//>`}
    </section>
    <${Failure}>${saving.error}<//>
    <div class="row"><${People} ...${parts} /><${Steps} ...${parts} /></div>
    <${Message} pool=${pool} />
    <${Remove} ...${parts} />`;
}

function One({ id }) {
  const view = useApi(`pools/${id}`);
  return html`<div class="page"><a class="muted" href="#/boloes">Voltar aos bolões</a><${Load} from=${view}>${(pool) => html`<${PoolPage} start=${pool} reload=${view.reload} />`}<//></div>`;
}

function All() {
  const view = useApi('pools');
  return html`<div class="page"><h1>Bolões</h1><${Load} from=${view}>${(data) => html`
    ${data.pools.length > 0 && html`<div class="doors">${data.pools.map((pool) => html`<${Showcase} key=${pool.id} pool=${pool} next=${data.next} />`)}</div>`}
    <${NewPool} lots=${data.lots} max=${data.max_quotas} />
    <${Simulator} max=${data.max_quotas} />
    ${data.history.length > 0 && html`<${History} people=${data.history} />`}
    <p class="muted small">Para você e seus conhecidos. As apostas são registradas por você, no app da Caixa, e o prêmio sai no seu nome.</p>`}<//></div>`;
}

export const Boloes = ({ route }) => (route[0] ? html`<${One} key=${route[0]} id=${route[0]} />` : html`<${All} />`);
