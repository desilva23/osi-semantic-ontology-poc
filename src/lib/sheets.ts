export type Sheet = {
  n: string;
  href: string;
  title: string;
  short: string;
  /** What the presenter says on this sheet in Demo mode. */
  say: string;
};

export const SHEETS: Sheet[] = [
  {
    n: "01", href: "/", title: "The problem", short: "Problem",
    say: "Same question, two answers. Adding up the raw sales column overstates Q3 revenue about a hundred times: four currencies, returns, discounts and test accounts are all mixed in.",
  },
  {
    n: "02", href: "/model", title: "The OSI model", short: "OSI model",
    say: "OSI is an open, vendor-neutral file for business definitions. Pick net_revenue: its formula, the words people use for it, and what it leaves out are written once, here.",
  },
  {
    n: "03", href: "/ontology", title: "The ontology", short: "Ontology",
    say: "The same file becomes a knowledge graph. Click Net Revenue: it depends on Order, Customer and ExchangeRate, and excludes returned, cancelled and test orders. Try GMV in the glossary.",
  },
  {
    n: "04", href: "/explorer", title: "Metric explorer", short: "Explorer",
    say: "No AI here: pick a metric and a breakdown and the compiler writes correct SQL from the OSI file. Turn on Show construction to see it.",
  },
  {
    n: "05", href: "/agent", title: "Ask the agent", short: "Agent",
    say: "An AI agent that can only answer through the definitions. Watch each step: it looks up the word, reads the definition, then queries.",
  },
  {
    n: "06", href: "/compare", title: "Naive vs governed", short: "Naive vs governed",
    say: "Same AI, same question. The left one writes SQL from raw tables and misses traps; the right one goes through OSI and gets it right.",
  },
  {
    n: "07", href: "/interchange", title: "Snowflake ↔ OSI", short: "Snowflake ↔ OSI",
    say: "A model kept in Snowflake's format converts to OSI and gives identical numbers, then converts back with zero differences.",
  },
  {
    n: "08", href: "/conversion", title: "Snowflake → OSI → dbt", short: "Snowflake → OSI → dbt",
    say: "One tool's model to another: Snowflake to OSI to dbt. Click a definition to see it in all three. The real dbt computed the same 112 numbers.",
  },
];

export function sheetFor(pathname: string): number {
  const i = SHEETS.findIndex((s) => s.href === pathname);
  return i === -1 ? 0 : i;
}
