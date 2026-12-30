/** Local real browser, synthetic July purchase, sale, statement and receipt. */
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { copyFile, mkdir, readdir, readFile, writeFile } from "node:fs/promises";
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
      if (skin === "light") {
        for (const ext of ["js","css"]) {
          const path = "/static/app/assets/app." + ext;
          const url = await page.locator(ext === "js" ? 'script[src*="/static/app/assets/app.js"]' :
            'link[href*="/static/app/assets/app.css"]').getAttribute(ext === "js" ? "src" : "href");
          const local = await readFile(resolve("web" + path));
          assert.equal(url, path + "?v=" + createHash("sha256").update(local).digest("hex").slice(0,12));
          assert.deepEqual(await (await page.request.get(base + url)).body(),local);
        }
      }
      await page.locator('.rail a[href*="/bookkeeping"]').click();
      await page.locator(".company-trigger",{hasText:"测试甲乙建材贸易有限公司"}).waitFor();
      if (skin==="light") {
        await page.locator(".voucher-coverage").waitFor();
        await button("生成草稿…").click();
        assert.equal(await page.getByLabel("起始月份").inputValue(),"2026-07");
        await button("生成").click();
      }
      const table = page.locator("table.review-lines:visible").first();
      await table.waitFor();
      const search = page.getByLabel("查找凭证", {exact:true});
      await search.fill("00000000000000000002");
      await page.locator(".voucher-list button[aria-pressed=true]",{hasText:"904.00"}).waitFor();
      await search.fill("不存在的合成票号");
      assert.equal(await page.locator(".voucher-list button").count(),0);
      await button("清除筛选").click();
      await table.waitFor();
      await button("结账前核查").click();
      const closing = page.getByRole("dialog",{name:"结账前核查"});
      await closing.getByText(/本月 .* 张凭证/).waitFor();
      for (const width of [1440,390]) {
        await page.setViewportSize({width,height:900});
        const check = closing.locator(".close-check");
        assert(await check.evaluate(el=>el.scrollWidth<=el.clientWidth+1 && el.getBoundingClientRect().right<=innerWidth+1));
        await closing.screenshot({path:resolve(output,skin+"-closing-"+width+".png"),animations:"disabled"});
      }
      await closing.getByRole("button",{name:"重新核验"}).click();
      await closing.getByText(/本月 .* 张凭证/).waitFor();
      await closing.getByLabel("查找核查事项").fill("00000000000000000001");
      await closing.getByRole("button",{name:"定位凭证"}).first().click();
      await closing.waitFor({state:"hidden"});
      await page.locator(".voucher-list button[aria-pressed=true]",{hasText:"1,130.00"}).waitFor();
      await page.setViewportSize({width:1440,height:900});
      await button("备份空间与历史").click();
      const inventory = page.getByRole("dialog",{name:"备份空间与历史"});
      await inventory.getByText("内容与清单一致").first().waitFor();
      assert(!/[0-9a-f]{12}/.test(await inventory.innerText()));
      await page.keyboard.press("Escape");
      await inventory.waitFor({state:"hidden"});
      if (skin === "light") {
        await page.locator(".voucher-coverage button").first().click();
        await page.getByRole("region",{name:"2026-07 进项发票 核对明细"}).waitFor();
        await button("← 返回凭证草稿").click();
        await page.locator(".voucher-list button[aria-pressed=true]",{hasText:"1,130.00"}).waitFor();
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
        await button("← 返回凭证草稿").click();
        await button("解除标记").click();
        await page.getByLabel("核对结果").fill("核对原票，数量为 10 吨");
        await button("确认解除标记").click();
        await panel.waitFor({state:"hidden"});
        await button("编辑分录").click();
        await button("各行摘要追加票号").click();
        assert(await button("摘要已含票号").isDisabled());
        assert((await page.locator(".voucher__summary:visible").nth(1).inputValue()).endsWith(" 00000000000000000001"));
        await button("放弃本张改动").click();
        if (await button("编辑分录").isVisible()) await button("编辑分录").click();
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
    assert.match(await page.locator(".export-breakdown").first().innerText(),/待审核 .*不导入 .*已导出跳过/);
    await page.locator(".export-plan .source-link").click();
    await page.locator(".trace").getByText("合成.xml").waitFor();
    await page.keyboard.press("Escape");
    await page.locator(".export-plan").waitFor();
    await page.locator('[aria-label="导出预览"] table .source-link').first().click();
    await page.locator(".trace").getByText("合成.xml").waitFor();
    await button("返回凭证").click();
    await button("确认导出").click();
    await page.getByText(/文件已生成，请在记账软件中手工导入/).waitFor();
    await page.locator(".voucher-steps button").last().getByText("待导出 0 张").waitFor();
    assert(await page.locator(".voucher-steps button").last().isDisabled());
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
    // 模拟参数已更新、工作簿尚未替换时重连。即使目标表本身可读，页面也不能放行审核。
    const name = "凭证草稿_2026-07_2026-07.xlsx";
    const hash = bytes => createHash("sha256").update(bytes).digest("hex");
    const generation = await readFile(resolve(folder,"草稿生成参数.json"));
    const record = JSON.stringify({version:1,name,before:[hash(original),hash("old"),null],
      after:[hash("candidate"),hash(generation),null]});
    const marker = resolve(folder,".凭证发布核对.json");
    await writeFile(marker,record,{flag:"wx"});
    const interrupted = page.waitForResponse(r=>r.status()===503 && decodeURIComponent(r.url()).includes(name));
    await select.selectOption(name);
    await interrupted;
    await page.getByText(/上次发布的文件版本不一致/).first().waitFor();
    assert(await button("核查历史备份").isVisible());
    assert.equal(await button("通过并看下一张").count(),0);
    assert.equal(await readFile(marker,"utf8"),record);
    assert.deepEqual(await readFile(source),original);
    assert.deepEqual(errors.filter(message=>!message.includes("422") && !message.includes("503")),[]);
    await button("核对配套文件").click();
    const dialog = page.getByRole("dialog", {name:"核对配套文件"});
    await dialog.getByText(/旧版核对记录/).waitFor();
    assert.equal(await dialog.getByText("确认恢复配套文件").count(),0);
    await page.keyboard.press("Escape");
    await dialog.waitFor({state:"hidden"});

    // 从合成公司真实生成的批次获取公司绑定，构造只更新了参数的中断现场。
    const archive = resolve(folder,"配套备份");
    const [first] = await readdir(archive);
    const {scope} = JSON.parse(await readFile(resolve(archive,first,".凭证发布核对.json"),"utf8"));
    const params = JSON.parse(generation);
    params[name].month_end = !params[name].month_end;
    const modified = JSON.stringify(params);
    const current = JSON.stringify({version:2,name,scope,nonce:"3".repeat(32),
      before:[hash(original),hash(generation),null],after:[hash("candidate"),hash(modified),null]});
    const group = resolve(archive,hash(current));
    await mkdir(group);
    await writeFile(resolve(group,"before_草稿生成参数.json"),generation);
    await writeFile(resolve(group,"after_草稿生成参数.json"),modified);
    await writeFile(resolve(group,".凭证发布核对.json"),current);
    await writeFile(marker,current);
    await writeFile(resolve(folder,"草稿生成参数.json"),modified);
    await mkdir(resolve(archive,"d".repeat(64)));
    await button("备份空间与历史").click();
    const inventory = page.getByRole("dialog",{name:"备份空间与历史"});
    await inventory.getByText("当前关联",{exact:true}).waitFor();
    await inventory.getByText("缺少备份清单",{exact:true}).waitFor();
    for (const width of [1440,390]) {
      await page.setViewportSize({width,height:900});
      assert(await inventory.evaluate(el=>el.scrollWidth<=el.clientWidth+1 && el.querySelector(".archive").scrollWidth<=el.querySelector(".archive").clientWidth+1));
      assert(!/[0-9a-f]{12}/.test(await inventory.innerText()));
      await inventory.screenshot({path:resolve(output,"archive-"+width+".png"),animations:"disabled"});
    }
    await inventory.getByRole("button",{name:/^审核表/}).click();
    await inventory.getByRole("button",{name:"核查同名备份"}).first().click();
    await page.locator(".backups .backup-option").first().waitFor();
    await page.keyboard.press("Escape");
    await button("核对配套文件").click();
    const confirm = dialog.getByRole("button",{name:"确认恢复配套文件"});
    await confirm.waitFor();
    assert(!/[0-9a-f]{12}/.test(await dialog.innerText()));
    assert(await confirm.isDisabled());
    for (const width of [1440,390]) {
      await page.setViewportSize({width,height:900});
      assert(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1 && el.querySelector(".voucher-recovery").scrollWidth<=el.querySelector(".voucher-recovery").clientWidth+1));
      const columns = await dialog.locator(".recovery-values").first().evaluate(el=>getComputedStyle(el).gridTemplateColumns.split(" ").length);
      assert.equal(columns,width===390 ? 1 : 2);
      await dialog.screenshot({path:resolve(output,"recovery-"+width+".png"),animations:"disabled"});
    }
    assert.equal(await readFile(marker,"utf8"),current);
    assert.equal(await readFile(resolve(folder,"草稿生成参数.json"),"utf8"),modified);
    await dialog.getByRole("checkbox").check();
    const restored = page.waitForResponse(r=>r.url().endsWith("/voucher-recovery") && r.request().method()==="POST");
    await confirm.click();
    assert((await restored).ok());
    await dialog.waitFor({state:"hidden"});
    await page.locator(".review-info:visible").first().waitFor();
    assert.deepEqual(await readFile(resolve(folder,"草稿生成参数.json")),generation);
    assert.deepEqual(await readFile(source),original);
    assert.deepEqual(errors.filter(message=>!message.includes("422") && !message.includes("503")),[]);
    console.log("verified interrupted publication and confirmed metadata recovery");

    // 从真实的合成导出产生样本，核对相同往来对象的第二笔付款仍留给用户决定。
    await page.evaluate(async url => {
      const send = async (suffix, method, body) => {
        const res = await fetch(url + suffix, {method, headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)});
        if (!res.ok) throw Error(await res.text());
        return res.json();
      };
      const draft = await send("", "GET");
      const v = draft.vouchers.find(item => item.debit_total === "50000.00");
      const saved = await send("", "PUT", {revision:draft.revision, vouchers:[{month:v.month, number:v.number, approval:"通过",
        note:"核对采购合同预付款", lines:[{row:v.lines[0].row, code:"1123", supplier:""}]}]});
      const result = await send("/export", "POST", {revision:saved.revision, month:v.month, confirm:true,
        after:{[v.month]:1}, preparer:"合成", format:"generic"});
      if (result.learned !== 1) throw Error("未得到一条人工修改样本");
    }, drafts + "/" + encodeURIComponent(name));
    await button("重新读取").click();
    await page.getByLabel("异常处理与审核状态").selectOption("科目建议");
    const advice = page.locator(".account-advice:visible");
    await advice.getByText(/核对采购合同预付款/).waitFor();
    assert.match(await advice.innerText(), /1123 预付账款/);
    for (const width of [1440,390]) {
      await page.setViewportSize({width,height:900});
      await advice.scrollIntoViewIfNeeded();
      assert(await advice.evaluate(el=>el.scrollWidth<=el.clientWidth+1 && el.getBoundingClientRect().right<=innerWidth+1));
      await advice.screenshot({path:resolve(output,"advice-"+width+".png"),animations:"disabled"});
    }
    await button("填入科目并清空供应商").click();
    assert.equal(await page.locator(".voucher__code:visible").first().inputValue(),"1123");
    assert.equal(await page.locator(".voucher__head select:visible").first().inputValue(),"");
    await button("放弃本张改动").click();
    await page.locator("table.review-lines:visible").getByText(/应付账款/).first().waitFor();
    console.log("verified advisory-only account edit and discard");
  }});
