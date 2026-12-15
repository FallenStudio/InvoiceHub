// Real FastAPI, temporary local company, synthetic offline e-tax evidence only. No portal access.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { runBrowserScenario } from "./browser_e2e_support.mjs";

const FP_A = "a".repeat(64);
const SELLER_HASH = "c".repeat(64);
const COST_INV_NO = "00000000000000000001";

function syntheticSnapshots() {
  return {
    taxpayer_profile: {
      period: "2026-06",
      taxpayer_type: "general",
      tax_types: ["增值税"],
      qualifications: [],
      credit_grade: "B",
      filing_window: "2026年6月申报期",
      todos: [{ item: "本期应申报增值税", period: "2026-06", deadline: null }],
    },
    abnormal_invoices: [
      {
        period: "2026-06",
        invoice_number: COST_INV_NO,
        invoice_date: "2026-06-03",
        seller_hash: SELLER_HASH,
        amount: "1000.00",
        tax: "130.00",
        reason: "合成走逃失联异常凭证",
        resolved: false,
      },
    ],
    prefiling_form: {
      period: "2026-06",
      tax_type: "vat",
      output_sales: "980.00",
      output_tax: "127.41",
      input_amount: "1000.00",
      input_tax: "130.00",
      deductible_tax: "130.00",
      transfer_out: null,
      opening_credit: "0",
      closing_credit: null,
      payable: null,
    },
    postfiling_receipts: {
      period: "2026-06",
      taxes: {
        vat: { declared: "5.10", paid: "0", refunded: "1.00", receipt_id: "R202606001" },
      },
      social: [
        {
          insurance: "合成养老保险",
          unit: { due: "1.25", rate: "0.01" },
          personal: { due: "0.50" },
          total: "1.75",
        },
      ],
      financial_receipts: ["2026-06 财务报表申报回执"],
      income_certificates: ["2026-06 企税计税凭证"],
    },
    credit_quota: {
      period: "2026-06",
      available: "19.99",
      total: "20.00",
    },
  };
}

for (const skin of ["light", "website-dark", "no-skin"]) {
  await runBrowserScenario({
    name: "etax-readonly",
    fixture: "cost_v2_fixture.py",
    prefix: "ETAX_E2E",
    run: async ({ page, base, output, repo }) => {
      const errors = [];
      let allowExpected409 = false;
      page.on("pageerror", (e) => errors.push(e.message));
      page.on("console", (m) => {
        if (m.type() === "error" && !allowExpected409) errors.push(m.text());
      });
      page.on("response", (r) => {
        if (r.status() >= 400 && !(allowExpected409 && r.status() === 409)) {
          errors.push(`${r.status()} ${r.url()}`);
        }
      });

      if (skin !== "light") {
        await page.evaluate(() => fetch("/api/v1/skins/website-dark/enable", { method: "POST" }));
      }
      const url = `${base}/workspace/bookkeeping?workflow=etax-readonly${skin === "no-skin" ? "&no_skin=1" : ""}`;
      const desk = page.locator(".etax-desk");
      const button = (name) => page.getByRole("button", { name, exact: true }).click();

      async function openDesk() {
        await page.setViewportSize({ width: 1440, height: 900 });
        await page.goto(url);
        await page.getByRole("button", { name: /成本V2合成公司（/ }).click();
        await desk.waitFor({ state: "visible" });
        if (skin === "website-dark") {
          await page.waitForFunction(() => document.documentElement.dataset.activeSkin === "website-dark");
        } else {
          assert.equal(await page.locator("link[data-active-skin]").count(), 0);
        }
      }

      async function capture(step, scrollSelector = null) {
        for (const [width, height] of [[1440, 900], [390, 844]]) {
          await page.setViewportSize({ width, height });
          if (scrollSelector) {
            await desk.locator(scrollSelector).first().evaluate((el) => el.scrollIntoView({ block: "center" }));
          }
          await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
          const overflowOk = await page.evaluate(
            () =>
              document.documentElement.scrollWidth <= innerWidth + 1 &&
              [...document.querySelectorAll(".etax-desk, .ws-modal")].every((el) => el.scrollWidth <= el.clientWidth + 1),
          );
          assert(overflowOk, `${skin}-${step}-${width}: horizontal overflow`);
          await page.screenshot({
            path: resolve(output, `${skin}-${step}-${width}.png`),
            fullPage: true,
            animations: "disabled",
          });
        }
        await page.setViewportSize({ width: 1440, height: 900 });
      }

      await openDesk();

      // Verify content-hashed production bundle matches repo build byte-for-byte.
      const script = await page.locator('script[type="module"]').first().getAttribute("src");
      assert.match(script, /\?v=/);
      const served = await page.evaluate((src) => fetch(src).then((r) => r.text()), script);
      assert.equal(served, await readFile(resolve(repo, "web/static/app/assets/app.js"), "utf8"));

      // 1. Bind subject fingerprint via WsModal confirmation.
      await desk.getByLabel(/新主体指纹/).fill(FP_A);
      await button("绑定主体指纹…");
      await page.getByRole("dialog").waitFor({ state: "visible" });
      await button("确认绑定主体");
      await desk.getByText("已绑定 · 版本 1").waitFor();

      // 2. Stage offline snapshots JSON.
      await desk.getByLabel("离线只读快照 JSON").fill(JSON.stringify(syntheticSnapshots()));
      await desk.getByText(/本地结构预检通过/).waitFor();
      await button("暂存离线快照");
      await desk.getByText("5 / 7 类已暂存").waitFor();
      await desk.getByText("未解除红灯 1 条 · 阻断抵扣").waitFor();
      await capture("snapshots");

      // 3. Pre-filing reconciliation: verify 0.01 diff, null-never-zero, red-flag unbypassable & local cache hint.
      await desk.getByRole("tab", { name: /申报前逐栏分差/ }).click();
      await button("执行申报前逐栏分差");
      const diffTable = desk.locator('table[aria-label="申报前逐栏分差表"]');
      await diffTable.waitFor({ state: "visible" });
      const diffText = await diffTable.innerText();
      assert(diffText.includes("0.01"), "expected exact 0.01 output_tax diff");
      assert(diffText.includes("未知 / 待核对"), "expected null book_value displayed as 未知 / 待核对");
      assert(diffText.includes("红灯阻断抵扣"), "expected abnormal invoice red flag on deductible_tax");
      await desk.getByText("异常凭证红灯阻断（不可绕过）").waitFor();
      await desk.getByText("调表与正式申报完全由人工完成").waitFor();
      await capture("prefiling", ".etax-tabs-bar");
      await capture("prefiling-table", 'table[aria-label="申报前逐栏分差表"]');

      // 4. Verify identity_switched fuse returns 409 and clears old diff cleanly.
      await desk.getByRole("tab", { name: /主体绑定与快照暂存/ }).click();
      await desk.getByRole("checkbox", { name: /您的身份已切换/ }).check();
      await desk.getByRole("tab", { name: /申报前逐栏分差/ }).click();
      allowExpected409 = true;
      await button("执行申报前逐栏分差");
      await desk.getByText(/主体身份已切换，已立即熔断/).waitFor();
      assert.equal(await diffTable.count(), 0);
      allowExpected409 = false;
      await desk.getByRole("tab", { name: /主体绑定与快照暂存/ }).click();
      await desk.getByRole("checkbox", { name: /您的身份已切换/ }).uncheck();

      // 5. Writeback preview -> WsModal confirmation -> atomic commit -> verify B8 tax record.
      await desk.getByRole("tab", { name: /申报后回执回写/ }).click();
      await desk.getByText(/不会自动冲减本地 B8 已缴税额/).waitFor();
      await button("零写预演回写计划");
      await desk.locator('table[aria-label="电税回写变更预演表"]').waitFor({ state: "visible" });
      await capture("preview", 'table[aria-label="电税回写变更预演表"]');

      await button("核对并确认回写…");
      const modal = page.getByRole("dialog");
      await modal.waitFor({ state: "visible" });
      await capture("confirm-modal");
      await modal.getByRole("checkbox").check();
      await button("确认回写本地记录");
      await desk.getByText("已确认回写本地记录").waitFor();
      await capture("confirmed");

      // Jump to B8 tax workbench and confirm VAT declared value persisted.
      await button("前往税费记录（B8）核对");
      await page.locator(".company-tax, .tax-view, [aria-label='自动化工作区']").first().waitFor();
      await page.getByText("5.10").first().waitFor();

      assert.deepEqual(errors, []);
      console.log(skin, "passed");
    },
  });
}
