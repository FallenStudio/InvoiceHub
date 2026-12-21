// Real FastAPI, temporary company, synthetic read-back only. No portal access.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { runBrowserScenario } from "./browser_e2e_support.mjs";

for (const skin of ["light","website-dark","no-skin"]) {
  await runBrowserScenario({name:"invoicing-drafts",fixture:"cost_v2_fixture.py",prefix:"DRAFT_E2E",
    run:async({page,base,output,repo})=>{
      const errors = [];
      page.on("pageerror",e=>errors.push(e.message));
      page.on("console",m=>{if(m.type()==="error") errors.push(m.text());});
      page.on("response",r=>{if(r.status()>=400) errors.push(r.status()+" "+r.url());});
      if (skin!=="light") await page.evaluate(()=>fetch("/api/v1/skins/website-dark/enable",{method:"POST"}));
      const url = base+"/workspace/bookkeeping?workflow=invoicing"+(skin==="no-skin"?"&no_skin=1":"");
      const desk = page.locator(".draft-desk");
      const button = name=>page.getByRole("button",{name,exact:true}).click();
      const fill = (name,value)=>desk.getByLabel(name,{exact:true}).fill(value);
      const open = async()=>{
        await page.goto(url);
        if(page.viewportSize().width===390) await button("公司与目录");
        await page.getByRole("button",{name:/成本V2合成公司（/}).click();
        await desk.waitFor();
        if(skin==="website-dark") await page.waitForFunction(()=>document.documentElement.dataset.activeSkin==="website-dark");
        else assert.equal(await page.locator("link[data-active-skin]").count(),0);
      };
      async function capture(step) {
        for (const [width,height] of [[1440,900],[390,844]]) {
          await page.setViewportSize({width,height});
          await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
          assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1 &&
            [...document.querySelectorAll(".draft-desk,.ws-modal")].every(el=>el.scrollWidth<=el.clientWidth+1)),step+" "+width);
          if (!await page.getByRole("dialog").count()) await desk.locator(".draft-block:visible").last().evaluate(el=>el.scrollIntoView({block:"start"}));
          await page.screenshot({path:resolve(output,skin+"-"+step+"-"+width+".png"),fullPage:true, animations: "disabled"});
        }
      }
      await open();
      const script = await page.locator('script[type="module"]').first().getAttribute("src");
      assert.match(script,/\?v=/);
      const served = await page.evaluate(src=>fetch(src).then(r=>r.text()),script);
      assert.equal(served,await readFile(resolve(repo,"web/static/app/assets/app.js"),"utf8"));
      await fill("计划开票日","2026-07-31");
      await desk.getByLabel("计划开票日").press("Tab");
      await desk.getByText(/本公司开票核准档案/).click();
      await fill("档案购方税号","91320000000000001X");
      await fill("档案购方名称","合成购方");
      await button("预览档案变更");
      await page.getByRole("dialog").waitFor();
      await capture("profile");
      await button("确认保存档案");
      await desk.getByText(/版本 1/).waitFor();
      await desk.getByRole("checkbox",{name:/抗震螺纹钢/}).check();
      await fill("拟开数量 抗震螺纹钢 12E","1");
      await button("校验选行");
      await button("合成购方");
      await fill("可用额度","8000");
      await fill("单价","200");
      await fill("19 位税收编码","1060201070000000000");
      await fill("官方简称","金属材料");
      await fill("小数税率","0.13");
      await button("预演单票计划");
      await desk.getByText(/逐项核对本票补充/).waitFor();
      await capture("plan");
      await desk.getByRole("checkbox",{name:/补充编码/}).check();
      await button("确认保存计划");
      await desk.getByText(/2 · 草稿读回/).waitFor();
      await open();
      await button("查看计划");
      await desk.getByText("粘贴只读回采 JSON").click();
      await fill("回采 JSON",JSON.stringify({buyer_name:"合成购方",buyer_tax_id:"91320000000000001X",
        invoice_type:"special",price_mode:"tax_exclusive",total_with_tax:"226",
        lines:[{name:"*金属材料*抗震螺纹钢",spec:"12E",unit:"吨",tax_code:"1060201070000000000",
          tax_rate:"0.13",quantity:"1",unit_price:"200",amount:"200",tax_amount:"26"}]}));
      await button("填入表单");
      await button("核对草稿读回");
      await desk.getByText(/草稿已核对通过/).waitFor();
      await button("带入已核对数据");
      await fill("20 位发票号码","12345678901234567890");
      await capture("verified");
      await button("暂存实票回采");
      await desk.getByText(/尚未写入成本台账/).waitFor();
      await capture("staged");
      await button("核对回写数量");
      await page.getByRole("dialog").waitFor();
      await capture("confirm");
      await button("确认回写成本");
      await desk.getByText(/已写入成本预估与回执/).waitFor();
      await capture("confirmed");
      await button("新建单票 / 重读数据");
      await desk.getByText(/确认回执未核销/).waitFor();
      await button("查看计划");
      await button("前往成本分析核对");
      await page.locator('section.cost-v2:visible table[aria-label="开票参考"]').waitFor();
      if (skin==="light") {
        // Import a synthetic issued invoice after confirmation. The number is exact
        // but the quantity is different: reverse lookup must show both facts, read-only.
        await page.setViewportSize({width:1440,height:900});
        await page.goto(base+"/workspace/");
        const node = text=>page.locator(".ws-sidebar button.ws-node",{hasText:text}).first();
        await node("成本V2合成公司").click();
        if (!(await node("开具发票").isVisible())) await page.locator(".ws-sidebar .ws-toggle").first().click();
        await node("开具发票").click();
        const picker=page.waitForEvent("filechooser");
        await button("批量添加发票…");
        const xml = '<EInvoice><Header><InvoiceNumber>12345678901234567890</InvoiceNumber><IssueDate>2026-07-31</IssueDate>'+
          '<SellerName>合成公司</SellerName><BuyerName>合成购方</BuyerName><TotalAmWithoutTax>200</TotalAmWithoutTax>'+
          '<TotalTaxAm>26</TotalTaxAm><TotalTaxIncludedAmount>226</TotalTaxIncludedAmount></Header>'+
          '<IssuItemInformation><ItemName>*金属材料*抗震螺纹钢</ItemName><SpecMod>12E</SpecMod><MeaUnits>吨</MeaUnits>'+
          '<Quantity>2</Quantity><UnPrice>100</UnPrice><Amount>200</Amount><TaxRate>0.13</TaxRate>'+
          '<ComTaxAm>26</ComTaxAm><TotalTaxIncludedAmount>226</TotalTaxIncludedAmount></IssuItemInformation></EInvoice>';
        await (await picker).setFiles({name:"issued.xml",mimeType:"application/xml",buffer:Buffer.from(xml)});
        await page.getByRole("button",{name:/确认导入（写入 1 个/}).click();
        await page.getByText(/最近导入结果.*issued.xml/).waitFor();
        await page.getByRole("tab",{name:"发票列表"}).click();
        const lookup=page.getByRole("button",{name:"查计划 12345678901234567890",exact:true});
        await lookup.waitFor();
        const writes=[];
        page.on("request",r=>{ if (r.method()!=="GET" && r.url().includes("/draft/")) writes.push(r.method()); });
        await lookup.click();
        const dialog=page.getByRole("dialog",{name:"历史开票计划"});
        await dialog.getByText(/票号一致/).waitFor();
        await dialog.getByText(/已有成本回执/).waitFor();
        await dialog.getByText(/差异待核对.*第1行数量/).waitFor();
        await capture("sale-lookup");
        await page.keyboard.press("Escape");
        await lookup.waitFor();
        assert.deepEqual(writes,[]);
      }
      assert.deepEqual(errors,[]);
      console.log(skin,"passed");
    }});
}
