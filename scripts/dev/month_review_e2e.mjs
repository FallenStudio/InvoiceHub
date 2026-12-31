/** Isolated Wave4 company. Only this temporary fixture receives synthetic files. */
import { readFile } from "node:fs/promises";
import { createHash } from "node:crypto";
import { resolve } from "node:path";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { runBrowserScenario } from "./browser_e2e_support.mjs";

await runBrowserScenario({name:"month-review",fixture:"wave4_native_skins_fixture.py",prefix:"MONTH_E2E",args:["--monthly"],
  run: async ({page,base,python,output,repo}) => {
    const errors = [];
    page.on("pageerror", e=>errors.push(e.message));
    page.on("console", m=>{ if (m.type()==="error") errors.push(m.text()); });
    const node = text=>page.locator(".ws-sidebar button.ws-node",{hasText:text}).first();
    const health = await page.evaluate(async ()=>(await fetch("/api/v1/health")).json());
    assert(health.ok && health.status==="ready" && health.config_path.endsWith("fixture.json"));
    await page.goto(base+"/workspace/");
    for (const asset of ["app.js","app.css"]) {
      const bytes = await readFile(resolve(repo,"web/static/app/assets",asset));
      const hash = createHash("sha256").update(bytes).digest("hex");
      const url="/static/app/assets/"+asset+"?v="+hash.slice(0,12);
      assert.equal(await page.locator('[src="'+url+'"],[href="'+url+'"]').count(),1);
      assert.equal(await page.evaluate(async path=>{
        const bytes = await (await fetch(path)).arrayBuffer();
        const sum = await crypto.subtle.digest("SHA-256",bytes);
        return Array.from(new Uint8Array(sum),b=>b.toString(16).padStart(2,"0")).join("");
      },url),hash);
    }
    await node("Wave4 测试公司").click();
    const overview = page.locator(".company-overview:visible");
    await overview.locator(".ledger-guide summary").click();
    assert.deepEqual(await overview.locator(".overview-figure__val").allInnerTexts(), ["500.00", "300.00", "200.00"]);
    assert.match(await overview.locator(".ledger-guide").innerText(), /本次合计 2 张[\s\S]+本次合计 1 张/);
    await overview.locator(".overview-band-head__links button", {hasText:"发票账簿"}).click();
    const ledger = page.locator('section[aria-label="发票账簿"]:visible');
    await ledger.locator(".ledger-guide summary").click();
    assert.match(await ledger.locator(".ledger-guide").innerText(), /销项不含税金额 − 进项不含税金额/);
    assert.equal(await ledger.locator(".ledger tfoot td").nth(8).innerText(),"200.00");
    await page.locator('.rail a', { hasText: '核对' }).click();
    const review = page.locator(".month-review:visible");
    await review.getByRole("button",{name:"重新核对"}).waitFor();
    await review.getByRole("button",{name:"结账前核查"}).click();
    const check = page.getByRole("dialog",{name:"结账前核查"});
    await check.getByText(/项待核查/).waitFor();
    await check.getByRole("button",{name:"查资料"}).first().click();
    await review.locator(".review-detail").waitFor();
    await review.getByRole("button",{name:"← 返回月度核对"}).click();
    const cell = (i,j)=>review.locator("table.month-review-grid").locator("tbody tr").nth(i).locator("button").nth(j);
    const button = name=>page.getByRole("button",{name,exact:true});
    await cell(0,5).click();
    await button("确认无发生").click();
    await button("确认保存").click();
    await button("撤回无发生").waitFor();
    await button("← 返回月度核对").click();
    assert.equal(await cell(0,5).innerText(),"已确认无发生");
    await cell(0,5).click();
    await button("撤回无发生").click();
    await button("确认保存").click();
    await button("确认无发生").waitFor();
    await button("← 返回月度核对").click();
    await cell(6,5).click();
    await button("确认无发生").click();
    await button("确认保存").click();
    await button("撤回无发生").waitFor();
    await button("← 返回月度核对").click();
    assert.equal(await cell(6,5).innerText(),"已确认无发生");
    await review.getByLabel("核对凭证草稿").selectOption({label:"凭证草稿_六月.xlsx"});
    await cell(0,4).click();
    await review.getByText(/草稿 001/).first().waitFor();
    const invoice=review.locator(".compare-sources tr").filter({hasText:"25322000000044556601"});
    await invoice.getByRole("button",{name:"明细 25322000000044556601"}).click();
    await review.getByText(/审核表第 2 行 · 借 1405/).waitFor();
    await review.getByRole("button",{name:"清除筛选"}).click();
    await invoice.getByRole("button",{name:"分摊"}).click();
    const modal=page.getByRole("dialog",{name:"付款分摊"});
    await modal.locator("select").selectOption({index:1});
    await modal.getByLabel("分摊金额 25322000000044556601").fill("45.50");
    await modal.getByText("分摊合计 45.50 元 · 本笔剩余 4.50 元").waitFor();
    await page.screenshot({path:resolve(output,"allocate.png"),animations:"disabled"});
    await button("确认保存分摊").click();
    await invoice.getByText(/已分摊 45.50/).waitFor();
    await review.locator(".compare-sources").getByText("2026-07-01").waitFor();
    await button("← 返回月度核对").click();
    await cell(2,5).click();
    await review.locator("table.bank-flows-table").waitFor();
    // The shell can clip an oversized grid while documentElement still fits.
    const desktop = page.viewportSize();
    for (const vw of [390, 786]) {
      await page.setViewportSize({width:vw,height:844});
      await review.locator(".bank-flows-table .ws-row-selectable").first().waitFor();
      assert(await review.locator(".review-bank-detail").evaluate(detail => {
        const filters = detail.querySelector(".bank-filter-bar");
        const wrap = detail.querySelector(".overview-table-wrap");
        return detail.scrollWidth <= detail.clientWidth + 1
          && filters.getBoundingClientRect().right <= innerWidth + 1
          && ["auto", "scroll"].includes(getComputedStyle(wrap).overflowX)
          && (innerWidth >= 760 || wrap.scrollWidth > wrap.clientWidth);
      }), `银行筛选在 ${vw}px 下应完整可见，宽表仅在表内滚动`);
    }
    await page.setViewportSize(desktop);
    await button("← 返回月度核对").click();
    await cell(1,4).click();
    await review.getByRole("button",{name:"查计划"}).click();
    await page.getByText("未找到对应的本地计划。").waitFor();
    await page.keyboard.press("Escape");
    await button("← 返回月度核对").click();
    await cell(0,4).click();
    await review.locator(".review-detail").waitFor();
    await review.locator(".compare-sources").first().waitFor();
    await review.locator(".review-detail").evaluate(el=>el.scrollIntoView({block:"start"}));
    await page.screenshot({path:resolve(output,"month.png")});
    for (const width of [390,1440]) {
      await page.setViewportSize({width,height:850});
      await page.screenshot({path:resolve(output,"review-"+width+".png")});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    }
    // Check the saved edit after remounting, with the same synthetic sources in each skin.
    for (const skin of ["website-dark","ink-pulse","animal-island","no-skin"]) {
      if (skin!=="no-skin") await page.evaluate(async name=>{
        const r=await fetch("/api/v1/skins/"+name+"/enable",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
        if (!r.ok) throw Error(name+" "+r.status);
      },skin);
      await page.goto(base+"/workspace/review/monthly"+(skin==="no-skin" ? "?no_skin=1" : ""));
      await review.getByRole("button",{name:"重新核对"}).waitFor();
      assert.equal(await cell(6,5).innerText(),"已确认无发生");
      await cell(0,4).click();
      await invoice.getByText(/已分摊 45.50/).waitFor();
      if (skin==="no-skin") assert.equal(await page.locator("#activeSkinStylesheet").count(),0);
      else assert.equal(await page.locator("#activeSkinStylesheet").getAttribute("data-skin-id"),skin);
      await invoice.getByRole("button",{name:"分摊"}).click();
      await modal.locator("select").selectOption({index:1});
      const amount=modal.getByLabel("分摊金额 25322000000044556601");
      assert.equal(await amount.inputValue(),"45.50");
      for (const width of [390,1440]) {
        await page.setViewportSize({width,height:850});
        await amount.scrollIntoViewIfNeeded();
        await page.screenshot({path:resolve(output,skin+"-"+width+".png"),animations:"disabled"});
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
        assert(await modal.evaluate(e=>e.scrollWidth<=e.clientWidth+1));
      }
      if (skin==="no-skin") {
        await amount.fill("");
        await button("确认解除整笔分摊").click();
        await modal.waitFor({state:"hidden"});
        await invoice.getByRole("button",{name:"分摊"}).waitFor();
        assert(!(await invoice.innerText()).includes("已分摊 45.50"));
      } else await page.keyboard.press("Escape");
    }
    await page.locator('.rail a', { hasText: '资料' }).click();
    await node("开具发票").click();
    await page.locator(".directory-invoices-table button[aria-label^='查计划 ']").first().click();
    await page.getByText("未找到对应的本地计划。").waitFor();
    await page.keyboard.press("Escape");
    await node("成本发票").click();
    const picker = page.waitForEvent("filechooser");
    await page.getByRole("button",{name:"＋ 添加发票"}).click();
    const chooser = await picker;
    assert(chooser.isMultiple());
    const pdf = execFileSync(python,["-c",`import fitz,sys
doc=fitz.open()
page=doc.new_page(width=450,height=300)
page.insert_text((40,70),"SYNTHETIC-12345",fontsize=20)
sys.stdout.buffer.write(doc.tobytes())`]);
    await chooser.setFiles(["one.pdf","two.pdf"].map(name=>({name,mimeType:"application/pdf",buffer:pdf})));
    await page.getByRole("button",{name:/确认导入（写入 2 个/}).click();
    await page.getByText(/最近导入结果.*two.pdf/).waitFor();
    await page.getByRole("tab",{name:"发票列表"}).click();
    const row = page.locator(".directory-invoices-table tbody tr").filter({hasText:"PDF"}).first();
    await row.click({button:"right"});
    await page.getByText("预览原票",{exact:true}).first().click();
    const word = page.locator(".ticket-text text").first();
    await word.waitFor();
    await page.locator(".preview-zoom__bar").getByRole("button",{name:"放大",exact:true}).click();
    const box = await word.boundingBox();
    await page.mouse.move(box.x+1,box.y+box.height/2);
    await page.mouse.down();
    await page.mouse.move(box.x+box.width-1,box.y+box.height/2,{steps:12});
    await page.mouse.up();
    assert.equal(await page.evaluate(()=>getSelection().toString().trim()),"SYNTHETIC-12345");
    await page.goto(base+"/");
    await page.locator("#invoiceBody tr").filter({hasText:"PDF"}).first().locator(".invoice-checkbox").check();
    await page.locator("#invoiceSelectionMoreBtn").click();
    await page.locator("#previewSelectedInvoicesBtn").click();
    await page.locator("#filePreviewTextLayer text").first().waitFor();
    assert.deepEqual(errors,[]);
    console.log("month review, import and PDF selection passed");
  }
});
