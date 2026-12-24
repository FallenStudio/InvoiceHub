/** Real Chromium + isolated FastAPI regression for Wave 4 (W4-1 native modules + W4-2 skins/projects/classic index). */
import assert from 'node:assert/strict';
import { readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { runBrowserScenario } from './browser_e2e_support.mjs';

const issues = [];

await runBrowserScenario({
  name: 'wave4-native-skins',
  fixture: 'wave4_native_skins_fixture.py',
  prefix: 'WAVE4_E2E',
  run: async ({ page, base, output, repo }) => {
    page.on('pageerror', (error) => issues.push(`pageerror: ${error.message}`));
    page.on('console', (message) => {
      if (message.type() === 'error') {
        issues.push(`console.error: ${message.text()}`);
      }
    });
    page.on('response', (response) => {
      if (response.status() >= 400) {
        issues.push(`HTTP ${response.status()} ${response.url()}`);
      }
    });

    const assertNoOverflow = async (label) => {
      const metrics = await page.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        clientWidth: document.documentElement.clientWidth,
      }));
      assert(metrics.scrollWidth <= metrics.clientWidth + 1, `${label}: horizontal overflow ${metrics.scrollWidth} > ${metrics.clientWidth}`);
    };

    const assertZeroIframes = async (label) => {
      const count = await page.locator('iframe').count();
      assert.equal(count, 0, `${label}: expected zero iframes, found ${count}`);
    };

    // 1. Native Vue modules (OCR / Consistency / Documents + Batch Inbound / Bookkeeping mapping+setup).
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto(`${base}/workspace/ocr`);
    await page.locator('[aria-label="OCR 工作台"]').waitFor({ state: 'visible' });
    await assertZeroIframes('ocr');
    await assertNoOverflow('ocr-1280');

    // Home -> select monitored company -> check invoice -> batch inbound handoff into native WorkspaceDocuments.
    await page.goto(`${base}/workspace/`);
    await page.locator('.ws-sidebar button.ws-node', { hasText: 'Wave4 测试公司' }).first().click();
    await page.locator('.ws-sidebar .ws-toggle').first().click();
    await page.locator('.ws-sidebar button.ws-node', { hasText: '成本发票' }).first().click();
    await page.locator('.directory-invoices-table tbody input[type="checkbox"]').first().check();
    await page.locator('.selection-bar').getByRole('button', { name: '更多操作' }).click().catch(async () => {
      await page.locator('.selection-bar').getByRole('button', { name: /入库单/ }).click();
    });
    const batchMenuBtn = page.getByRole('menuitem', { name: '批量开具入库单' });
    if (await batchMenuBtn.isVisible().catch(() => false)) {
      await batchMenuBtn.click();
    }
    await page.waitForURL('**/workspace/documents**');
    await page.locator('[aria-label="单据工作台"]').waitFor({ state: 'visible' });
    await page.locator('[aria-label="批量开具入库单"]').waitFor({ state: 'visible' });
    await assertZeroIframes('documents');
    await assertNoOverflow('documents-1280');

    // Consistency native view
    await page.goto(`${base}/workspace/consistency`);
    await page.locator('.ws-sidebar button.ws-node', { hasText: 'Wave4 测试公司' }).first().click();
    await page.locator('[aria-label="一致性报告"]').waitFor({ state: 'visible' });
    await assertZeroIframes('consistency');
    await assertNoOverflow('consistency-1280');

    // Bookkeeping mapping & setup native views
    await page.goto(`${base}/workspace/bookkeeping`);
    await page.locator('.ws-sidebar button.ws-node', { hasText: 'Wave4 测试公司' }).first().click();
    await page.locator('.bookkeeping-workspace').waitFor({ state: 'visible' });
    await page.getByRole('tab', { name: '映射规则', exact: true }).click();
    await page.locator('[aria-label="做账映射规则"]').waitFor({ state: 'visible' });
    await assertZeroIframes('bookkeeping-mapping');
    await page.getByRole('tab', { name: '账套设置', exact: true }).click();
    await page.locator('[aria-label="做账账套设置"]').waitFor({ state: 'visible' });
    await assertZeroIframes('bookkeeping-setup');
    await assertNoOverflow('bookkeeping-setup-1280');

    // 2. Project rename -> rename history & alias removal modal (W4-2A).
    await page.goto(`${base}/workspace/`);
    await page.locator('.ws-sidebar button.ws-node', { hasText: 'Wave4 测试公司' }).first().click();
    await page.locator('.company-tools summary[aria-label="公司工具"]').click();
    await page.locator('#company-tab-projects').click();
    const projectsSection = page.locator('section[aria-label="项目"]');
    await projectsSection.getByRole('button', { name: '重命名 旧项目' }).click();
    const renameModal = page.locator('.ws-modal');
    await renameModal.locator('input[type="text"]').fill('新项目');
    await renameModal.getByRole('button', { name: '预览影响', exact: true }).click();
    await renameModal.getByRole('button', { name: '确认重命名', exact: true }).click();
    await projectsSection.getByText('已将项目「旧项目」重命名为「新项目」').waitFor();

    await projectsSection.getByRole('button', { name: /重命名历史与映射/ }).click();
    const historyModal = page.locator('.ws-modal');
    await historyModal.getByText('旧项目').first().waitFor();
    await historyModal.getByRole('button', { name: '移除映射', exact: true }).click();
    await projectsSection.getByText('已移除备注映射「旧项目」').waitFor();

    // 3. Classic index (/): tag dots, tag filter, tag menu save, batch project edit (W4-2C).
    await page.goto(`${base}/`);
    await page.locator('#invoiceBody tr').first().waitFor({ state: 'visible' });
    // Right-click first row to open tag menu and apply "待复核".
    await page.locator('#invoiceBody tr').first().click({ button: 'right' });
    const tagMenu = page.locator('#classicTagMenu');
    await tagMenu.waitFor({ state: 'visible' });
    await tagMenu.getByRole('menuitemcheckbox', { name: /待复核/ }).click();
    await page.locator('#invoiceBody .classic-tag-dot').first().waitFor({ state: 'visible' });

    // Filter by tag via #tagFilter.
    const tagValue = await page.locator('#tagFilter option').nth(2).getAttribute('value');
    await page.locator('#tagFilter').selectOption(tagValue);
    await page.getByRole('button', { name: '应用筛选', exact: true }).click();
    await page.waitForFunction(() => document.querySelectorAll('#invoiceBody tr').length === 1);
    await page.getByRole('button', { name: '重置', exact: true }).click();
    await page.waitForFunction(() => document.querySelectorAll('#invoiceBody tr').length === 2);

    // Select both rows and run batch project edit.
    await page.locator('#selectAllInvoicesBtn').click();
    await page.locator('#invoiceSelectionMoreBtn').click();
    await page.locator('#batchProjectInvoicesBtn').click();
    const projectDialog = page.locator('#invoiceProjectDialog');
    await projectDialog.waitFor({ state: 'visible' });
    await projectDialog.locator('#invoiceProjectInput').fill('经典批量项目');
    await projectDialog.locator('#invoiceProjectSaveBtn').click();
    await projectDialog.waitFor({ state: 'hidden' });
    await page.getByText('经典批量项目').first().waitFor({ state: 'visible' });

    // 4. Five appearances (default light, website-dark, ink-pulse, animal-island, ?no_skin=1) at 1440x900, 1280x800 & 390x844.
    const skinChecks = [
      { name: 'light', enable: 'reset', url: `${base}/workspace/` },
      { name: 'website-dark', enable: 'website-dark', url: `${base}/workspace/` },
      { name: 'ink-pulse', enable: 'ink-pulse', url: `${base}/workspace/` },
      { name: 'animal-island', enable: 'animal-island', url: `${base}/workspace/` },
      { name: 'no-skin', enable: null, url: `${base}/workspace/?no_skin=1` },
    ];
    for (const check of skinChecks) {
      if (check.enable === 'reset') {
        await page.evaluate(() => fetch('/api/v1/skins/reset', { method: 'POST', credentials: 'same-origin' }));
      } else if (check.enable) {
        await page.evaluate((id) => fetch(`/api/v1/skins/${id}/enable`, { method: 'POST', credentials: 'same-origin' }), check.enable);
      }
      for (const vp of [{ width: 1440, height: 900 }, { width: 1280, height: 800 }, { width: 390, height: 844 }]) {
        await page.emulateMedia({ reducedMotion: vp.width === 390 ? 'reduce' : 'no-preference' });
        await page.setViewportSize(vp);
        await page.goto(check.url);
        await page.locator('.rail').waitFor({ state: 'visible' });
        if (check.enable && check.enable !== 'reset') {
          await page.waitForFunction((expected) => document.documentElement.dataset.activeSkin === expected, check.enable);
        }
        if (check.name === 'no-skin' || check.name === 'light') {
          assert.equal(await page.locator('#activeSkinStylesheet').count(), 0);
          assert.equal(await page.evaluate(() => document.documentElement.dataset.activeSkin ?? ''), '');
        }
        // Home opens the monitored company once per visit. Exercise its real close
        // action before checking the artwork that only appears with no tabs.
        await page.locator('.ws-tab__close').click();
        const welcome = page.locator('.ws-start-welcome');
        await welcome.waitFor();
        await page.evaluate(() => document.fonts.ready);
        if (check.name === 'ink-pulse' || check.name === 'animal-island') {
          const href = await page.locator('#activeSkinStylesheet').getAttribute('href');
          assert.match(href, /skin\.css\?v=.+/);
          const url = new URL(href, base);
          assert.equal(url.origin, base);
          assert.equal(url.pathname, '/api/v1/skins/' + check.name + '/files/skin.css');
          const response = await page.request.get(url.href);
          assert.deepEqual(await response.body(), await readFile(resolve(repo, 'web/static/skins', check.name, 'skin.css')));
          const art = await welcome.evaluate(el => {
            const style = getComputedStyle(el, '::before');
            return { mask: style.maskImage, hit: style.pointerEvents, animation: style.animationName,
              width: document.querySelector('.rail .brand').getBoundingClientRect().width };
          });
          assert.match(art.mask, check.name === 'ink-pulse' ? /ink-splatter-atlas/ : /linear-gradient/);
          assert.equal(art.hit, 'none');
          assert.equal(art.animation, 'none');
          assert.equal(art.width, vp.width === 390 ? 40 : 44);
          await welcome.screenshot({ path: resolve(output, `welcome-${check.name}-${vp.width}.png`) });
          // Open the teleported 临时识别 WsModal to verify skin texture & corner mask overlays.
          await page.getByRole('link', { name: '临时识别', exact: true }).click();
          const tempModal = page.getByRole('dialog', { name: '临时识别' });
          await tempModal.waitFor({ state: 'visible' });
          await page.waitForFunction(() => {
            const el = document.querySelector('.ws-modal[aria-label="临时识别"]');
            return Boolean(el) && Number.parseFloat(getComputedStyle(el).opacity) >= 0.99;
          });
          const modalArt = await tempModal.evaluate((el) => {
            const self = getComputedStyle(el);
            const before = getComputedStyle(el, '::before');
            return {
              bg: self.backgroundImage,
              mask: before.maskImage,
              hit: before.pointerEvents,
            };
          });
          assert.match(modalArt.bg, check.name === 'ink-pulse' ? /panel-print-v1/ : /paper-grain/);
          assert.match(modalArt.mask, check.name === 'ink-pulse' ? /ink-splatter-atlas/ : /linear-gradient/);
          assert.equal(modalArt.hit, 'none');
          await page.screenshot({ path: resolve(output, `modal-${check.name}-${vp.width}.png`) });
          await tempModal.locator('.ws-modal__x').click();
          await tempModal.waitFor({ state: 'hidden' });
          await page.locator('.ws-content').evaluate(el => el.scrollTop = 0);
        } else {
          assert.equal(await welcome.evaluate(el => getComputedStyle(el, '::before').maskImage), 'none');
        }
        await page.screenshot({ path: resolve(output, `home-${check.name}-${vp.width}.png`) });
        await assertNoOverflow(`${check.name}-${vp.width}`);
      }
    }

    // Switch from another tab while unread, then clear the badge through SSE.
    await page.waitForFunction(() => document.querySelector('#appIconLink')?.href.startsWith('data:image/png'));
    const other = await page.context().newPage();
    try {
      await other.goto(base + '/workspace/settings#appearance');
      await other.locator('input[name="workspaceAppIconChoice"]').first().waitFor();
      assert.deepEqual(await other.locator('input[name="workspaceAppIconChoice"]').evaluateAll(
        inputs => inputs.map(input => input.value).sort()), ['orange', 'teal', 'violet', 'website']);
      // Switch in-place with the recovery tab still open. It must stay unstyled.
      for (const skin of ['ink-pulse', 'animal-island']) {
        await other.locator(`input[name="workspaceSkinChoice"][value="${skin}"]`).check();
        await other.getByRole('button', { name: '启用选中皮肤' }).click();
        await other.waitForFunction(id => document.documentElement.dataset.activeSkin === id, skin);
        assert.equal(await other.locator('#activeSkinStylesheet').count(), 1);
        assert.equal(await page.locator('#activeSkinStylesheet').count(), 0);
      }
      await other.getByRole('button', { name: '恢复默认外观', exact: true }).click();
      await other.waitForFunction(() => !document.documentElement.dataset.activeSkin);
      assert.equal(await other.locator('#activeSkinStylesheet').count(), 0);
      const original = await page.locator('#appIconLink').getAttribute('href');
      await other.locator('input[name="workspaceAppIconChoice"][value="teal"]').check();
      await page.waitForFunction(old => {
        const href = document.querySelector('#appIconLink')?.href;
        return href?.startsWith('data:image/png') && href !== old;
      }, original);
      assert.equal(await other.evaluate(async () => (await fetch('/api/v1/notifications/read', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{"all":true}',
      })).ok), true);
      await page.waitForFunction(() => document.querySelector('#appIconLink')?.href.includes('/teal/icon_32.png'));
      await page.reload();
      assert.match(await page.locator('#appIconLink').getAttribute('href'), /teal\/icon_32\.png/);
    } finally {
      await other.close();
    }

    assert.deepEqual(issues, []);
    await writeFile(resolve(output, 'result.json'), JSON.stringify({ status: 'passed', issues }, null, 2));
    console.log(JSON.stringify({ status: 'passed', output }));
  },
});
