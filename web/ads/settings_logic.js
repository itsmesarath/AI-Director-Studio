// Settings: the sums and the wording, with no page in them (tested with node --test).

// US dollars as the page says them.
export function money(n) {
  if (n == null || Number.isNaN(Number(n))) return "an unknown amount";
  const v = Number(n);
  return v > 0 && v < 0.01 ? "under $0.01" : "$" + v.toFixed(2);
}

export const perMillion = (p) => (p ? `$${p.in} in and $${p.out} out for a million tokens` : "price not known");

// The price of one press of a pass, as the server counted it from the request the pass builds (POST prompter/passes):
// the system text, the shot and, for a cloud Direct, the whole director skill (about 18,750 tokens). It used to be a
// guess here (3,000 tokens for Direct), which left the skill out (plan section 25, step 3).
const n = (x) => Number(x || 0).toLocaleString("en-US");

// "about $0.06 (about 4,120 tokens in)" for one counted pass; "" before the count.
export function priceWords(card) {
  if (!card) return "";
  return `${card.cost == null ? "price not known" : "about " + money(card.cost)} (about ${n(card.tokens_in)} tokens in)`;
}

// Whether a paid press waits for its price: a cloud model whose price is known, and the server's count not back yet
// (review of step 3: a press is made on a price, never while the line says it is being counted). A count that failed,
// or one for another AI, is said instead and the press is open, as it is for a model whose price nobody knows.
export const priceComing = (cloud, price) => !!(cloud && cloud.price && !price);

// Said when the count was made for another AI than the page shows: the press is refused by the server (nothing is
// sent), and the page then counts for the AI chosen now.
export const OTHER_AI = "the AI chosen in Settings has changed. A press sends nothing; it brings the price for the AI chosen now";

// One line for under the drawer's two buttons, when a cloud model is chosen. `price`: the server's count,
// {ai, style, direct, why}, {failed} when it could not be counted, or null while it is being counted.
export function passLine(cloud, price) {
  if (!cloud) return "";
  const head = `Writing with ${cloud.name} (${cloud.provider_name}), paid from your account`;
  if (!cloud.price) return `${head}. The Studio does not know this model's price (type it in Settings). One press is one request.`;
  if (!price) return `${head}. Counting what one press sends. One press is one request.`;
  if (price.failed) return `${head}. One press cannot be counted now: ${String(price.failed).replace(/\.$/, "")}. One press is one request.`;
  if (cloud.model && price.ai !== cloud.model) return `${head}. One press cannot be counted now: ${OTHER_AI}. One press is one request.`;
  const why = price.why || {};
  const part = (word, c, step) => (c ? `${word} sends about ${n(c.tokens_in)} tokens${c.skill ? ", your director skill with it," : ""} and costs about ${money(c.cost)}.`
    : `${word} cannot be counted now${why[step] ? ": " + why[step].replace(/\.$/, "") : ""}.`);
  return `${head}, with no limit set on the answer. ${part("Refine", price.style, "style")} ${part("Direct", price.direct, "direct")} One press is one request.`;
}

// What a finished request used, for under the comparison.
export function usedLine(ai) {
  if (ai?.provider === "local") return (ai.fallback ? "Cloud quota reached. " : "") + `Written locally by ${ai.model} without API credits.`;
  if (!ai || !ai.usage) return "";
  const u = ai.usage;
  return `${ai.name || ai.model} used ${Number(u.in || 0).toLocaleString("en-US")} tokens in and ${Number(u.out || 0).toLocaleString("en-US")} out in ${ai.seconds} s: ${ai.cost == null ? "price not known" : "about " + money(ai.cost)}.`;
}
