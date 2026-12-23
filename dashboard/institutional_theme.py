"""Cores e estilos do painel, com a paleta do kit oficial da marca LotoIA."""

PANEL_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800&display=swap');
:root {
    --lotoia-ink: #050A30;
    --lotoia-muted: #56597E;
    --lotoia-blue: #2337F5;
    --lotoia-soft: #F3F2FF;
    --lotoia-line: #E2E1F7;
}
html, body, .stApp, .stApp button, .stApp input, .stApp textarea,
.stApp [data-testid="stMarkdownContainer"], .stApp [data-testid="stMetricValue"] {
    font-family: Inter, "Source Sans Pro", sans-serif;
}
section[data-testid="stMain"] .block-container {
    max-width: 1280px;
    padding: 3.2rem 2rem 2rem;
}
.stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5 {
    font-family: Inter, "Source Sans Pro", sans-serif;
    font-weight: 700;
    letter-spacing: -0.03em;
}

/* Menu lateral */
section[data-testid="stSidebar"] { background: var(--lotoia-soft); }
/* Logo e menu primeiro; usuário, Sair e versão ficam embaixo. */
section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] > div:has(img),
section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] > div[class*="st-key-nav_"],
section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] > div:has([class*="st-key-nav_"]) {
    order: -1;
}
section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"],
section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] {
    width: 100%;
    min-height: 44px;
    justify-content: flex-start;
    padding: 0 14px;
    border: 0;
    border-radius: 10px;
}
section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] {
    background: transparent;
    color: var(--lotoia-ink);
}
section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"]:hover {
    background: var(--lotoia-line);
}
section[data-testid="stSidebar"] button p { font-weight: 600; }

/* Quadros, botões e tabelas */
div[data-testid="stMetric"] {
    background: var(--lotoia-soft);
    border-radius: 14px;
    padding: 0.85rem 1rem;
}
div[data-testid="stMetric"] label { color: var(--lotoia-muted); }
div[data-testid="stMetric"] [data-testid="stMetricValue"] {
    font-weight: 800;
    letter-spacing: -0.03em;
}
section[data-testid="stMain"] .stButton > button {
    min-height: 44px;
    border-radius: 10px;
}
section[data-testid="stMain"] .stButton > button p { font-weight: 600; }

/* Resultado em destaque */
.lotoia-hero {
    display: flex;
    flex-wrap: wrap;
    gap: 32px 40px;
    align-items: flex-end;
    padding: 36px 40px;
    margin-bottom: 12px;
    border-radius: 16px;
    background: var(--lotoia-blue);
    color: #FFFFFF;
}
.lotoia-hero p { margin: 0; font-size: 16px; color: #FFFFFF; }
.lotoia-hero-text {
    flex: 2 1 340px;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 10px;
}
.lotoia-hero-title {
    margin: 6px 0 10px;
    font-size: clamp(30px, 4vw, 48px);
    font-weight: 800;
    line-height: 1.05;
    letter-spacing: -0.03em;
}
.lotoia-hero-prize { text-wrap: balance; font-size: 22px; font-weight: 700; color: #FFFFFF; }
.lotoia-hero-chart { flex: 1 1 240px; min-width: 0; }
.lotoia-hero-chart > div { display: flex; align-items: flex-end; gap: 10px; }
.lotoia-hero-chart > p { margin-top: 8px; font-size: 14px; }
.lotoia-hero-bar {
    flex: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 6px;
}
.lotoia-hero-bar strong { font-size: 24px; line-height: 1.2; }
.lotoia-hero-bar div { width: 100%; border-radius: 8px 8px 0 0; background: #FFFFFF; }
.lotoia-hero-bar span { font-size: 14px; }
.lotoia-balls { display: flex; flex-wrap: wrap; gap: 5px; }
.lotoia-ball {
    width: 32px;
    height: 32px;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    background: #EFEFF6;
    color: var(--lotoia-muted);
    font-size: 14px;
    font-weight: 600;
}
.lotoia-ball-hit { background: var(--lotoia-blue); color: #FFFFFF; }
.lotoia-hero .lotoia-ball {
    width: 38px;
    height: 38px;
    background: #FFFFFF;
    color: var(--lotoia-ink);
}
.lotoia-prized {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px 20px;
    padding: 10px 0;
    border-bottom: 1px solid var(--lotoia-line);
}
.lotoia-prized:last-child { margin-bottom: 28px; }
.lotoia-prized strong { width: 160px; font-weight: 600; }
.lotoia-prized em {
    width: 84px;
    font-style: normal;
    font-weight: 700;
    color: var(--lotoia-blue);
}
.lotoia-prize { width: 116px; font-weight: 700; }
.lotoia-prized .lotoia-balls { flex: 1 1 300px; }

/* Fileira de loterias */
.lotoia-lotteries { display: flex; gap: 8px; overflow-x: auto; padding: 4px 0 14px; }
.lotoia-lottery {
    flex: 1 0 96px;
    display: flex;
    flex-direction: column;
    justify-content: flex-end;
    gap: 2px;
    padding: 12px 8px;
    border-radius: 14px;
    background: var(--lotoia-soft);
    color: var(--lotoia-muted);
    font-size: 13px;
}
.lotoia-lottery i { width: 14px; height: 14px; border-radius: 50%; margin-bottom: auto; }
.lotoia-lottery strong { font-size: 13px; color: var(--lotoia-ink); white-space: nowrap; }
.lotoia-lottery-on {
    flex: 0 0 190px;
    padding: 14px;
    background: var(--lotoia-ink);
    color: #FFFFFF;
}
.lotoia-lottery-on strong { font-size: 18px; color: #FFFFFF; }
.lotoia-lottery-on em { margin: 6px 0; font-style: normal; font-size: 18px; font-weight: 700; }

/* Consultas */
.lotoia-ticket {
    display: grid;
    grid-template-columns: 20px repeat(5, minmax(0, 56px));
    gap: 6px;
    align-items: center;
    margin-bottom: 10px;
}
.lotoia-ticket small { text-align: center; color: var(--lotoia-muted); font-size: 13px; }
.lotoia-ticket b {
    display: flex;
    align-items: center;
    justify-content: center;
    height: 48px;
    border-radius: 10px;
    border: 1px solid var(--lotoia-line);
    color: var(--lotoia-muted);
    font-weight: 600;
}
.lotoia-ticket b.on { background: var(--lotoia-blue); border-color: var(--lotoia-blue); color: #FFFFFF; }
.lotoia-score {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 4px 12px;
    padding: 16px 20px;
    border-radius: 14px;
    background: var(--lotoia-blue);
    color: #FFFFFF;
}
.lotoia-score strong { font-size: 30px; font-weight: 800; letter-spacing: -0.03em; }
.lotoia-score div { flex: 1 0 100%; height: 6px; border-radius: 3px; background: rgba(255, 255, 255, 0.3); }
.lotoia-score i { display: block; height: 100%; border-radius: 3px; background: #FFFFFF; }
.lotoia-checks {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
    gap: 8px;
    margin: 10px 0 20px;
}
.lotoia-checks > div {
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    padding: 10px 12px;
    border-radius: 10px;
}
.lotoia-checks span { font-size: 13px; line-height: 1.3; color: var(--lotoia-ink); }
.lotoia-checks strong { display: flex; justify-content: space-between; font-size: 22px; }
.lotoia-checks em { font-style: normal; }
.lotoia-checks small { font-size: 12px; color: var(--lotoia-muted); }
.lotoia-checks .in, .lotoia-grid td.in { background: #E9F8F0; }
.lotoia-checks .out, .lotoia-grid td.out { background: #FDECEC; }
.lotoia-checks .in strong, .lotoia-grid td.in { color: #0B6B3F; }
.lotoia-checks .out strong, .lotoia-grid td.out { color: #B42318; }
.lotoia-numbers {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(92px, 1fr));
    gap: 8px;
    margin: 6px 0 12px;
}
.lotoia-numbers > div {
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 10px 6px;
    border-radius: 12px;
    background: var(--lotoia-soft);
    color: var(--lotoia-ink);
}
.lotoia-numbers strong { font-size: 22px; line-height: 1.2; }
.lotoia-numbers small { font-size: 12px; }
.lotoia-numbers div div { width: 80%; height: 5px; margin-top: 6px; border-radius: 3px; background: var(--lotoia-line); }
.lotoia-numbers i { display: block; height: 100%; border-radius: 3px; background: var(--lotoia-blue); }
.lotoia-numbers .above i { background: #FFFFFF; }
.lotoia-numbers .above div { background: rgba(255, 255, 255, 0.3); }
.lotoia-numbers .above { background: var(--lotoia-blue); color: #FFFFFF; }
.lotoia-numbers .below { background: #FFE3C7; }
.lotoia-scroll { overflow: auto; max-height: 640px; margin-bottom: 10px; }
.stApp .lotoia-grid { border-collapse: separate; border-spacing: 2px; margin: 0; font-size: 13px; }
.stApp .lotoia-grid th, .stApp .lotoia-grid td {
    padding: 6px;
    border: 0;
    text-align: center;
    white-space: nowrap;
}
.stApp .lotoia-grid th { color: var(--lotoia-muted); font-weight: 600; background: #FFFFFF; }
.stApp .lotoia-grid thead th { position: sticky; top: 0; z-index: 1; }
.stApp .lotoia-grid td { border-radius: 6px; }
.stApp .lotoia-grid th:first-child, .stApp .lotoia-grid td:first-child {
    position: sticky;
    left: 0;
    z-index: 2;
    background: #FFFFFF;
    text-align: left;
}
.stApp .lotoia-moves tbody td { min-width: 32px; background: var(--lotoia-soft); }
.stApp .lotoia-moves tbody td.on { background: var(--lotoia-blue); color: #FFFFFF; }
.stApp .lotoia-moves .cycle td { background: #E9F8F0; color: #0B6B3F; text-align: left; }
</style>
"""
