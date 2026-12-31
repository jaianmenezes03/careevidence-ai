import type { Page } from "@playwright/test";

/** Free text of the API. IDs and codes stay, because links and contracts depend on them. */
const TEXTS = [
  "description",
  "detail",
  "query_text",
  "quote",
  "reason",
  "section",
  "source_title",
  "summary",
  "title",
  "warnings",
];

/** Adds a text to every free text that the fixtures answer. Call it before opening the page. */
export async function rewriteTexts(page: Page, addition: string) {
  await page.addInitScript(
    ({ texts, added }) => {
      const rewrite = (value: unknown, isText: boolean): unknown => {
        // A code, such as "patient_scope", has no spaces.
        if (typeof value === "string") {
          return isText && value.includes(" ") ? `${value} ${added}` : value;
        }
        if (Array.isArray(value)) return value.map((item) => rewrite(item, isText));
        if (typeof value !== "object" || value === null) return value;
        return Object.fromEntries(
          Object.entries(value).map(([key, item]) => [key, rewrite(item, texts.includes(key))]),
        );
      };
      const original = window.fetch.bind(window);
      // The API client keeps the fetch that it finds when the page starts.
      window.fetch = async (...request) => {
        const response = await original(...request);
        if (!response.headers.get("Content-Type")?.includes("json")) return response;
        const body = JSON.stringify(rewrite(await response.json(), false));
        const { status, headers } = response;
        return new Response(body, {
          status,
          headers: { "Content-Type": headers.get("Content-Type") ?? "" },
        });
      };
    },
    { texts: TEXTS, added: addition },
  );
}
