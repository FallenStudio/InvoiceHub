/** Real Vue/FastAPI cost V2 regression, including a committed archive with a lost response.
 * Run after frontend build. PLAYWRIGHT_MODULE selects an installed Playwright module;
 * COST_V2_E2E_CDP attaches to existing Chrome, otherwise a local Chrome is launched.
 * All sources/configuration are temporary synthetic data. No HTTP mocks or real company data.
 */
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFile, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { resolve } from 'node:path';
import { runBrowserScenario } from './browser_e2e_support.mjs';

const issues = [], expectedFailures = [], screenshots = [];
await runBrowserScenario({ name: 'cost-v2', fixture: 'cost_v2_fixture.py', prefix: 'COST_V2_E2E',
  run: async ({ page, base, output, python, repo }) => {
  page.on('pageerror', error => issues.push(error.message));
  page.on('console', message => {
    if (message.type() === 'error' && !message.text().includes('503')) issues.push(message.text());
  });
  page.on('response', response => {
    if (response.status() === 503 && response.url().includes('/records/')) expectedFailures.push(response.url());
    else if (response.status() >= 400) issues.push(`HTTP ${response.status()} ${response.url()}`);
  });
  const get = path => page.evaluate(async path => {
    const response = await fetch(path);
    if (!response.ok) throw Error(`Read failed: ${path} ${response.status}`);
    return response.json();
  }, path);
  const state = await get('/__cost_v2_fixture__/state');
  const api = `/api/v1/companies/${state.company_id}/cost-analysis/v2`;
  await page.goto(`${base}/workspace/`);
  async function openCosts() {
    await page.locator('.company-trigger', { hasText: '成本V2合成公司' }).waitFor();
    await page.locator('.rail').getByRole('link', { name: '经营', exact: true }).click();
    await page.locator('.pillar-menu').getByRole('button', { name: '成本分析', exact: true }).click();
  }
  await openCosts();
  const bench = page.locator('section.cost-v2:visible');
  await bench.getByLabel('计划开票日', { exact: true }).fill('2026-07-31');
  await bench.getByLabel('计划开票日', { exact: true }).press('Tab');
  const stock = bench.locator('table[aria-label="开票参考"]');
  const tab = name => bench.getByRole('tab', { name, exact:true }).click();
  const row = name => stock.locator("tbody tr").filter({has:page.getByText(name,{exact:true})}).first();
  const button = (root,name) => root.getByRole("button",{name,exact:true});
  const dialog = name => page.getByRole("dialog",{name,exact:true});
  async function checkWidth() {
    await stock.waitFor();
    assert.equal(await bench.locator('iframe').count(), 0);
    assert.equal(await stock.locator("thead th").count(), 8);
    if (page.viewportSize().width === 1440) {
      assert(await stock.evaluate(t => t.parentElement.scrollWidth <= t.parentElement.clientWidth + 1), "Reference table exceeds desktop width");
    }
  }
  const rgb = value => (value.match(/[\d.]+/g) || []).slice(0, 3).map(Number);
  const contrastRatio = (a, b) => {
    const lum = ([r, g, b]) => [r, g, b].map(c => { c /= 255; return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4; })
      .reduce((sum, c, i) => sum + c * [.2126, .7152, .0722][i], 0);
    const [l1, l2] = [lum(rgb(a)), lum(rgb(b))].sort((x, y) => y - x);
    return (l1 + .05) / (l2 + .05);
  };
  async function assertDecorativeSkinSemantics(skin) {
    // 从总览切到经营后等导航色过渡结束，避免把半途的插值当作皮肤的静止色。
    await page.locator('.rail').evaluate(async rail => {
      await document.fonts.ready;
      const transitions = rail.getAnimations({ subtree: true }).filter(animation => animation instanceof CSSTransition);
      await Promise.allSettled(transitions.map(animation => animation.finished));
    });
    const styles = await page.locator(".workspace-module:visible .module-context h2").evaluate(heading => {
      const read = selector => {
        const el = document.querySelector(selector);
        if (!el) return null;
        const cs = getComputedStyle(el);
        return {
          background: cs.backgroundColor,
          color: cs.color,
          border: cs.borderTopWidth,
          borderRadius: cs.borderTopLeftRadius,
          boxShadow: cs.boxShadow,
          minHeight: cs.minHeight,
        };
      };
      const body = getComputedStyle(document.body);
      const mask = getComputedStyle(document.body, '::before');
      const sidebar = getComputedStyle(document.querySelector('.ws-sidebar'));
      const title = getComputedStyle(heading);
      return {
        atmosphere: {
          bodyBackground: body.backgroundImage,
          maskDisplay: mask.display,
          maskImage: String(mask.maskImage || mask.webkitMaskImage || ''),
          sidebarBackground: sidebar.backgroundImage,
          titleFont: title.fontFamily,
          backdrop: body.backgroundColor,
          warning: read('.cost-v2 .warnings'),
          metric: getComputedStyle(document.querySelector('.cost-metrics strong')).fontVariantNumeric,
          table: read('.cost-reference'),
          note: read('.cost-reference small'),
        },
        active: read('.rail-link.router-link-exact-active'),
        inactiveRail: read('.rail-link:not(.router-link-exact-active)'),
        link: read('.cost-link'),
        pressed: read('.period-segment button[aria-pressed="true"]'),
        unpressed: read('.period-segment button[aria-pressed="false"]'),
        cart: read('.cost-metrics .cost-cart-open'),
      };
    });
    assert(styles.atmosphere.bodyBackground.includes(skin === 'ink-pulse' ? 'ink-field-v1.webp' : 'leaf-confetti.png'),
      `${skin}: workspace backdrop texture missing`);
    assert.notEqual(styles.atmosphere.maskDisplay, 'none', `${skin}: workspace atmosphere mask is hidden`);
    if (skin === 'ink-pulse') {
      assert(styles.atmosphere.maskImage.includes('ink-splatter-atlas-v1.png'), 'ink-pulse: workspace splatter mask missing');
      assert(styles.atmosphere.sidebarBackground.includes('panel-print-v1.webp'), 'ink-pulse: workspace print texture missing');
      assert(styles.atmosphere.titleFont.includes('Ink Pulse Dela'), 'ink-pulse: display typeface not applied to workspace title');
    } else {
      assert(styles.atmosphere.sidebarBackground.includes('paper-grain.png'), 'animal-island: workspace paper texture missing');
      assert(styles.atmosphere.titleFont.includes('AnimalIslandMaru'), 'animal-island: display typeface not applied to workspace title');
    }
    const { backdrop, warning, metric, table, note } = styles.atmosphere;
    assert.equal(metric, 'tabular-nums', skin + ': KPI digits no longer align');
    assert(contrastRatio(warning.color, backdrop) >= 4.5, skin + ': warning text too faint');
    assert(contrastRatio(note.color, table.background) >= 4.5, skin + ': table notes too faint');
    assert(styles.active, `${skin}: active rail link missing`);
    assert(contrastRatio(styles.active.background, styles.active.color) >= 4.5,
      `${skin}: active nav contrast ${contrastRatio(styles.active.background, styles.active.color)}`);
    assert.equal(styles.active.boxShadow, 'none', `${skin}: active rail link leaked classic shadow`);
    if (styles.inactiveRail) {
      assert.equal(styles.inactiveRail.background, 'rgba(0, 0, 0, 0)', `${skin}: inactive rail link should stay transparent`);
      assert.equal(styles.inactiveRail.boxShadow, 'none', `${skin}: inactive rail link leaked classic shadow`);
    }
    assert(styles.link, `${skin}: cost link missing`);
    assert.equal(styles.link.border, '0px', `${skin}: cost-link still boxed`);
    assert.equal(styles.link.boxShadow, 'none', `${skin}: cost-link leaked classic button shadow`);
    assert(parseFloat(styles.link.minHeight) <= 22, `${skin}: cost-link min-height not reset`);
    assert.notEqual(styles.pressed.background, 'rgba(0, 0, 0, 0)', `${skin}: pressed segment highlight lost`);
    assert.equal(styles.pressed.boxShadow, 'none', `${skin}: pressed segment leaked classic shadow`);
    if (styles.unpressed) {
      assert.equal(styles.unpressed.boxShadow, 'none', `${skin}: unpressed segment leaked classic shadow`);
    }
    assert.notEqual(styles.cart.background, 'rgba(0, 0, 0, 0)', `${skin}: cart statistic highlight lost`);
    assert.equal(styles.cart.boxShadow, 'none', `${skin}: cart card leaked classic button shadow`);
    assert(parseFloat(styles.cart.borderRadius) <= 12, `${skin}: cart card radius distorted (${styles.cart.borderRadius})`);
  }
  await checkWidth();
  await capture("reference-light");
  for (const mode of ["仅看人工预填","仅看已开实票","智能核销"]) {
    await button(bench, mode).click();
    await stock.waitFor();
  }
  for (const name of ["成本发票明细","项目规格汇总","发票校验"]) {
    await tab(name);
    await bench.locator('table[aria-label="'+name+'"]').waitFor();
  }
  await tab("开票参考");
  const confirmEdit = async () => {
    await button(stock,"预览变更").click();
    await button(dialog("核对变更"),"确认保存").click();
    await dialog("核对变更").waitFor({ state:"hidden" });
    await stock.waitFor();
  };
  await button(row("螺纹钢"),"编辑别名").click();
  await stock.getByLabel("检索别名").fill("建材主筋");
  await confirmEdit();
  await bench.getByLabel("检索台账").fill("主筋 12E");
  await bench.getByLabel("检索台账").press("Enter");
  await stock.getByText("建材主筋").waitFor();
  await stock.getByLabel("勾选开票 螺纹钢 12E",{exact:true}).check();
  await bench.getByLabel("检索台账").fill("");
  await bench.getByLabel("检索台账").press("Enter");
  await stock.getByLabel("勾选开票 抗震螺纹钢 12E",{exact:true}).check();
  await bench.locator(".cost-cart-open").click();
  const cart = dialog("待开票清单");
  const fill = (label,value) => cart.getByLabel(label,{exact:true}).fill(value);
  await fill("购买方名称 1","合成买方甲");
  await fill("购方税号 1","91320000000000001X");
  await fill("当月可用发票额度","50000");
  await fill("单张上限","120");
  for (const n of [1,2]) {
    await fill("数量 "+n,"1");
    await fill("单价 "+n,"100");
    await fill("税收分类编码 "+n,"1060201070000000000");
  }
  await cart.getByText('低于最近进价',{exact:true}).first().waitFor();
  await button(cart,"预检并预览拆票").click();
  await cart.getByText(/预检通过 · 2 张/).waitFor();
  await cart.locator('[aria-label="拆票结果"]').scrollIntoViewIfNeeded();
  assert(await cart.evaluate(el=>Math.abs(el.getBoundingClientRect().right - window.innerWidth) <= 1), "Cart must dock to the right");
  await capture("cart-split");
  await cart.getByText(/已有销项，请先在成本分析核对已开数量/).waitFor();
  await button(cart,"带入单票草稿").click();
  const single = dialog("从待开票清单创建草稿");
  await single.getByRole("button",{name:/核对并带入 合成买方甲/}).click();
  await button(single,"预演单票计划").waitFor();
  assert.equal(await single.getByLabel("购方名称",{exact:true}).last().inputValue(),"合成买方甲");
  assert.equal(await single.getByLabel("单价",{exact:true}).last().inputValue(),"100");
  await button(single,"关闭").click();
  // 390px full cart drawer: two selected rows and the expanded 6-column split result.
  await page.setViewportSize({width:390,height:844});
  await cart.locator('[aria-label="拆票结果"]').scrollIntoViewIfNeeded();
  assert.equal(await cart.locator('[aria-label="拆票结果"] table').first().locator("thead th").count(), 6);
  assert(await cart.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  await capture("cart-mobile");
  await page.setViewportSize({width:1440,height:900});
  // Use the runtime-only fixture helper (Linux browser-e2e CI does not install pytest).
  const template = execFileSync(python, ["-c", "import sys;sys.path[:0]=['scripts/dev','src'];from cost_v2_fixture import synthetic_official_batch_template;sys.stdout.buffer.write(synthetic_official_batch_template())"], {cwd:repo});
  await cart.locator('input[type=file]').setInputFiles({name:'synthetic.xlsx',mimeType:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',buffer:template});
  const [downloaded] = await Promise.all([page.waitForEvent('download'),button(cart,"确认导出模板").click()]);
  assert.match(downloaded.suggestedFilename(),/20260401/);
  await button(cart,"同步写入人工预填占位").click();
  await button(dialog("确认同步预填"),"确认占位").click();
  await cart.waitFor({state:"hidden"});
  await button(dialog("销项核对差异"),"稍后处理").click();
  await bench.locator(".cost-cart-open").click();
  await button(cart,"撤销占位").click();
  await button(dialog("确认撤销占位"),"确认撤销").click();
  await cart.waitFor({state:"hidden"});
  await stock.waitFor();

  await bench.getByRole('tab', { name: '经营分析与规则', exact: true }).click();
  await bench.getByRole('tab', { name: '服务成本', exact: true }).click();
  const service = bench.locator('section[aria-label="服务成本"]');
  await service.getByRole('button', { name: '品目类型与服务收入…', exact: true }).click();
  const modal = page.getByRole('dialog', { name: '品目类型与服务收入', exact: true });
  await modal.getByLabel('类型 合成施工服务', { exact: true }).selectOption('service');
  await modal.getByRole('button', { name: '预览归类', exact: true }).click();
  await modal.getByText('合成施工服务：货物 → 服务', { exact: true }).waitFor();
  await modal.getByRole('button', { name: '确认保存归类', exact: true }).click();
  await modal.waitFor({ state: 'hidden' });
  await service.getByRole('button', { name: '添加一行', exact: true }).click();
  for (const [label, value] of [['月份 1', '2026-07'], ['项目 1', '项目甲'], ['金额 1', '400'], ['来源 1', '合成分包结算']]) await service.getByLabel(label, { exact: true }).fill(value);
  await service.getByRole('button', { name: '添加一行', exact: true }).click();
  for (const [label, value] of [['月份 2', '2026-07'], ['项目 2', '项目乙'], ['金额 2', '0'], ['来源 2', '明确核实零成本']]) await service.getByLabel(label, { exact: true }).fill(value);
  await service.getByRole('button', { name: '预览', exact: true }).click();
  await service.getByRole('button', { name: '确认保存…', exact: true }).click();
  await page.getByRole('dialog', { name: '确认保存服务成本' }).getByRole('button', { name: '确认保存服务成本', exact: true }).click();
  await page.getByRole('dialog', { name: '确认保存服务成本' }).waitFor({ state: 'hidden' });
  await bench.getByRole('tab', { name: '经营分析与规则', exact: true }).click();
  await bench.getByRole('tab', { name: '毛利分析', exact: true }).click();
  const analysis = bench.locator('section[aria-label="毛利分析"]');
  await analysis.getByLabel('起始月', { exact: true }).fill('2026-06');
  await analysis.getByLabel('截止月', { exact: true }).fill('2026-07');
  await analysis.getByRole('button', { name: '查询', exact: true }).click();
  await analysis.locator('table[aria-label="服务项目毛利"] tbody tr').filter({ hasText: '项目甲' }).waitFor();
  const serviceRows = await analysis.locator('table[aria-label="服务项目毛利"] tbody').innerText();
  assert.match(serviceRows, /项目甲.*1,000\.00.*400\.00.*600\.00/s);
  assert.match(serviceRows, /项目乙.*2,000\.00.*0\.00.*2,000\.00/s);
  async function capture(label) {
    if (label.startsWith('service-')) await analysis.locator('table[aria-label="服务项目毛利"]').scrollIntoViewIfNeeded();
    await page.screenshot({ path: resolve(output, `${label}.png`), fullPage: true, animations: 'disabled' });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), `${label}: page overflows`);
    screenshots.push(label);
  }
  await capture('service-light');
  await page.getByRole('button', { name: '切换深色外观', exact: true }).click();
  await page.getByRole('button', { name: '切换浅色外观', exact: true }).waitFor();
  await capture('service-dark');
  await page.setViewportSize({ width: 390, height: 844 });
  await capture('service-mobile');
  await page.setViewportSize({ width: 1440, height: 900 });
  await bench.getByRole('tab', { name: '价格监控', exact: true }).click();
  const monitor = bench.locator('section[aria-label="价格监控"]');
  await monitor.getByLabel('起始月', { exact: true }).fill('2026-06');
  await monitor.getByLabel('截止月', { exact: true }).fill('2026-06');
  await monitor.getByRole('button', { name: '查询', exact: true }).click();
  await monitor.getByText('实际加价率一致（1）', { exact: true }).waitFor();
  assert.match(await monitor.innerText(), /3 个样本 · 40\.00%/);
  await monitor.getByLabel('截止月', { exact: true }).fill('2026-07');
  await monitor.getByRole('button', { name: '查询', exact: true }).click();
  await monitor.locator('table[aria-label="同物异名候选"] tbody').getByText(/抗震螺纹钢/).first().waitFor();
  await capture('monitor-dark');
  await tab("开票参考");
  async function estimate(name, value) {
    await button(row(name),"编辑预填").click();
    if (value) await stock.getByLabel("预填数量").fill(value);
    else await button(stock,"按销项对齐").click();
    await confirmEdit();
  }
  await estimate("抗震螺纹钢","0.5");
  await estimate("螺纹钢","8");
  const alertDialog = dialog("销项核对差异");
  await alertDialog.getByText(/销项实票 10 吨 多于手填预估 8 吨/).waitFor();
  await button(alertDialog,"已知晓，标红保留").click();
  await stock.getByText(/已阅标红/).waitFor();
  assert.equal(await stock.locator("tr.cost-alert").count(),1);
  await checkWidth();
  await capture('stock-dark');
  await page.setViewportSize({ width:390, height:844 });
  await capture('stock-mobile');
  await page.setViewportSize({ width:1440, height:900 });
  await estimate("螺纹钢");
  assert.equal(await stock.locator("tr.cost-alert").count(),0);
  await tab("经营分析与规则");
  await bench.getByRole('tab', { name: '定价助手', exact: true }).click();
  const quote = bench.locator('section[aria-label="定价助手"]');
  await quote.getByLabel('搜索品目', { exact: true }).fill('螺纹钢');
  await quote.getByRole('button', { name: '螺纹钢 · 12E · 吨', exact: true }).click();
  await quote.getByLabel('数量 1', { exact: true }).fill('2');
  await quote.getByLabel('启用合同价对照 1', { exact: true }).check();
  await quote.getByLabel('合同单价 1', { exact: true }).fill('200');
  await quote.getByRole('button', { name: '试算报价', exact: true }).click();
  await quote.locator('table[aria-label="报价结果"]').getByText('已出价', { exact: true }).waitFor();
  await quote.locator('table[aria-label="报价结果"]').getByText(/合同含税 200\.00 · 偏差/).waitFor();
  await quote.getByRole('button', { name: '归档此报价…', exact: true }).click();
  await page.getByRole('dialog', { name: '归档报价', exact: true }).getByRole('button', { name: '确认归档', exact: true }).click();
  await quote.getByRole('button', { name: '查询归档结果', exact: true }).waitFor();
  assert(await quote.getByRole('button', { name: '归档此报价…', exact: true }).isDisabled());
  await quote.getByRole('button', { name: '查询归档结果', exact: true }).click();
  await quote.getByRole('button', { name: '查询归档结果', exact: true }).waitFor({ state: 'hidden' });
  await bench.getByRole('tab', { name: '经营分析与规则', exact: true }).click();
  await bench.getByRole('tab', { name: '报价记录', exact: true }).click();
  const records = bench.locator('section[aria-label="报价记录"]');
  const listing = await get(`${api}/records`);
  assert.equal(listing.count, 1);
  const id = listing.items[0].id;
  assert(!(await records.innerText()).includes(id));
  await records.getByRole('button', { name: '查看报价', exact: true }).click();
  const frozen = (await get(`${api}/records/${id}`)).record;
  const downloading = page.waitForEvent('download');
  await records.getByRole('button', { name: '导出 XLSX', exact: true }).click();
  const download = await downloading;
  await download.saveAs(resolve(output, 'quote.xlsx'));
  await writeFile(resolve(output, 'record.json'), JSON.stringify(frozen));
  // Independently open the downloaded workbook, checking exact frozen amounts and text cells.
  execFileSync(python, ['-c', `import json,sys; from openpyxl import load_workbook; from pathlib import Path
p=Path(sys.argv[1]); r=json.loads((p/'record.json').read_text()); rows=r['content']['result']['items']; w=load_workbook(p/'quote.xlsx')
values=[c for row in w['报价单'].iter_rows() for c in row]
for item in rows:
 for key in ('net_amount','tax_amount','gross_amount'):
  assert any(c.value == item[key] and c.data_type == 's' for c in values), (key,item[key])
w.close()`, output], { cwd: repo });
  const counts = (await get('/__cost_v2_fixture__/state')).counts;
  assert.deepEqual(counts, { archive_put: 1, item_type_put: 1, service_put: 1 });
  assert.equal(expectedFailures.length, 1);
  const served = await page.evaluate(async () => { const src = document.querySelector('script[type="module"]').src; return { src, js: await (await fetch(src)).text() }; });
  const sourceHash = createHash('sha256').update(await readFile(resolve(repo, 'web/static/app/assets/app.js'))).digest('hex');
  assert.equal(createHash('sha256').update(served.js).digest('hex'), sourceHash);
  assert.match(served.src, /\?v=/);
  await page.goto(`${base}/workspace/?no_skin=1`);
  await openCosts();
  await bench.getByRole('tab', { name: '经营分析与规则', exact: true }).click();
  await bench.getByRole('tab', { name: '服务成本', exact: true }).click();
  await service.getByRole('button', { name: '品目类型与服务收入…', exact: true }).click();
  await modal.getByLabel('类型 合成施工服务', { exact: true }).waitFor();
  assert.equal(await modal.getByLabel('类型 合成施工服务', { exact: true }).inputValue(), 'service');
  assert.equal(await page.locator('#activeSkinStylesheet').count(), 0);
  await page.setViewportSize({ width: 390, height: 844 });
  await capture('classification-no-skin-mobile');
  await modal.getByRole('button', { name: '关闭', exact: true }).click();
  await tab("开票参考");
  await checkWidth();
  await capture("stock-no-skin-mobile");
  for (const skin of ["ink-pulse","animal-island","website-dark","light","no-skin"]) {
    if (skin !== "no-skin") await page.evaluate(id => fetch(id === 'light' ? '/api/v1/skins/reset' : '/api/v1/skins/'+id+'/enable', {method:'POST'}), skin);
    await page.setViewportSize({width:1440,height:900});
    await page.goto(base+"/workspace/"+(skin === "no-skin" ? "?no_skin=1" : ""));
    await openCosts();
    if (!["no-skin","light"].includes(skin)) await page.waitForFunction(id => document.documentElement.dataset.activeSkin === id,skin);
    await checkWidth();
    if (skin === "ink-pulse" || skin === "animal-island") await assertDecorativeSkinSemantics(skin);
    await capture("reference-"+skin+"-desktop");
    if (skin === "ink-pulse" || skin === "animal-island") {
      // Select one item so the cart drawer renders `.ws-modal button.primary`, then verify
      // teleported WsModal controls (.ws-modal__x and primary contrast) under decorative skins.
      await stock.locator('tbody input[type="checkbox"]').first().check();
      await bench.locator(".cost-cart-open").click();
      const skinCart = dialog("待开票清单");
      await skinCart.waitFor();
      const modalStyles = await page.evaluate(() => {
        const read = selector => {
          const el = document.querySelector(selector);
          if (!el) return null;
          const cs = getComputedStyle(el);
          return { background: cs.backgroundColor, color: cs.color, boxShadow: cs.boxShadow, border: cs.borderTopWidth };
        };
        return { close: read('.ws-modal .ws-modal__x'), primary: read('.ws-modal button.primary') };
      });
      assert(modalStyles.close, `${skin}: modal close button missing`);
      assert.equal(modalStyles.close.boxShadow, 'none', `${skin}: modal close button leaked classic shadow`);
      assert(modalStyles.primary, `${skin}: modal primary button missing`);
      assert.equal(modalStyles.primary.boxShadow, 'none', `${skin}: modal primary button leaked classic shadow`);
      assert(contrastRatio(modalStyles.primary.background, modalStyles.primary.color) >= 4.5,
        `${skin}: modal primary contrast ${contrastRatio(modalStyles.primary.background, modalStyles.primary.color)}`);
      await capture("cart-"+skin+"-desktop");
      await skinCart.locator(".ws-modal__x").click();
      await skinCart.waitFor({ state: "hidden" });
      await stock.locator('tbody input[type="checkbox"]').first().uncheck();
    }
    await page.setViewportSize({width:390,height:844});
    await checkWidth();
    if (skin === 'ink-pulse' || skin === 'animal-island') await assertDecorativeSkinSemantics(skin);
    await capture("reference-"+skin+"-mobile");
    if (skin === "no-skin") {
      await stock.locator("tbody tr").first().getByRole("button",{name:/^加价率/}).click();
      await stock.getByLabel("加价率",{exact:true}).fill("12");
      await confirmEdit();
      await stock.getByRole("button",{name:/^加价率 12(\.0+)?%/}).first().waitFor();
      await stock.getByRole("button",{name:/^加价率 12(\.0+)?%/}).first().click();
      assert.match(await stock.getByLabel("加价率",{exact:true}).inputValue(), /^12(\.0+)?$/);
      await button(stock,"取消").click();
    }
  }
  assert.deepEqual(issues, []);
  const result = { status: 'passed', counts, sourceHash, screenshots, expectedFailures: expectedFailures.length, consoleErrors: issues };
  await writeFile(resolve(output, 'result.json'), JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result));
  },
});
