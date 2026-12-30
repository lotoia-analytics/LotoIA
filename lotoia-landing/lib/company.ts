export const OFFICIAL_LANDING_HOST = "www.lotoia.chat";
export const OFFICIAL_LANDING_URL = `https://${OFFICIAL_LANDING_HOST}`;

export const COMPANY = {
  tradeName: "LotoIA",
  legalName: process.env.NEXT_PUBLIC_COMPANY_LEGAL_NAME?.trim() || "LotoIA",
  cnpj: process.env.NEXT_PUBLIC_COMPANY_CNPJ?.trim() || "04.949.548/0001-33",
  address: {
    street: "Rua G3, Tropical 3",
    city: "Água Boa",
    state: "MT",
    zipCode: "78635-000",
    country: "Brasil",
  },
  email: "ajuda@lotoia.chat",
  // Número do bot: o botão do teste grátis abre a conversa nele. Manter igual a BOT_WHATSAPP,
  // em src/lotoia/clients/constants.py.
  botWhatsapp: "5566996870388",
  // Atendimento por uma pessoa: suporte e contato.
  supportWhatsapp: "5566992358330",
  supportWhatsappDisplay: "(66) 99235-8330",
  refundPolicyDays: 7,
  pixActivationMinutes: 10,
} as const;

export function formatCompanyAddress(): string {
  const { street, city, state, zipCode, country } = COMPANY.address;
  return `${street} — ${city} - ${state} — CEP ${zipCode} — ${country}`;
}

export function supportWhatsappUrl(): string {
  return `https://wa.me/${COMPANY.supportWhatsapp}`;
}

export const FREE_TRIAL = { hours: 24, games: 2 } as const;

/** Abre com uma saudação: o bot se apresenta, e a pessoa responde TESTE. Manter igual a TRIAL_LINK. */
export function freeTrialUrl(): string {
  return `https://wa.me/${COMPANY.botWhatsapp}?text=${encodeURIComponent("Olá, quero conhecer a LotoIA")}`;
}
