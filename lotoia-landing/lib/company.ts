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
  supportWhatsapp: "5565996694266",
  supportWhatsappDisplay: "(65) 99669-4266",
  // Número conectado ao bot: é para ele que o botão do teste grátis abre a conversa.
  botWhatsapp: "5566992358330",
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

export const FREE_TRIAL = { hours: 24, games: 10 } as const;

/** O texto pronto precisa casar com is_trial_request, em src/lotoia/clients/free_trial.py. */
export function freeTrialUrl(): string {
  return `https://wa.me/${COMPANY.botWhatsapp}?text=${encodeURIComponent("TESTE LotoIA")}`;
}
