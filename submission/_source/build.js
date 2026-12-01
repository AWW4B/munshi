// Renders the three PDFs from the HTML sources with Edge. Run: node build.js (needs playwright-core).
const { chromium } = require(process.env.PW || "playwright-core");
const path = require("path"), fs = require("fs");
const HERE = __dirname, OUT = path.join(HERE, "..");
(async () => {
  const browser = await chromium.launch({ channel: "msedge" });
  for (const [src, out] of [["02_deck.html", "02_Pitch_Deck.pdf"], ["03_summary.html", "03_Judge_One_Page_Summary.pdf"], ["04_factsheet.html", "04_Product_Fact_Sheet.pdf"]]) {
    const page = await browser.newPage();
    await page.goto("file:///" + path.join(HERE, src).replace(/\\/g, "/"));
    await page.evaluate(() => document.fonts.ready);
    await page.pdf({ path: path.join(OUT, out), preferCSSPageSize: true, printBackground: true });
    const pages = (fs.readFileSync(path.join(OUT, out)).toString("latin1").match(/\/Type\s*\/Page[^s]/g) || []).length;
    console.log(out, "pages:", pages);
    await page.close();
  }
  await browser.close();
})();
