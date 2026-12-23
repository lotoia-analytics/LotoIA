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
</style>
"""
