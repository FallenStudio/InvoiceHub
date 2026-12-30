/** Real Chrome + isolated FastAPI regression for Wave 0 W0-2 (SFTP/source UI) and W0-3 (Tax KB reader & settings). */
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { runBrowserScenario } from './browser_e2e_support.mjs';

const issues = [];
let expectedResponse = 0;
let expectedConsole = 0;

await runBrowserScenario({
  name: 'wave0-sources-taxkb',
  fixture: 'wave0_sources_taxkb_fixture.py',
  prefix: 'WAVE0_SOURCES_TAXKB_E2E',
  run: async ({ page, base, output, repo }) => {
    page.on('pageerror', (error) => issues.push(error.message));
    page.on('console', (message) => {
      if (message.type() === 'error') {
        if (expectedConsole && message.text().includes(String(expectedConsole))) {
          expectedConsole = 0;
          return;
        }
        issues.push(message.text());
      }
    });
    page.on('response', (response) => {
      const status = response.status();
      if (status >= 400) {
        if (status === expectedResponse && response.url().includes('/api/v1/tax-kb/documents')) {
          expectedResponse = 0;
          return;
        }
        issues.push(`HTTP ${status} ${response.url()}`);
      }
    });

    const assertNoOverflow = async (label) => {
      const metrics = await page.evaluate(() => {
        const vw = window.innerWidth;
        const overflowSelectors = ['.tax-cal-card', '.home-workbench', '.home-tasks', '.tax-kb-shell', '.tax-kb-status-bar', '.tax-proposal-approvals', '.tax-kb-alert', '.tax-kb-insight', '.tax-kb-original'];
        const clipped = [];
        for (const sel of overflowSelectors) {
          for (const el of document.querySelectorAll(sel)) {
            const style = getComputedStyle(el);
            if (style.display === 'none' || style.visibility === 'hidden') continue;
            const rect = el.getBoundingClientRect();
            if (rect.width > 0 && rect.right > vw + 2) {
              clipped.push(`${sel} right=${Math.round(rect.right)} > vw=${vw}`);
            }
          }
        }
        return {
          scrollWidth: document.documentElement.scrollWidth,
          clientWidth: document.documentElement.clientWidth,
          clipped,
        };
      });
      assert(metrics.scrollWidth <= metrics.clientWidth + 1, `${label}: horizontal overflow ${metrics.scrollWidth} > ${metrics.clientWidth}`);
      assert.deepEqual(metrics.clipped, [], `${label}: clipped boxes ${metrics.clipped.join(', ')}`);
    };

    const waitToastClear = async () => {
      await page.locator('.ws-toast').waitFor({ state: 'hidden', timeout: 5000 }).catch(() => {});
    };

    // 0. The start page shares the same month grid and deadlines as the reader.
    const startCal = page.locator('section.tax-cal-card');
    const startTasks = page.locator('section[aria-label="周期任务清单"]');
    const deadline = startCal.getByRole('button', { name: /-15，3 项申报截止/ });
    const assertMonthGrid = async (theme) => {
      await page.setViewportSize({ width: 1440, height: 900 });
      await deadline.waitFor();
      assert.equal(await startCal.getByRole('columnheader').count(), 7);
      const calBox = await startCal.boundingBox();
      const tasksBox = await startTasks.boundingBox();
      assert(calBox && tasksBox && tasksBox.width > 300 && calBox.width > 280, 'Both task board and filing calendar must render cleanly inside the workbench');
      await deadline.hover();
      const popup = startCal.locator('.tax-cal-details--floating');
      await popup.waitFor({ state: 'visible' });
      const box = await popup.boundingBox();
      assert(box && box.x >= 0 && box.y >= 0 && box.x + box.width <= 1440 && box.y + box.height <= 900);
      await popup.hover();
      assert.equal(await popup.locator('li').count(), 3);
      await page.screenshot({ path: resolve(output, `home-calendar-${theme}-desktop.png`),
        clip: { x: 0, y: 0, width: 1440, height: Math.ceil(box.y + box.height + 32) } });
      await page.mouse.move(1, 1);
      await popup.waitFor({ state: 'hidden' });
      await deadline.focus();
      await page.keyboard.press('Tab');
      await page.keyboard.press('Shift+Tab');
      await popup.waitFor({ state: 'visible' });
      await page.keyboard.press('Escape');
      await popup.waitFor({ state: 'hidden' });
      await assertNoOverflow(`home-calendar-${theme}`);

      await page.setViewportSize({ width: 390, height: 844 });
      await deadline.click();
      const details = startCal.locator('.tax-cal-details');
      await details.getByText('增值税、消费税及附加税费申报').waitFor();
      assert.equal(await popup.count(), 0);
      await assertNoOverflow(`home-calendar-${theme}-mobile`);
      const fits = await startTasks.getByRole('textbox', { name: '新建 Markdown 待办' }).evaluate((input) => {
        const ctx = document.createElement('canvas').getContext('2d');
        const style = getComputedStyle(input);
        ctx.font = style.font;
        return ctx.measureText(input.placeholder).width <= input.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
      });
      assert(fits, '390px should show the entire task placeholder');
      await startCal.locator('summary').click();
      await startCal.getByText('数电票蓝字发票开具与红字确认常年提醒').waitFor();
      await page.screenshot({ path: resolve(output, `home-calendar-${theme}-mobile.png`), fullPage: true });
      await startCal.locator('summary').click();
      await deadline.click();
    };

    const health = await page.evaluate(async () => (await fetch('/api/v1/health')).json());
    assert(health.ok && health.status === 'ready' && health.config_path.endsWith('fixture.json'));
    await page.goto(`${base}/workspace/`);
    for (const asset of ['app.js', 'app.css']) {
      const bytes = await readFile(resolve(repo, 'web/static/app/assets', asset));
      const hash = createHash('sha256').update(bytes).digest('hex');
      const url = `/static/app/assets/${asset}?v=${hash.slice(0, 12)}`;
      assert.equal(await page.locator(`[src="${url}"], [href="${url}"]`).count(), 1);
      assert.equal(await page.evaluate(async path => {
        const bytes = await (await fetch(path)).arrayBuffer();
        const sum = await crypto.subtle.digest('SHA-256', bytes);
        return Array.from(new Uint8Array(sum), b => b.toString(16).padStart(2, '0')).join('');
      }, url), hash);
    }
    await page.locator('.ws-tab__close').first().click();
    await assertMonthGrid('light');
    await page.getByRole('button', { name: '切换深色外观', exact: true }).click();
    await page.getByRole('button', { name: '切换浅色外观', exact: true }).waitFor();
    await assertMonthGrid('dark');
    await page.getByRole('button', { name: '切换浅色外观', exact: true }).click();
    await page.goto(`${base}/workspace/?no_skin=1`);
    if (await page.locator('.ws-tab__close').count()) await page.locator('.ws-tab__close').first().click();
    await assertMonthGrid('noskin');
    await page.setViewportSize({ width: 1440, height: 900 });

    // Check the actual tab labels and search input, not only the outer shell.
    const checkList = async (theme) => {
      const shell = page.locator('.tax-kb-shell');
      await shell.getByRole('button', { name: '增值税', exact: true }).click();
      await shell.locator('.tax-kb-doc-card').first().waitFor();
      for (const width of [1440, 390]) {
        await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
        const regions = shell.getByLabel('适用地区').locator('option');
        assert.equal(await regions.count(), 15);
        assert.deepEqual(await regions.evaluateAll(els => els.slice(0, 3).map(el => el.value)), ['000000', '320000', '310000']);
        const quickAdd = shell.getByRole('button', { name: '添加常用词', exact: true });
        const modal = page.getByRole('dialog', { name: '管理常用词' });
        const custom = '研发费用加计扣除';
        await quickAdd.click();
        const draft = modal.getByLabel('新常用词');
        assert(await draft.evaluate(el => el === document.activeElement));
        await draft.fill('增值税');
        await draft.press('Enter');
        await modal.getByRole('alert').getByText(/未重复/).waitFor();
        await draft.fill(custom);
        await draft.press('Enter');
        await shell.getByRole('button', { name: custom, exact: true }).waitFor();
        assert.equal(await shell.locator('.tax-kb-filters__search input').inputValue(), '增值税');
        await quickAdd.click();
        assert(await modal.evaluate(el => el.scrollWidth <= el.clientWidth + 1 && el.getBoundingClientRect().right <= innerWidth));
        await modal.getByRole('button', { name: '移除常用词 ' + custom }).click();
        assert(await draft.evaluate(el => el === document.activeElement));
        await page.keyboard.press('Escape');
        await modal.waitFor({ state: 'hidden' });
        assert.equal(await shell.getByRole('button', { name: custom, exact: true }).count(), 0);
        await assertNoOverflow(`list-${theme}-${width}`);
        const metrics = await shell.evaluate(el => ({
          overflow: el.scrollWidth - el.clientWidth,
          searchBottom: el.querySelector('.tax-kb-filters__search input').getBoundingClientRect().bottom,
          tabs: [...el.querySelectorAll('.tax-kb-authority-tabs button')].map(button => {
            const rect = button.getBoundingClientRect();
            return rect.left >= 0 && rect.right <= innerWidth && rect.height <= 48 && button.scrollWidth <= button.clientWidth + 1;
          }),
        }));
        assert(metrics.overflow <= 1 && metrics.searchBottom < 600, JSON.stringify(metrics));
        assert(metrics.tabs.length === 8 && metrics.tabs.every(Boolean), JSON.stringify(metrics.tabs));
        const pager = shell.getByRole('navigation', { name: '检索结果翻页' });
        const jump = shell.getByLabel('顶部跳转页码', { exact: true });
        await shell.getByText('检索范围 · 总局（全国）', { exact: true }).waitFor();
        await shell.getByText('官网共 23 条', { exact: true }).waitFor();
        assert(await jump.evaluate(el => el.getBoundingClientRect().bottom <= innerHeight));
        const cards = shell.locator('.tax-kb-doc-card');
        assert.match(await cards.first().innerText(), /国税函〔2099〕1号/);
        for (const [n, label] of ['官方政策原文', '官方问题解答', '官方常用资料', '官方表证单书', '官方办税指南'].entries()) {
          assert((await cards.nth(n).innerText()).includes(label));
        }
        await shell.locator('.tax-kb-doc-card__title').first().evaluate(button => {
          if (button.getBoundingClientRect().top >= innerHeight) throw new Error("知识库首条标题不在首屏");
        });
        const readBox = await cards.first().getByRole('button', { name: '阅读原文' }).boundingBox();
        assert(readBox && readBox.y + readBox.height <= page.viewportSize().height, JSON.stringify(readBox));
        // Verify collapsible TAX-06 "试试这样用" panel expands cleanly without overflow across 5 skins x 1440/390.
        const tryToggle = shell.locator('button.tax-kb-try-toggle');
        assert.equal(await tryToggle.getAttribute('aria-expanded'), 'false');
        await tryToggle.click();
        assert.equal(await tryToggle.getAttribute('aria-expanded'), 'true');
        assert.equal(await shell.locator('.tax-prompt-examples__item').count(), 5);
        assert.equal(await shell.locator('.tax-prompt-examples code').count(), 0);
        await assertNoOverflow(`kb-try-prompts-${theme}-${width}`);
        await tryToggle.click();
        assert.equal(await tryToggle.getAttribute('aria-expanded'), 'false');
        await page.screenshot({ path: resolve(output, `kb-${theme}-${width}.png`) });
        await pager.getByText('下一页').click();
        await shell.getByText('合成增值税办理事项（第 11 项）', { exact: true }).waitFor();
        assert.equal(await shell.locator('.tax-kb-doc-card').count(), 10);
        await jump.fill('3');
        await jump.press('Enter');
        const title = shell.getByText('合成增值税办理事项（第 23 项）', { exact: true });
        await title.waitFor();
        assert.equal(await shell.locator('.tax-kb-doc-card').count(), 3);
        assert(await pager.getByText('下一页').isDisabled());
        await pager.scrollIntoViewIfNeeded();
        await assertNoOverflow(`pager-${theme}-${width}`);
        assert(await pager.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
        await page.screenshot({ path: resolve(output, `pager-${theme}-${width}.png`) });
        await pager.getByLabel('跳转页码').fill('1');
        await pager.getByRole('button', { name: '跳转' }).click();
        await shell.getByText('关于增值税申报资料的公告（合成示例）', { exact: true }).waitFor();
        await shell.scrollIntoViewIfNeeded();
        await shell.evaluate(el => el.scrollIntoView({ block: 'start' }));
      }
      await page.setViewportSize({ width: 1440, height: 900 });
    };
    await page.goto(`${base}/workspace/tax-kb?no_skin=1`);
    await checkList('noskin');
    await page.goto(`${base}/workspace/tax-kb`);
    await checkList('light');
    await page.getByRole('button', { name: '切换深色外观', exact: true }).click();
    await page.getByRole('button', { name: '切换浅色外观', exact: true }).waitFor();
    await checkList('dark');
    await page.getByRole('button', { name: '切换浅色外观', exact: true }).click();
    await page.getByRole('button', { name: '切换深色外观', exact: true }).waitFor();
    for (const skin of ['ink-pulse', 'animal-island']) {
      const enabled = await page.evaluate(async id => (await fetch(`/api/v1/skins/${id}/enable`, { method: 'POST' })).ok, skin);
      assert(enabled);
      await page.goto(`${base}/workspace/tax-kb`);
      await page.locator(`html[data-active-skin="${skin}"]`).waitFor({ state: 'attached' });
      await checkList(skin);
    }
    assert(await page.evaluate(async () => (await fetch('/api/v1/skins/reset', { method: 'POST' })).ok));

    // 1. Settings -> #sources (W0-2): 15 tabs (incl. #agent), zero <code>, mounted + SFTP credential UI, preview/confirm save.
    await page.goto(`${base}/workspace/settings#sources`);
    const settingsRoot = page.locator('.workspace-settings');
    await settingsRoot.waitFor({ state: 'visible' });
    assert.equal(await settingsRoot.locator('[role="tab"]').count(), 15);
    assert.equal(await settingsRoot.locator('code').count(), 0);

    const sourcesPanel = page.locator('#ws-settings-panel-sources');
    await sourcesPanel.getByText('合成财务共享盘').waitFor();
    await sourcesPanel.getByText('远端SFTP资料库').waitFor();
    assert((await sourcesPanel.innerText()).includes('目录轻量核对'));
    assert((await sourcesPanel.innerText()).includes('需要配置或重新保存 SFTP 认证凭据'));

    // Switching SFTP credential mode inside non-Tauri mode exposes keystore availability notice and no leaked secrets.
    await sourcesPanel.getByRole('button', { name: '系统凭据 · 密码', exact: true }).click();
    assert((await sourcesPanel.innerText()).includes('未检测到桌面宿主系统凭据库'));

    // Save budget + company binding on mounted source (triggers POST /settings/preview + PATCH confirm: true).
    const mountedCard = sourcesPanel.locator('article.settings-card', { hasText: '合成财务共享盘' });
    await mountedCard.getByRole('button', { name: '1 GiB', exact: true }).click();
    await mountedCard.locator('select').first().selectOption({ label: 'Wave0 测试商贸公司' });
    await mountedCard.getByRole('button', { name: '保存来源设置', exact: true }).click();
    await sourcesPanel.locator('.banner--ok').waitFor({ state: 'visible' });
    await assertNoOverflow('settings-sources-light');

    // 2. Settings -> #tax-kb (W0-3): budget CAS save, source status table, zero <code>, then open reader.
    await page.locator('#ws-settings-tab-tax-kb').click();
    const taxKbSettings = page.locator('#ws-settings-panel-tax-kb');
    await taxKbSettings.getByRole('cell', { name: '国家税务总局', exact: true }).waitFor();
    await taxKbSettings.getByRole('button', { name: '128 MiB', exact: true }).click();
    await taxKbSettings.getByRole('button', { name: '保存知识库设置', exact: true }).click();
    await taxKbSettings.locator('.banner--ok').waitFor({ state: 'visible' });
    assert.equal(await settingsRoot.locator('code').count(), 0);
    await taxKbSettings.locator('select').selectOption('440300');
    await taxKbSettings.getByRole('button', { name: '探测官方源状态' }).click();
    const observation = taxKbSettings.getByRole('row', { name: /znhd\.shenzhen\./ });
    await observation.getByText('在线可用').waitFor();
    assert.match(await observation.innerText(), /\d{4}-\d\d-\d\dT/);

    await taxKbSettings.getByRole('button', { name: '打开知识库阅读器', exact: true }).click();
    await page.waitForURL('**/workspace/tax-kb**');

    // 3. Tax KB reader (/workspace/tax-kb): default 税费知识库 tab, online vs local scope, Calendar tab, PII guard, dual-pane reader, clause highlight, pin, 12366 Q&A.
    const kbShell = page.locator('.tax-kb-shell');
    await kbShell.waitFor({ state: 'visible' });
    assert((await kbShell.innerText()).includes('联网查询'));
    await kbShell.locator('.tax-kb-connection summary').click();
    assert((await kbShell.innerText()).includes('已允许知识库和日历联网'));
    assert((await kbShell.innerText()).includes('全局笔记 1 篇'));
    await kbShell.locator('.tax-kb-connection summary').click();
    await kbShell.getByText('输入关键词或选择常用词，查询官方公开资料').waitFor();
    assert.equal(await kbShell.getByRole('tab', { name: '税费知识库', exact: true }).getAttribute('aria-selected'), 'true');
    assert.match(await kbShell.getByRole('link', { name: '北京电子税务局税费知识库官网 ↗' }).getAttribute('href'), /etax\.beijing\.chinatax\.gov\.cn/);
    await kbShell.locator('button.tax-kb-quick-chip', { hasText: '增值税' }).click();
    await kbShell.getByText('统一税费知识库', { exact: true }).first().waitFor();
    await kbShell.getByLabel('适用地区').selectOption('310000');
    await kbShell.getByRole('link', { name: '上海电子税务局税费知识库官网 ↗' }).waitFor();
    await kbShell.getByText('检索范围 · 总局 + 上海市', { exact: true }).waitFor();
    await kbShell.getByRole('button', { name: '下一页', exact: true }).click();
    const secondPageTitle = kbShell.getByText('合成增值税办理事项（第 15 项）', { exact: true });
    const expectedLink = 'https://znhd.shanghai.chinatax.gov.cn:8443/znhdzsknsrd/detail?id=99015';
    const selected = kbShell.locator('.tax-kb-doc-card', { hasText: '合成增值税办理事项（第 15 项）' });
    assert.equal(await selected.getByRole('link', { name: '查看官网 ↗' }).getAttribute('href'), expectedLink);
    await secondPageTitle.click();
    assert.equal(await kbShell.getByRole('link', { name: '官方原文 ↗' }).getAttribute('href'), expectedLink);
    await kbShell.getByRole('button', { name: '← 返回列表', exact: true }).click();
    await secondPageTitle.waitFor();
    assert(await secondPageTitle.evaluate(el => document.activeElement === el && el.getBoundingClientRect().top < innerHeight));
    // A successful title lookup with an empty article must not be mistaken for
    // a network outage, nor may the previous article's link remain available.
    const nextTitle = kbShell.getByText('合成增值税办理事项（第 16 项）', { exact: true });
    const recoveryLink = expectedLink.replace('99015', '99016');
    expectedResponse = expectedConsole = 503;
    await nextTitle.click();
    const recovery = kbShell.locator('.tax-kb-reader [role="alert"]');
    await recovery.getByText(/未能核对这篇资料的正文/).waitFor();
    assert.equal(expectedResponse, 0);
    assert.equal(await recovery.getByRole('link').getAttribute('href'), recoveryLink);
    assert.equal(await kbShell.locator('.tax-kb-original').count(), 0);
    await waitToastClear();
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
      await assertNoOverflow(`article-recovery-${width}`);
      await page.screenshot({ path: resolve(output, `article-recovery-${width}.png`) });
    }
    await recovery.getByRole('button', { name: '重新尝试获取' }).click();
    const original = kbShell.locator('.tax-kb-original');
    await original.getByText(/本页为合成的办理流程/).waitFor();
    assert.equal(await kbShell.getByRole('link', { name: '官方原文 ↗' }).getAttribute('href'), recoveryLink);
    await kbShell.getByRole('button', { name: '← 返回列表', exact: true }).click();
    await nextTitle.waitFor();
    assert(await nextTitle.evaluate(el => document.activeElement === el && el.getBoundingClientRect().top < innerHeight));
    await page.setViewportSize({ width: 1440, height: 900 });
    await kbShell.getByLabel('适用地区').selectOption('320000');
    await kbShell.getByText(/江苏网页入口受限，参考北京站/).waitFor();
    await kbShell.getByText('检索范围 · 总局 + 江苏省', { exact: true }).waitFor();
    await kbShell.getByLabel('适用地区').selectOption('000000');
    await kbShell.getByLabel('官方栏目').selectOption('180');
    await kbShell.getByRole('button', { name: /主题目录/ }).click();
    await kbShell.getByLabel('第1级目录').selectOption('37290');
    await kbShell.getByLabel('第2级目录').selectOption('123');
    await kbShell.getByLabel('第3级目录').selectOption('456');
    await page.setViewportSize({ width: 390, height: 844 });
    await assertNoOverflow('catalog-mobile');
    await page.screenshot({ path: resolve(output, 'catalog-mobile.png') });
    await kbShell.getByRole('button', { name: '浏览目录', exact: true }).click();
    await kbShell.getByText('已修改', { exact: true }).waitFor();
    await kbShell.getByRole('button', { name: '阅读原文' }).click();
    const attachment = kbShell.getByRole('link', { name: /合成附件.xlsx/ });
    assert.match(await attachment.getAttribute('href'), /^https:\/\/static\.tpass\.chinatax\.gov\.cn\//);
    assert.match(await attachment.innerText(), /2.0 KiB/);
    await assertNoOverflow('attachment-mobile');
    await kbShell.getByRole('button', { name: '← 返回列表' }).click();
    await page.setViewportSize({ width: 1440, height: 900 });
    await kbShell.getByLabel('官方栏目').selectOption('181');
    await kbShell.getByRole('button', { name: '检索', exact: true }).click();
    await kbShell.getByText('12366问答：增值税小规模纳税人免税优惠如何适用？').waitFor();
    await kbShell.getByRole('tab', { name: '综合检索', exact: true }).click();
    await kbShell.getByText(/仅汇总部分结果/).waitFor();
    await waitToastClear();
    await assertNoOverflow('tax-kb-list-light');
    await page.screenshot({ path: resolve(output, 'tax-kb-list-light.png'), fullPage: true });

    // Hot-search chip runs online search (FGK + ZNHD) and surfaces source badge; switching to 仅查本机 stays local.
    await kbShell.locator('button.tax-kb-quick-chip', { hasText: '增值税' }).click();
    await kbShell.getByText(/实时联网结果|近期联网结果/).waitFor();
    await kbShell.getByText('总局法规库').first().waitFor();
    await kbShell.locator('[aria-label="查询范围"] button', { hasText: '本地缓存' }).click();
    await kbShell.locator('.tax-kb-origin-strip').getByText('本地缓存', { exact: true }).waitFor();
    await kbShell.locator('[aria-label="查询范围"] button', { hasText: '联网查询' }).click();

    await kbShell.getByText('点击「检索」后才会联网查询输入的内容').waitFor();
    await kbShell.getByRole('button', { name: '检索', exact: true }).click();
    for (const [tab, title, path] of [
      ['12366 办税指南', '合成增值税办税指南', '/bsznBLH/getOneBszn?bh=guide-synthetic'],
      ['12366 税法查询', '增值税合成法条', '/sscx/detail?code=law-synthetic&flag=1'],
    ]) {
      await kbShell.getByRole('tab', { name: tab, exact: true }).click();
      if (tab === '12366 办税指南') {
        await kbShell.getByRole('button', { name: /指南目录/ }).click();
        await kbShell.getByLabel('第1级目录').selectOption('505');
        await kbShell.getByRole('button', { name: '检索', exact: true }).click();
        await kbShell.getByText(/当前目录 · 1-申报纳税/).waitFor();
      }
      const result = kbShell.locator('.tax-kb-doc-card', { hasText: title });
      await result.waitFor();
      assert.equal(await result.getByRole('link', { name: '查看官网 ↗' }).getAttribute('href'), `https://12366.chinatax.gov.cn${path}`);
      await result.getByRole('button', { name: '阅读原文', exact: true }).click();
      await kbShell.locator('.tax-kb-original').getByText(/合成正文与办理资料/).waitFor();
      await page.setViewportSize({ width: 390, height: 844 });
      const grade = tab === '12366 办税指南' ? 'B 级原文' : 'A 级原文';
      await kbShell.getByRole('button', { name: grade, exact: true }).waitFor();
      await assertNoOverflow(tab);
      if (tab === '12366 办税指南') {
        await kbShell.getByText('【办理材料】', { exact: true }).waitFor();
        await kbShell.getByRole('button', { name: '解读与问答', exact: true }).click();
        await kbShell.getByRole('button', { name: '联网阅读', exact: true }).click();
        await kbShell.getByText('增值税合成法条', { exact: true }).first().waitFor();
      }
      assert.equal(await kbShell.getByRole('link', { name: /合成说明.pdf/ }).getAttribute('href'),
        'https://12366.chinatax.gov.cn/sscx/downloadFile?fileid=555');
      await page.setViewportSize({ width: 1440, height: 900 });
      await kbShell.getByRole('button', { name: '← 返回列表', exact: true }).click();
    }

    // The knowledge base uses the same calendar and full day details.
    await kbShell.getByRole('tab', { name: '月度办税日历', exact: true }).click();
    await kbShell.locator('section.tax-cal-card').getByRole('button', { name: /-25，1 项申报截止/ }).click();
    await kbShell.locator('.tax-cal-details').getByText('用人单位社会保险费申报缴纳').waitFor();
    await kbShell.getByRole('tab', { name: '综合检索', exact: true }).click();

    expectedResponse = expectedConsole = 422;
    await kbShell.locator('.tax-kb-filters__search input').fill('91320000123456789X');
    await kbShell.getByRole('button', { name: '检索', exact: true }).click();
    await kbShell.locator('[role="alert"]').waitFor({ state: 'visible' });
    assert((await kbShell.locator('[role="alert"]').innerText()).includes('企业身份'));
    assert.equal(expectedResponse, 0);
    assert.equal(await kbShell.locator('.tax-kb-doc-card, .tax-kb-origin-strip').count(), 0);

    await kbShell.getByRole('button', { name: '清空', exact: true }).click();
    await kbShell.locator('[aria-label="查询范围"] button', { hasText: '本地缓存' }).click();
    await kbShell.getByLabel('排序').selectOption('publish_date_desc');
    const firstDate = kbShell.locator('.tax-kb-doc-card').first().locator('time').first();
    await firstDate.waitFor();
    const newest = await firstDate.innerText();
    await kbShell.getByLabel('排序').selectOption('publish_date_asc');
    await kbShell.locator('.tax-kb-doc-card').first().getByText(/关于增值税小规模纳税人减免/).waitFor();
    assert((await firstDate.innerText()) < newest);
    const policyCard = kbShell.locator('.tax-kb-doc-card', { hasText: '关于增值税小规模纳税人减免增值税政策的合成公告' });
    await policyCard.waitFor();
    await policyCard.getByRole('button', { name: '阅读原文', exact: true }).click();

    const reader = kbShell.locator('.tax-kb-reader');
    await reader.locator('.tax-kb-alert').waitFor({ state: 'visible' });
    assert((await reader.locator('.tax-kb-alert').innerText()).includes('小规模纳税人减免政策续延合成通知'));
    assert.equal(await reader.locator('.tax-kb-original script').count(), 0);
    assert.equal(await page.evaluate(() => window.__xss), undefined);
    assert((await reader.innerText()).includes('AI 预解读草稿'));
    assert.equal(await reader.getByRole('checkbox', { name: /附带政策全文/ }).isChecked(), true);
    assert.equal(await reader.getByRole('checkbox', { name: /引导 MCP Agent/ }).isChecked(), true);
    await reader.getByRole('button', { name: '复制 MCP 解读并回写笔记指令' }).waitFor({ state: 'visible' });
    const rightPaneBounds = await page.evaluate(() => {
      const insight = document.querySelector('.tax-kb-insight');
      if (!insight) return { ok: false, reason: 'missing .tax-kb-insight' };
      const outer = insight.getBoundingClientRect();
      const overflowing = [];
      for (const sel of ['.tax-kb-isolation-header', '.tax-kb-ai-card', '.tax-kb-ai-toggle', '.tax-kb-right-tabs']) {
        for (const el of insight.querySelectorAll(sel)) {
          const rect = el.getBoundingClientRect();
          if (rect.right > outer.right + 1 || el.scrollWidth > el.clientWidth + 1) {
            overflowing.push({ sel, right: rect.right, outerRight: outer.right, scrollWidth: el.scrollWidth, clientWidth: el.clientWidth });
          }
        }
      }
      return { ok: overflowing.length === 0, overflowing };
    });
    assert.equal(rightPaneBounds.ok, true, `Right insight pane overflowed: ${JSON.stringify(rightPaneBounds.overflowing)}`);

    await reader.locator('button.tax-kb-clause-btn').first().click();
    const highlighted = reader.locator('.tax-kb-md__block.is-highlighted');
    await highlighted.waitFor({ state: 'visible' });
    assert((await highlighted.innerText()).includes('对月销售额10万元以下'));

    await reader.getByRole('button', { name: '钉选离线常驻', exact: true }).click();
    await reader.getByRole('button', { name: '已钉选常驻', exact: true }).waitFor();
    await waitToastClear();

    // 4. Light / Website-Dark / 390px Narrow / ?no_skin=1 verification on dual-pane reader.
    await assertNoOverflow('tax-kb-desktop-light');
    await page.screenshot({ path: resolve(output, 'tax-kb-desktop-light.png'), fullPage: true });

    await page.getByRole('button', { name: '切换深色外观', exact: true }).click();
    await page.getByRole('button', { name: '切换浅色外观', exact: true }).waitFor();
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
    await assertNoOverflow('tax-kb-desktop-dark');
    await page.screenshot({ path: resolve(output, 'tax-kb-desktop-dark.png'), fullPage: true });

    await page.setViewportSize({ width: 390, height: 844 });
    const switchGroup = reader.locator('.tax-kb-mobile-switch');
    await switchGroup.waitFor({ state: 'visible' });
    await assertNoOverflow('tax-kb-mobile-original');
    await switchGroup.getByRole('button', { name: '解读与问答', exact: true }).click();
    await reader.locator('.tax-kb-insight').waitFor({ state: 'visible' });
    await assertNoOverflow('tax-kb-mobile-insight');
    await page.screenshot({ path: resolve(output, 'tax-kb-mobile-dark.png'), fullPage: true });

    // Open related 12366 Q&A document from insight pane.
    await reader.getByRole('button', { name: '打开问答原文', exact: true }).click();
    await reader.getByText('按季申报的增值税小规模纳税人').waitFor();

    // K1.5 Global Notes Tab -> open note -> switch to dual-pane comparison -> jump from note clause_ref -> mark reviewed.
    await page.setViewportSize({ width: 1440, height: 900 });
    await reader.getByRole('button', { name: '← 返回列表', exact: true }).click();
    await kbShell.getByRole('tab', { name: '解读笔记（全局）', exact: true }).click();
    const noteCard = kbShell.locator('.tax-kb-doc-card', { hasText: '小规模纳税人免征增值税与开票实务备忘' });
    await noteCard.waitFor();
    await noteCard.getByRole('link', { name: '查看引用官网 ↗' }).waitFor();
    await noteCard.getByRole('button', { name: '阅读笔记', exact: true }).click();
    await kbShell.getByRole('button', { name: '对照阅读原文 + 本篇笔记', exact: true }).click();
    await reader.locator('.tax-kb-note-pane').waitFor({ state: 'visible' });
    await reader.locator('button.tax-kb-clause-btn--inline').first().click();
    await reader.locator('.tax-kb-md__block.is-highlighted').waitFor({ state: 'visible' });
    await reader.getByRole('button', { name: '标为已人工复核', exact: true }).click();
    await reader.getByRole('button', { name: '改回 AI 草稿', exact: true }).waitFor();
    await assertNoOverflow('tax-kb-notes-compare-desktop');

    // Verify clearing unpinned cache never deletes global notes.
    await kbShell.locator('.tax-kb-connection summary').click();
    await kbShell.getByRole('button', { name: '缓存与源设置', exact: true }).click();
    await page.waitForURL('**/workspace/settings**');
    await taxKbSettings.getByRole('button', { name: '清理未钉选缓存', exact: true }).click();
    await taxKbSettings.locator('.banner--ok').waitFor({ state: 'visible' });
    assert((await taxKbSettings.innerText()).includes('全局解读笔记 1 篇独立存放'));

    // Verify Bookkeeping -> Tax subtabs preserve CompanyTax default & switch to Company Matches.
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${base}/workspace/bookkeeping?no_skin=1`);
    assert.equal(await page.locator('link[data-active-skin]').count(), 0);
    await page.locator('.ws-sidebar .company-trigger').click();
    await page.getByRole('dialog', { name: '切换公司' }).getByRole('button', { name: 'Wave0 测试商贸公司', exact: true }).click();
    await page.locator('.pillar-menu').getByRole('button', { name: '税费记录', exact: true }).click();
    await page.locator('section[aria-label="税费记录"]:visible').waitFor({ state: 'visible' });
    await page.getByRole('tab', { name: '本公司政策候选', exact: true }).click();
    const embeddedKb = page.locator('.tax-kb-shell:visible');
    await embeddedKb.waitFor({ state: 'visible' });
    await embeddedKb.getByText(/地区码、会计准则、税费种认定/).waitFor({ state: 'visible' });
    await assertNoOverflow('bookkeeping-tax-noskin');

    assert.deepEqual(issues, []);
    await writeFile(resolve(output, 'result.json'), JSON.stringify({ status: 'passed', consoleErrors: issues }, null, 2));
    console.log(JSON.stringify({ status: 'passed', output }));
  },
});
