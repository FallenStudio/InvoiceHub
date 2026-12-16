/** Real Chrome + isolated FastAPI regression for Wave 0 W0-2 (SFTP/source UI) and W0-3 (Tax KB reader & settings). */
import assert from 'node:assert/strict';
import { writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { runBrowserScenario } from './browser_e2e_support.mjs';

const issues = [];
let allowNext422Response = false;
let allowNext422Console = false;

await runBrowserScenario({
  name: 'wave0-sources-taxkb',
  fixture: 'wave0_sources_taxkb_fixture.py',
  prefix: 'WAVE0_SOURCES_TAXKB_E2E',
  run: async ({ page, base, output }) => {
    page.on('pageerror', (error) => issues.push(error.message));
    page.on('console', (message) => {
      if (message.type() === 'error') {
        if (allowNext422Console && message.text().includes('422')) {
          allowNext422Console = false;
          return;
        }
        issues.push(message.text());
      }
    });
    page.on('response', (response) => {
      const status = response.status();
      if (status >= 400) {
        if (allowNext422Response && status === 422 && response.url().includes('/api/v1/tax-kb/documents')) {
          allowNext422Response = false;
          return;
        }
        issues.push(`HTTP ${status} ${response.url()}`);
      }
    });

    const assertNoOverflow = async (label) => {
      const metrics = await page.evaluate(() => {
        const vw = window.innerWidth;
        const overflowSelectors = ['.tax-cal-card', '.ws-start-welcome', '.tax-kb-shell', '.tax-kb-status-bar', '.tax-proposal-approvals', '.tax-kb-alert', '.tax-kb-insight', '.tax-kb-original'];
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

    // 0. HomeView start page: blue-box monthly filing calendar sits ABOVE moved-down red-box welcome block.
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${base}/workspace/`);
    await page.locator('.ws-tab__close').first().click();
    const startCal = page.locator('section.tax-cal-card');
    const startWelcome = page.locator('.ws-start-welcome');
    await startCal.waitFor({ state: 'visible' });
    await startWelcome.waitFor({ state: 'visible' });
    await startCal.getByText('增值税、消费税及附加税费申报').waitFor();
    const calBox = await startCal.boundingBox();
    const welcomeBox = await startWelcome.boundingBox();
    assert(calBox && welcomeBox && calBox.y + calBox.height <= welcomeBox.y + 2, 'TaxFilingCalendarCard must render strictly above .ws-start-welcome');
    assert.equal(await startCal.locator('.tax-cal-item').count(), 4);
    await assertNoOverflow('home-start-calendar-light');
    // Capture in default compact 4-item state so both calendar and full welcome/.facts fit cleanly together.
    await page.screenshot({ path: resolve(output, 'home-start-calendar-light.png'), fullPage: true });
    await startCal.getByRole('button', { name: /展开全部/ }).click();
    assert.equal(await startCal.locator('.tax-cal-item').count(), 5);
    await startCal.getByRole('button', { name: '收起多余事项', exact: true }).click();

    await page.setViewportSize({ width: 390, height: 844 });
    await assertNoOverflow('home-start-calendar-mobile');
    await page.screenshot({ path: resolve(output, 'home-start-calendar-mobile.png'), fullPage: true });
    await page.setViewportSize({ width: 1440, height: 900 });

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

    await taxKbSettings.getByRole('button', { name: '打开知识库阅读器', exact: true }).click();
    await page.waitForURL('**/workspace/tax-kb**');

    // 3. Tax KB reader (/workspace/tax-kb): default 全部 tab, online vs local scope, Calendar tab, PII guard, dual-pane reader, clause highlight, pin, 12366 Q&A.
    const kbShell = page.locator('.tax-kb-shell');
    await kbShell.waitFor({ state: 'visible' });
    assert((await kbShell.innerText()).includes('联网优先 + 本机缓存'));
    assert((await kbShell.innerText()).includes('免登录官方三源已接入'));
    assert((await kbShell.innerText()).includes('全局笔记 1 篇'));
    // Default tab "全部（法规 + 问答）" surfaces both A-level statute and B-level 12366 Q&A immediately.
    await kbShell.getByText('12366问答：季度 30 万以下小规模如何开具数电票').waitFor();
    await waitToastClear();
    await assertNoOverflow('tax-kb-list-light');
    await page.screenshot({ path: resolve(output, 'tax-kb-list-light.png'), fullPage: true });

    // Hot-search chip runs online search (FGK + ZNHD) and surfaces source badge; switching to 仅查本机 stays local.
    await kbShell.locator('button.tax-kb-quick-chip', { hasText: '增值税' }).click();
    await kbShell.getByText('实时联网结果').waitFor();
    await kbShell.getByText('总局法规库').first().waitFor();
    await kbShell.locator('[aria-label="查询范围"] button', { hasText: '仅查本机' }).click();
    await kbShell.getByText('仅查本机缓存').waitFor();
    await kbShell.locator('[aria-label="查询范围"] button', { hasText: '联网 + 本机' }).click();

    // Monthly filing calendar tab inside Tax KB renders all 5 items.
    await kbShell.getByRole('tab', { name: '月度办税日历', exact: true }).click();
    await kbShell.locator('section.tax-cal-card .tax-cal-item').nth(4).waitFor({ state: 'visible' });
    await kbShell.getByRole('tab', { name: '全部（法规 + 问答）', exact: true }).click();

    allowNext422Response = true;
    allowNext422Console = true;
    await kbShell.locator('.tax-kb-filters__search input').fill('91320000123456789X');
    await kbShell.getByRole('button', { name: '检索', exact: true }).click();
    await kbShell.locator('[role="alert"]').waitFor({ state: 'visible' });
    assert((await kbShell.locator('[role="alert"]').innerText()).includes('企业身份'));
    allowNext422Response = false;

    await kbShell.getByRole('button', { name: '清空', exact: true }).click();
    const policyCard = kbShell.locator('.tax-kb-doc-card', { hasText: '关于增值税小规模纳税人减免增值税政策的合成公告' });
    await policyCard.waitFor();
    await policyCard.getByRole('button', { name: '阅读原文', exact: true }).click();

    const reader = kbShell.locator('.tax-kb-reader');
    await reader.locator('.tax-kb-alert').waitFor({ state: 'visible' });
    assert((await reader.locator('.tax-kb-alert').innerText()).includes('小规模纳税人减免政策续延合成通知'));
    assert.equal(await reader.locator('.tax-kb-original script').count(), 0);
    assert.equal(await page.evaluate(() => window.__xss), undefined);
    assert((await reader.innerText()).includes('AI 预解读草稿'));
    assert.equal(await reader.locator('.tax-kb-ai-toggle input[type="checkbox"]').isChecked(), true);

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
    await noteCard.getByRole('button', { name: '阅读笔记', exact: true }).click();
    await kbShell.getByRole('button', { name: '对照阅读原文 + 本篇笔记', exact: true }).click();
    await reader.locator('.tax-kb-note-pane').waitFor({ state: 'visible' });
    await reader.locator('button.tax-kb-clause-btn--inline').first().click();
    await reader.locator('.tax-kb-md__block.is-highlighted').waitFor({ state: 'visible' });
    await reader.getByRole('button', { name: '标为已人工复核', exact: true }).click();
    await reader.getByRole('button', { name: '改回 AI 草稿', exact: true }).waitFor();
    await assertNoOverflow('tax-kb-notes-compare-desktop');

    // Verify clearing unpinned cache never deletes global notes.
    await kbShell.getByRole('button', { name: '缓存与源设置', exact: true }).click();
    await page.waitForURL('**/workspace/settings**');
    await taxKbSettings.getByRole('button', { name: '清理未钉选缓存', exact: true }).click();
    await taxKbSettings.locator('.banner--ok').waitFor({ state: 'visible' });
    assert((await taxKbSettings.innerText()).includes('全局解读笔记 1 篇独立存放'));

    // Verify Bookkeeping -> Tax subtabs preserve CompanyTax default & switch to Company Matches.
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${base}/workspace/bookkeeping?no_skin=1`);
    assert.equal(await page.locator('link[data-active-skin]').count(), 0);
    await page.locator('.ws-sidebar').getByRole('button', { name: /Wave0 测试商贸公司（/ }).click();
    await page.getByRole('tab', { name: '税费', exact: true }).click();
    await page.locator('section[aria-label="税费记录"]:visible').waitFor({ state: 'visible' });
    await page.getByRole('tab', { name: '本公司适用政策', exact: true }).click();
    const embeddedKb = page.locator('.tax-kb-shell:visible');
    await embeddedKb.waitFor({ state: 'visible' });
    await embeddedKb.getByText(/地区码、会计准则、税费种认定/).waitFor({ state: 'visible' });
    await assertNoOverflow('bookkeeping-tax-noskin');

    assert.deepEqual(issues, []);
    await writeFile(resolve(output, 'result.json'), JSON.stringify({ status: 'passed', consoleErrors: issues }, null, 2));
    console.log(JSON.stringify({ status: 'passed', output }));
  },
});
