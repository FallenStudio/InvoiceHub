/** Local real browser, synthetic July purchase, sale, statement and receipt. */
import assert from "node:assert/strict";
import { copyFile, readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { runBrowserScenario } from "./browser_e2e_support.mjs";

await runBrowserScenario({name:"voucher-pipeline", fixture:"voucher_pipeline_fixture.py", prefix:"VOUCHER_E2E",
  run: async ({page,base,output,dataRoot}) => {
    const errors = [];
    let drafts;
    page.on("response", response => {
      if (response.url().endsWith("/voucher-drafts") && response.ok()) drafts = response.url();
    });
    page.on("pageerror", e=>errors.push(e.message));
    page.on("console", m=>{ if (m.type()==="error") errors.push(m.text()); });
    const health = await page.evaluate(async ()=>(await fetch("/api/v1/health")).json());
    assert(health.ok && health.config_path.endsWith("fixture.json"));
    const button = name => page.getByRole("button",{name,exact:true});
    for (const skin of ["light","website-dark","ink-pulse","animal-island","no-skin"]) {
      if (!["light","no-skin"].includes(skin)) {
        assert(await page.evaluate(async id=>(await fetch("/api/v1/skins/"+id+"/enable",{method:"POST"})).ok,skin));
      }
      if (skin === "no-skin") {
        // 让真实页面在最后一轮打开跨页历史，写入只发生在隔离的临时公司。
        await page.evaluate(async url => {
          const path = url + "/" + encodeURIComponent("凭证草稿_2026-07_2026-07.xlsx") + "?compact=true";
          let draft = await (await fetch(path)).json();
          const v = draft.vouchers.find(item => item.source.startsWith("进项发票"));
          for (let n=1; n<=20; n++) {
            const response = await fetch(path,{method:"PUT",headers:{"Content-Type":"application/json"},
              body:JSON.stringify({revision:draft.revision,vouchers:[{month:v.month,number:v.number,
                action:"note",note:"采购复核记录 "+n}]})});
            if (!response.ok) throw Error(await response.text());
            draft = await response.json();
          }
        },drafts);
      }
      await page.setViewportSize({width:1440,height:900});
      await page.goto(base+"/workspace/"+(skin==="no-skin"?"?no_skin=1":""));
      await page.locator('.rail a[href*="/bookkeeping"]').click();
      await page.locator(".ws-sidebar button.ws-node",{hasText:"测试甲乙建材贸易有限公司"}).first().click();
      if (skin==="light") {
        await page.locator(".voucher-coverage").waitFor();
        await button("生成草稿…").click();
        assert.equal(await page.getByLabel("起始月份").inputValue(),"2026-07");
        await button("生成").click();
      }
      const table = page.locator("table.review-lines:visible").first();
      await table.waitFor();
      if (skin === "light") {
        await page.locator(".voucher-coverage button").first().click();
        await page.locator(".month-review:visible").getByText("进项发票",{exact:true}).first().waitFor();
        await page.keyboard.press("Escape");
      }
      for (const width of [1440,390]) {
        await page.setViewportSize({width,height:width===390?844:900});
        await table.scrollIntoViewIfNeeded();
        assert(await table.evaluate(el => el.scrollWidth <= el.clientWidth+1 && el.getBoundingClientRect().right <= innerWidth+1));
        const amount = table.getByRole("button",{name:/借方 1,000.00 的来源/});
        await amount.waitFor();
        await page.screenshot({path:resolve(output,skin+"-"+width+".png")});
        await amount.click();
        const dialog=page.locator(".trace");
        await dialog.getByText("合成.xml").waitFor();
        assert.match(await dialog.innerText(),/10 吨/);
        assert.match(await dialog.innerText(),/130.00/);
        assert(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
        await page.screenshot({path:resolve(output,skin+"-source-"+width+".png")});
        await page.keyboard.press("Escape");
        await dialog.waitFor({state:"hidden"});
        await table.getByRole("button",{name:/借方 130.00 的来源/}).click();
        await dialog.getByText("合成.xml").waitFor();
        assert.match(await dialog.innerText(),/借方 130.00/);
        await button("返回凭证").click();
        await table.getByRole("button",{name:/贷方 1,130.00 的来源/}).click();
        await dialog.getByText("合成.xml").waitFor();
        await button("返回凭证").click();
      }
      await button("标记问题").click();
      const panel = page.locator(".review-panel");
      assert(await button("确认标记问题").isDisabled());
      await page.getByLabel("问题说明").fill("待核对采购数量");
      assert(await panel.evaluate(el => el.scrollWidth <= el.clientWidth+1));
      await panel.evaluate(el=>Promise.all(el.closest(".ws-modal").getAnimations().map(animation=>animation.finished)));
      await page.screenshot({path:resolve(output,skin+"-flag-390.png")});
      if (skin === "light") await page.locator(".ws-modal:visible").last().screenshot({path:resolve(output,"flag-dialog.png")});
      if (skin === "no-skin") {
        await button("确认标记问题").click();
        await button("解除标记").waitFor();
        assert(await button("通过并看下一张").isDisabled());
        await page.getByLabel("异常处理与审核状态").selectOption("人工标记");
        assert.equal(await page.locator(".voucher-list button").count(),1);
        await button("清除筛选").click();
        await button("核对原始资料").click();
        const lookup = page.getByLabel("查找业务",{exact:true});
        await lookup.waitFor();
        assert.equal(await lookup.inputValue(),"00000000000000000001");
        await page.keyboard.press("Escape");
        await button("解除标记").click();
        await page.getByLabel("核对结果").fill("核对原票，数量为 10 吨");
        await button("确认解除标记").click();
        await panel.waitFor({state:"hidden"});
        await button("编辑分录").click();
        await page.locator(".voucher__summary:visible").first().fill("采购盘螺（人工复核）");
        await page.getByLabel("修改说明").fill("逐项补齐摘要");
        await button("保存（1 张）").click();
        await button("恢复自动生成值").waitFor();
        await page.locator(".review-tools:visible button",{hasText:"修改历史"}).click();
        await panel.getByText("逐项补齐摘要").waitFor();
        assert.match(await panel.innerText(),/采购盘螺（人工复核）/);
        await panel.evaluate(el=>Promise.all(el.closest(".ws-modal").getAnimations().map(animation=>animation.finished)));
        await page.screenshot({path:resolve(output,"history.png")});
        await page.locator(".ws-modal:visible").last().screenshot({path:resolve(output,"history-dialog.png")});
        await button("更早记录").click();
        await panel.getByText("采购复核记录 1",{exact:true}).waitFor();
        assert.equal(await panel.getByText("逐项补齐摘要").count(),0);
        await button("较新记录").click();
        await panel.getByText("逐项补齐摘要").waitFor();
        await button("返回凭证").click();
        await button("撤销上次修改").click();
        await button("确认撤销上次修改").click();
        await panel.waitFor({state:"hidden"});
        assert.equal(await button("恢复自动生成值").count(),0);
        assert(drafts);
        // 隔离公司额外准备一份跨月审核表，当前页仍停留在七月草稿。
        await page.evaluate(async url => {
          const send = async (suffix="", method="GET", body) => {
            const response = await fetch(url+suffix,{method,headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
            if (!response.ok) throw Error(await response.text());
            return response.json();
          };
          const created = await send("", "POST", {from:"2026-07", to:"2026-08", confirm:true});
          const suffix = "/"+encodeURIComponent(created.name);
          const d = await send(suffix);
          const v = d.vouchers.find(item => item.source.startsWith("进项发票"));
          await send(suffix,"PUT",{revision:d.revision, vouchers:[{month:v.month,number:v.number,
            note:"按合同核对",lines:[{row:v.lines[0].row,summary:"按合同采购盘螺"}]}]});
        },drafts);
        await button("重新读取").click();
        const comparisonQueue = page.locator(".review-queue button",{hasText:"跨表差异"});
        await comparisonQueue.locator("b",{hasText:"1"}).waitFor();
        await comparisonQueue.click();
        assert.equal(await page.locator(".voucher-list button").count(),1);
        await button("清除筛选").click();
        await button("版本对照").click();
        const versions = page.locator(".versions:visible");
        await versions.locator("nav button").first().click();
        await versions.getByText("按合同采购盘螺",{exact:true}).waitFor();
        for (const width of [390,1440]) {
          await page.setViewportSize({width,height:900});
          assert(await versions.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
          await page.locator(".ws-modal:visible").last().screenshot({path:resolve(output,"versions-"+width+".png"),animations:"disabled"});
        }
        await button("采用所选分录").click();
        assert(await button("确认恢复本张").isDisabled());
        await page.getByLabel("恢复说明").fill("采用核对过的采购摘要");
        await button("确认恢复本张").click();
        await versions.waitFor({state:"hidden"});
        await table.getByText("按合同采购盘螺 · 10 吨",{exact:true}).waitFor();
        await button("版本对照").click();
        await button("历史备份").click();
        await versions.locator("nav button").first().click();
        await button("采用所选分录").click();
        await page.getByLabel("恢复说明").fill("恢复原摘要后重新核对");
        await button("确认恢复本张").click();
        await versions.waitFor({state:"hidden"});
        assert.equal(await button("恢复自动生成值").count(),0);
        await page.setViewportSize({width:390,height:900});
      } else await button("取消").click();
      console.log("verified",skin);
    }
    await page.locator(".voucher-checks summary",{hasText:"银行对账"}).click();
    await page.locator('table[aria-label="银行对账"] .source-link').first().click();
    await page.locator(".trace section").first().getByText(/银行流水/).waitFor();
    await button("返回凭证").click();
    await page.locator(".voucher-checks summary",{hasText:"银行对账"}).click();
    await page.locator(".voucher-list button",{hasText:"50,000.00"}).first().click();
    await page.locator(".voucher-origin button:visible",{hasText:"银行回单"}).first().click();
    await page.locator(".trace section").first().getByText(/银行回单/).waitFor();
    assert.match(await page.locator(".trace").innerText(),/银行流水/);
    await button("返回凭证").click();
    await page.locator(".voucher-list button",{hasText:"1,130.00"}).first().click();
    await button("通过并看下一张").click();
    await page.locator(".voucher-list button[aria-pressed=true]",{hasText:"904.00"}).waitFor();
    await page.locator(".voucher-steps button").last().click();
    await page.getByLabel("制单人").fill("合成");
    await page.locator(".export-plan .source-link").click();
    await page.locator(".trace").getByText("合成.xml").waitFor();
    await page.keyboard.press("Escape");
    await page.locator(".export-plan").waitFor();
    await page.locator('[aria-label="导出预览"] table .source-link').first().click();
    await page.locator(".trace").getByText("合成.xml").waitFor();
    await button("返回凭证").click();
    await button("确认导出").click();
    await page.locator(".voucher-list button",{hasText:"1,130.00"}).first().click();
    await button("登记更正").click();
    await page.getByLabel("更正原因").fill("需要核对导出的凭证摘要");
    await page.locator(".ws-modal:visible").last().screenshot({path:resolve(output,"correction-dialog.png"),animations:"disabled"});
    await button("确认登记更正").click();
    await button("记录更正结果").click();
    await page.getByLabel("人工处理结果").fill("合成练习已核对");
    await button("确认记录更正结果").click();
    await page.locator(".review-info:visible").getByText("合成练习已核对").waitFor();
    assert(await button("通过并看下一张").isDisabled());
    assert.deepEqual(errors,[]);
    // 仅在隔离夹具中创建一个独立坏表，保留刚走查的原审核表、导出记录及备份。
    const folder = resolve(dataRoot,"测试公司","做账草稿");
    const damaged = "凭证草稿_核查样本.xlsx";
    const source = resolve(folder,"凭证草稿_2026-07_2026-07.xlsx");
    const backup = resolve(folder,"历史","凭证草稿_核查样本_20261221_083015.xlsx");
    await copyFile(source,backup);
    await writeFile(resolve(folder,damaged),"合成损坏文件",{flag:"wx"});
    const original = await readFile(backup);
    await button("重新读取").click();
    const select = page.getByLabel("审核表",{exact:true});
    await select.locator("option",{hasText:damaged}).waitFor({state:"attached"});
    const rejected = page.waitForResponse(r=>r.status()===422 && decodeURIComponent(r.url()).includes(damaged));
    await select.selectOption(damaged);
    await rejected;
    await button("核查历史备份").click();
    const inspector = page.locator(".backups:visible");
    await inspector.locator(".backup-option").click();
    await page.getByLabel("查找备份凭证").fill("进项发票");
    await inspector.getByRole("button",{name:"查找",exact:true}).click();
    await inspector.getByText("共 1 张",{exact:true}).waitFor();
    await inspector.locator(".backup-entry > button").click();
    await inspector.locator(".event-history").getByText("合成练习已核对",{exact:true}).waitFor();
    assert.equal(await inspector.getByRole("button",{name:/恢复|保存|导出|通过并看/}).count(),0);
    for (const width of [1440,390]) {
      await page.setViewportSize({width,height:900});
      assert(await inspector.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
      await page.locator(".ws-modal:visible").last().screenshot({path:resolve(output,"backups-"+width+".png"),animations:"disabled"});
    }
    await button("返回备份列表").click();
    await inspector.locator(".backup-option").waitFor();
    await page.keyboard.press("Escape");
    await inspector.waitFor({state:"hidden"});
    assert.equal(await readFile(resolve(folder,damaged),"utf8"),"合成损坏文件");
    assert.deepEqual(await readFile(backup),original);
    assert.deepEqual(errors.filter(message=>!message.includes("422")),[]);
  }});
