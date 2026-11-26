// Data setup: which database Munshi reads, how its tables map to Munshi's concepts, and which tables the AI may read.
// The owner changes things here; everyone else sees the same page read-only. (Moved out of Settings.)
import { h, icon, field, toast } from "/common/lib.js";
import { t, getLang } from "/common/i18n.js";
import { dateText } from "/common/format.js";
import { stateBlock } from "/common/visual.js";
import { pageHead, actionButton } from "../ui.js";

export default async function datasetup(page, route, ctx) {
  const { data } = ctx;
  const lang = getLang();
  const owner = ctx.isOwner;
  if (ctx.me.server_role === "cloud") { page.replaceChildren(pageHead({ title: t("Data setup") }), stateBlock({ kind: "empty", title: t("Data setup is on the shop computer"), body: t("Open Munshi on your shop computer to choose the database it reads.") })); return; }
  const block = (title, body, sub) => h("section", { class: "settings-block" }, h("div", { class: "settings-title" }, h("h2", null, title), sub && h("p", { class: "section-sub" }, sub)), h("div", { class: "stack" }, body));
  const row = (label, hint, control) => h("div", { class: "setting-row" }, h("div", null, h("div", { class: "list-title" }, label), hint && h("div", { class: "list-sub" }, hint)), control);

    const body = h("div", { class: "stack-lg" });

    async function loadPos() {
      body.replaceChildren(h("p", { class: "muted" }, t("Loading POS settings…")));
      try {
        const [linkRes, mapRes] = await Promise.all([
          data.posLinkStatus().catch(() => ({ linked: false })),
          data.posMapping().catch(() => ({ connected: false })),
        ]);
        paintPos(linkRes, mapRes);
      } catch (err) {
        body.replaceChildren(h("div", { class: "note tone-alert" }, icon("alert", 18), h("p", null, t("Could not load POS settings: {err}", { err: err.message || err }))));
      }
    }

    function paintPos(linkStatus, mapping) {
      const isLinked = Boolean(linkStatus?.linked);
      const isConnected = Boolean(mapping?.connected);
      const source = mapping?.source || {};
      const concepts = mapping?.concepts || {};
      const tables = mapping?.tables || [];
      const allowedTables = new Set(mapping?.allowed_tables || []);
      const edits = {};

      // 1. Link this computer to Munshi Cloud
      const linkCard = (() => {
        if (isLinked) {
          return block(t("Munshi Cloud link"), [
            row(
              h("b", null, t("Linked to Munshi Cloud")),
              linkStatus.shop_name ? t("Shop: {name} · {url}", { name: linkStatus.shop_name, url: linkStatus.cloud_url || "" }) : (linkStatus.cloud_url || ""),
              owner && h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: async () => {
                if (!confirm(t("Are you sure you want to unlink this shop computer from Munshi Cloud?"))) return;
                await data.posUnlink();
                toast(t("Unlinked from Munshi Cloud"));
                loadPos();
              } }, icon("logout", 14), t("Unlink computer"))
            ),
            h("p", { class: "hint" }, t("Natural language queries and model calls go through the Munshi Cloud AI proxy. No secrets are stored on this PC."))
          ]);
        }
        const codeInput = h("input", { class: "input num", placeholder: "e.g. 123-456-789", autocomplete: "off", dir: "ltr" });
        return block(t("Link this computer to your Munshi account"), [
          h("p", { class: "muted" }, t("To use Munshi's AI features, link this shop computer to your Munshi Cloud account using a one-time code from the Cloud Portal (Settings -> Shop computer link).")),
          h("div", { class: "field-row" }, field({ label: t("Link code"), control: codeInput })),
          owner && h("div", null, actionButton(t("Link computer"), "link", async () => {
            const code = codeInput.value.trim();
            if (!code) { toast(t("Enter the link code from your cloud account."), { tone: "error" }); return; }
            try {
              await data.posLink(code);
              toast(t("Shop computer linked successfully!"));
              loadPos();
            } catch (e) {
              toast(e.message || t("Could not link computer. Please check the code."), { tone: "error" });
            }
          }, { variant: "primary" }))
        ]);
      })();

      // 2. Database source selection
      const sourceCard = (() => {
        const customPathInput = h("input", { class: "input", placeholder: "e.g. C:\\NexoPOS\\pos.sqlite", dir: "ltr" });
        const sourceLabel = !isConnected
          ? t("No database selected")
          : source.kind === "shop"
            ? t("Using Munshi's built-in shop database")
            : t("Using POS database: {path}", { path: source.path || "" });

        // A shop has one POS. Searching the computer is only done when the owner asks, and choosing a file replaces the current one.
        const found = h("div", { class: "stack ds-found" });
        const search = async (btn) => {
          const { candidates = [] } = await data.posCandidates();
          const files = candidates.filter((c) => c.path);
          found.replaceChildren(files.length
            ? h("ul", { class: "list" }, files.map((c) => h("li", null,
              h("span", { class: "grow", dir: "ltr" }, c.path),
              h("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: async () => {
                try { await data.posSource("file", c.path); toast(t("Connected to {path}", { path: c.path })); loadPos(); } catch (e) { toast(e.message, { tone: "error" }); }
              } }, t("Use this file"))))) 
            : h("p", { class: "muted" }, t("No other POS database was found on this computer.")));
        };

        return block(t("Shop database source"), [
          row(
            h("b", null, sourceLabel),
            t("Choose whether Munshi answers from its own built-in shop records or reads your existing POS database file directly."),
            h("span", { class: "tag" }, isConnected ? t("Active") : t("Not configured"))
          ),
          owner && h("div", { class: "row ds-actions" },
            source.kind === "file" && actionButton(t("Disconnect this POS"), "logout", async () => {
              if (!confirm(t("Stop reading this POS database and go back to Munshi's own records?"))) return;
              await data.posSource("shop", null);
              toast(t("Back to Munshi's own records"));
              loadPos();
            }, { variant: "secondary" }),
            !isConnected && actionButton(t("Use Munshi's own records"), "check", async () => {
              await data.posSource("shop", null);
              toast(t("Back to Munshi's own records"));
              loadPos();
            }, { variant: "primary" }),
            actionButton(t("Look for a POS on this computer"), "search", search, { variant: "secondary" })
          ),
          found,
          owner && h("div", { class: "stack" },
            h("div", { class: "field-row" }, field({ label: t("Or connect SQLite / POS database by file path"), control: customPathInput })),
            h("div", null, actionButton(t("Connect file"), "table", async () => {
              const p = customPathInput.value.trim();
              if (!p) { toast(t("Enter a database file path."), { tone: "error" }); return; }
              try { await data.posSource("file", p); } catch (e) { toast(e.message, { tone: "error" }); return; }
              toast(t("Connected to {path}", { path: p }));
              loadPos();
            }, { variant: "secondary" }))
          )
        ]);
      })();

      // 3. Mapping Review Screen
      const mappingCard = (() => {
        if (!isConnected) {
          return block(t("POS Mapping Review"), h("p", { class: "muted" }, t("Choose a database source above first to review and configure table mappings.")));
        }

        const conceptEntries = Object.entries(concepts);
        const conceptCards = conceptEntries.map(([cName, cInfo]) => {
          const statusTone = cInfo.status === "ready" ? "in" : (cInfo.status === "needs_review" ? "owed" : "alert");
          const statusText = cInfo.status === "ready" ? t("Ready") : (cInfo.status === "needs_review" ? t("Needs review") : t("Unmapped"));

          const fieldEntries = Object.entries(cInfo.fields || {});
          const fieldRows = fieldEntries.map(([fName, fInfo]) => {
            const conf = fInfo.confidence != null ? Math.round(fInfo.confidence * 100) : null;
            const confBadge = conf != null
              ? h("span", { class: `tag ${conf >= 80 ? "tone-in" : (conf >= 50 ? "tone-alert" : "tone-owed")}` }, `${conf}%`)
              : h("span", { class: "tag faint" }, "-");

            // The server stores a field's source as {column: ...}; a computed source has no single column and is shown, not edited.
            const src = fInfo.source;
            const column = typeof src === "string" ? src : (src?.column ?? "");
            const computed = Boolean(src) && !column;
            const colInput = h("input", {
              class: "input input-sm",
              value: computed ? t("Worked out from several columns") : column,
              placeholder: t("column name"),
              dir: "ltr",
              disabled: !owner || computed,
              "aria-label": fInfo.label || fName,
              oninput: (e) => {
                const value = e.target.value.trim();
                edits[cName] = edits[cName] || { fields: {} };
                edits[cName].fields[fName] = value ? { source: { ...(typeof src === "object" && src ? src : {}), column: value } } : null;
              }
            });

            return h("tr", null,
              h("td", null, h("b", null, fInfo.label || fName), fInfo.required ? h("span", { class: "ds-req", title: t("Required") }, "*") : null),
              h("td", null, colInput),
              h("td", null, confBadge),
              h("td", { class: "muted" }, fInfo.reason || (fInfo.source ? "" : t("Missing")))
            );
          });

          return h("div", { class: "mapping-concept-card stack" },
            h("div", { class: "spread ds-concept-head" },
              h("div", null,
                h("h3", { class: "ds-concept-title" }, cInfo.label || cName),
                h("p", { class: "section-sub" }, cInfo.description || "")
              ),
              h("span", { class: `tag tone-${statusTone}` }, statusText)
            ),
            h("div", { class: "muted ds-concept-table" }, t("Table: {table}", { table: cInfo.table || t("Not mapped") })),
            h("div", { class: "table-wrap" }, h("table", { class: "table table-sm" },
              h("thead", null, h("tr", null, h("th", null, t("Field")), h("th", null, t("Source column")), h("th", null, t("Confidence")), h("th", null, t("Notes")))),
              h("tbody", null, fieldRows)
            ))
          );
        });

        const datasets = mapping.datasets || [];
        const unavailable = mapping.unavailable || {};
        const datasetOverview = h("div", { class: "stack ds-datasets" },
          h("h4", null, t("Working screens and datasets:")),
          h("ul", { class: "list" },
            datasets.map((d) => h("li", null, h("span", { class: "tag tone-in" }, t("Ready")), h("span", null, d))),
            Object.entries(unavailable).map(([d, reason]) => h("li", null, h("span", { class: "tag tone-alert" }, t("Disabled")), h("span", null, h("b", null, d), ": ", reason)))
          )
        );

        return block(t("Concept & Field Mapping Review"), [
          mapping.stale && h("div", { class: "note tone-alert" }, icon("alert", 18), h("p", null, t("The database schema has changed since the last review. Please verify the mappings below."))),
          h("p", { class: "muted" }, t("Template: {tpl} · Revision: {rev} · {conf}", {
            tpl: mapping.template || t("Custom / Generic"),
            rev: mapping.revision || 1,
            conf: mapping.confirmed_at ? t("Confirmed at {time}", { time: dateText(mapping.confirmed_at, lang) }) : t("Unconfirmed")
          })),
          h("div", { class: "stack" }, conceptCards),
          datasetOverview,
          owner && h("div", { class: "ds-confirm" },
            actionButton(t("Confirm Mapping"), "check", async () => {
              await data.confirmPosMapping(edits);
              toast(t("Mapping confirmed successfully!"));
              loadPos();
            }, { variant: "primary" })
          )
        ], t("Check that each concept and column matches your POS structure. Low-confidence fields will disable the affected screen until confirmed."));
      })();

      // 4. Allowed Tables for Free-Text Questions (NL2SQL)
      const tablesCard = (() => {
        if (!isConnected || !tables.length) return null;
        const selected = new Set(allowedTables);
        const tableCheckboxes = tables.map((tbl) => {
          const cb = h("input", {
            type: "checkbox",
            checked: selected.has(tbl.name),
            disabled: !owner,
            onchange: (e) => {
              if (e.target.checked) selected.add(tbl.name);
              else selected.delete(tbl.name);
            }
          });
          return h("label", { class: "row-tight ds-table-pick" },
            cb,
            h("span", { dir: "ltr" }, tbl.name, h("small", { class: "muted" }, ` (${tbl.rows ?? 0} rows)`))
          );
        });

        return block(t("Tables allowed for natural-language questions"), [
          h("p", { class: "muted" }, t("Select which tables the AI assistant is allowed to query with SELECT statements when answering free-text questions.")),
          h("div", { class: "ds-tables" }, tableCheckboxes),
          owner && h("div", null, actionButton(t("Save Allowed Tables"), "check", async () => {
            await data.posTables(Array.from(selected));
            toast(t("Allowed tables updated"));
            loadPos();
          }, { variant: "secondary" }))
        ]);
      })();

      // 5. Business Glossary
      const glossaryCard = (() => {
        if (!isConnected) return null;
        const glossaryInput = h("textarea", { class: "textarea", rows: 4, placeholder: t("e.g. panadol means paracetamol"), disabled: !owner });
        return block(t("Shop glossary and synonyms"), [
          h("p", { class: "muted" }, t("Teach Munshi terms, nicknames, or abbreviations specific to your store. The AI uses these to understand spoken or typed questions.")),
          field({ label: t("Glossary terms (one per line)"), control: glossaryInput }),
          owner && h("div", null, actionButton(t("Save Glossary"), "edit", async () => {
            await data.posGlossary(glossaryInput.value);
            toast(t("Glossary saved"));
          }, { variant: "secondary" }))
        ]);
      })();

      // 6. Verified Query Feedback (Thumbs-up)
      const feedbackCard = (() => {
        if (!isConnected) return null;
        const qInput = h("input", { class: "input", placeholder: t("Question (e.g. Who owes more than 50k?)"), dir: "auto" });
        const sqlInput = h("textarea", { class: "textarea", rows: 3, placeholder: "SELECT ...", dir: "ltr" });
        return block(t("Submit verified question example"), [
          h("p", { class: "muted" }, t("Teach Munshi correct SQL queries for complex questions so it remembers them for future queries.")),
          field({ label: t("Question"), control: qInput }),
          field({ label: t("Verified SQL"), control: sqlInput }),
          h("div", null, actionButton(t("Submit Example"), "plus", async () => {
            const q = qInput.value.trim();
            const sql = sqlInput.value.trim();
            if (!q || !sql) { toast(t("Enter both the question and the SQL statement."), { tone: "error" }); return; }
            await data.posFeedback(q, sql);
            toast(t("Example submitted and remembered!"));
            qInput.value = "";
            sqlInput.value = "";
          }, { variant: "secondary" }))
        ]);
      })();

      body.replaceChildren(
        linkCard,
        sourceCard,
        mappingCard,
        tablesCard,
        glossaryCard,
        feedbackCard
      );
    }

    loadPos();

  page.replaceChildren(pageHead({ title: t("Data setup"), subtitle: t("Choose which database Munshi reads and check how its tables are understood.") }), h("div", { class: "settings-body ds-body" }, body));
}
