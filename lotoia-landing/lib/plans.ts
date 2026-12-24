export type PlanId = "completo";

export type Plan = {
  id: PlanId;
  name: string;
  price: number;
  subscriptionDays: number;
  dailyGames: number;
};

export const OFFICIAL_PLAN_IDS: PlanId[] = ["completo"];

export const PLANS: Plan[] = [
  {
    id: "completo",
    name: "LotoIA",
    price: 9.9,
    subscriptionDays: 30,
    dailyGames: 30,
  },
];

export function getPlanById(planId: string): Plan | undefined {
  return PLANS.find((plan) => plan.id === planId);
}

export function isOfficialPlan(planId: string): planId is PlanId {
  return OFFICIAL_PLAN_IDS.includes(planId as PlanId);
}

export function formatPrice(price: number): string {
  return price.toFixed(2).replace(".", ",");
}
