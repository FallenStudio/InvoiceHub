/** Real Chromium/Chrome + isolated FastAPI regression for Wave 0 W0-1 UX upgrades. */
import assert from 'node:assert/strict';
import { writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { runBrowserScenario } from './browser_e2e_support.mjs';

const issues = [];
await runBrowserScenario({
  name: 'wave0-ux',
  fixture: 'wave0_ux_fixture.py',
  prefix: 'WAVE0_UX_E2E',
  run: async ({ page, base, output }) => {
    page.on('pageerror', (error) => issues.push(error.message));
    page.on('console', (message) => {
      if (message.type() === 'error') issues.push(message.text());
    });
    page.on('response', (response) => {
      if (response.status() >= 400) issues.push(`HTTP ${response.status()} ${response.url()}`);
    });

    await page.goto(`${base}/workspace/`);
    await page.getByRole('button', { name: /UX 合成公司（/ }).waitFor();

    // 1. Notification unread badge -> mark all read -> badge disappears.
    const badge = page.locator('.ws-sidebar__head .ws-icon-badge');
    await badge.waitFor({ state: 'visible' });
    assert.equal((await badge.innerText()).trim(), '2');
    await page.locator('.ws-sidebar__head button[aria-haspopup="dialog"]').click();
    const notifMenu = page.getByRole('dialog', { name: '通知中心', exact: true });
    await notifMenu.waitFor({ state: 'visible' });
    await notifMenu.getByRole('button', { name: '全部已读', exact: true }).click();
    await badge.waitFor({ state: 'hidden' });
    await page.keyboard.press('Escape');

    // 2. Open monitored directory -> verify unified 更新 ▾ dropdown (增量更新 / 重新汇总) & preview zoom stage + backdrop.
    const expander = page.getByRole('button', { name: '展开 UX 合成公司', exact: true });
    if ((await expander.getAttribute('aria-expanded')) !== 'true') await expander.click();
    await page.getByRole('button', { name: /成本发票（当前监控目录）/ }).click();

    const dirSection = page.locator('section.directory-panel');
    await dirSection.getByRole('button', { name: '更新 ▾', exact: true }).click();
    await dirSection.getByRole('menuitem', { name: '增量更新', exact: true }).waitFor();
    await dirSection.getByRole('menuitem', { name: '重新汇总', exact: true }).waitFor();
    await page.keyboard.press('Escape');

    const pdfCheckbox = dirSection.locator('tbody tr input[type="checkbox"][aria-label*="25322000000043426002"]');
    await pdfCheckbox.waitFor();
    await pdfCheckbox.check();
    await dirSection.locator('.selection-bar').getByRole('button', { name: '预览', exact: true }).click();

    await page.locator('.source-preview-layer').waitFor({ state: 'visible' });
    await page.locator('.source-preview__backdrop').waitFor({ state: 'visible' });
    await page.locator('button.source-preview__close').waitFor({ state: 'visible' });
    const stage = page.locator('.preview-zoom');
    await stage.waitFor({ state: 'visible' });
    assert.equal(await stage.getAttribute('data-scale'), '1.00');
    await stage.getByRole('button', { name: '放大', exact: true }).click();
    assert.equal(await stage.getAttribute('data-scale'), '1.15');
    await stage.getByRole('button', { name: '重置缩放', exact: true }).click();
    assert.equal(await stage.getAttribute('data-scale'), '1.00');
    await page.screenshot({ path: resolve(output, 'preview-zoom-light.png'), fullPage: true });

    // Clicking the left translucent backdrop closes preview.
    await page.locator('.source-preview__backdrop').click({ position: { x: 40, y: 200 } });
    await page.locator('.source-preview-layer').waitFor({ state: 'hidden' });

    // 3. 300ms hover tooltip & WsInfoTip (compact circle-question SVG; hides immediately on mouseleave).
    const infoTip = dirSection.locator('.ws-info-tip').first();
    await infoTip.waitFor({ state: 'visible' });
    assert.equal(await infoTip.getAttribute('title'), null);
    const tipMetrics = await infoTip.evaluate((el) => {
      const rect = el.getBoundingClientRect();
      return { width: rect.width, height: rect.height, hasSvg: Boolean(el.querySelector('svg')) };
    });
    assert.equal(tipMetrics.hasSvg, true);
    assert(tipMetrics.width <= 22 && tipMetrics.height <= 22, `WsInfoTip stretched: ${JSON.stringify(tipMetrics)}`);
    await infoTip.hover();
    await page.waitForTimeout(400);
    const tooltip = page.locator('.ws-tooltip');
    await tooltip.waitFor({ state: 'visible' });
    await page.mouse.move(10, 10);
    await page.waitForFunction(() => {
      const el = document.querySelector('.ws-tooltip');
      return !el || getComputedStyle(el).display === 'none';
    });

    // 3b. Sidebar compare mode: compact .ws-compare chips stay well inside 34px rows with clear spacing.
    await page.getByRole('button', { name: /成本发票（当前监控目录）/ }).click({ button: 'right' });
    await page.locator('.ws-menu').getByRole('menuitem', { name: '选择以进行比较', exact: true }).click();
    const compareHint = page.locator('.ws-compare-hint');
    await compareHint.waitFor({ state: 'visible' });
    const compareMetrics = await page.evaluate(() => {
      const buttons = Array.from(document.querySelectorAll('.ws-sidebar .ws-compare')).map((el) => {
        const rect = el.getBoundingClientRect();
        return { top: rect.top, bottom: rect.bottom, height: rect.height };
      });
      const cancelRect = document.querySelector('.ws-compare-hint button.link')?.getBoundingClientRect();
      let minGap = Infinity;
      for (let i = 1; i < buttons.length; i += 1) {
        minGap = Math.min(minGap, buttons[i].top - buttons[i - 1].bottom);
      }
      return { count: buttons.length, maxHeight: Math.max(...buttons.map((b) => b.height)), minGap, cancelHeight: cancelRect?.height ?? 0 };
    });
    assert(compareMetrics.count >= 2, `Expected multiple .ws-compare chips: ${JSON.stringify(compareMetrics)}`);
    assert(compareMetrics.maxHeight <= 24, `.ws-compare chip too tall: ${JSON.stringify(compareMetrics)}`);
    assert(compareMetrics.minGap >= 8, `Adjacent .ws-compare chips too close: ${JSON.stringify(compareMetrics)}`);
    assert(compareMetrics.cancelHeight > 0 && compareMetrics.cancelHeight <= 24, `Compare hint cancel button stretched: ${JSON.stringify(compareMetrics)}`);
    await compareHint.getByRole('button', { name: '取消', exact: true }).click();
    await compareHint.waitFor({ state: 'hidden' });

    // 4. Delete workspace file -> bottom undo snackbar -> click 撤销 -> file restored + top 2s toast.
    await page.getByRole('button', { name: '工资社保', exact: true }).click();
    const fileRow = page.locator('.ws-files__table tbody tr', { hasText: '待测试文件.txt' });
    await fileRow.waitFor();
    await fileRow.getByRole('button', { name: '回收站', exact: true }).click();
    const trashModal = page.getByRole('dialog', { name: /移入系统回收站/ });
    await trashModal.waitFor();
    await trashModal.locator('input[type="checkbox"]').check();
    await trashModal.getByRole('button', { name: '确认移入系统回收站', exact: true }).click();
    await trashModal.waitFor({ state: 'hidden' });
    await fileRow.waitFor({ state: 'hidden' });

    const snackbar = page.locator('.ws-snackbar');
    await snackbar.waitFor({ state: 'visible' });
    await snackbar.getByRole('button', { name: '撤销', exact: true }).click();
    await snackbar.waitFor({ state: 'hidden' });
    await page.locator('.ws-toast').waitFor({ state: 'visible' });
    await fileRow.waitFor({ state: 'visible' });

    // 5. Light / Dark / Mobile 390px / ?no_skin=1 horizontal overflow checks.
    const assertNoOverflow = async (label) => {
      const metrics = await page.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        clientWidth: document.documentElement.clientWidth,
      }));
      assert(metrics.scrollWidth <= metrics.clientWidth + 1, `${label}: horizontal overflow ${metrics.scrollWidth} > ${metrics.clientWidth}`);
    };
    await assertNoOverflow('desktop-light');

    await page.getByRole('button', { name: '切换深色外观', exact: true }).click();
    await page.getByRole('button', { name: '切换浅色外观', exact: true }).waitFor();
    await assertNoOverflow('desktop-dark');
    await page.screenshot({ path: resolve(output, 'desktop-dark.png'), fullPage: true });

    await page.setViewportSize({ width: 390, height: 844 });
    await assertNoOverflow('mobile-dark');
    await page.screenshot({ path: resolve(output, 'mobile-dark.png'), fullPage: true });

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${base}/workspace/?no_skin=1`);
    await page.getByRole('button', { name: /UX 合成公司（/ }).waitFor();
    assert.equal(await page.locator('link[data-active-skin]').count(), 0);
    await assertNoOverflow('no-skin');

    // An absolutely positioned screen-reader label used to widen the entire
    // page even though the invoice table itself had a local scroll container.
    await page.goto(`${base}/website/`);
    await page.locator('#invoice-rows tr').first().waitFor();
    await assertNoOverflow('website-desktop');
    await page.setViewportSize({ width: 390, height: 844 });
    await assertNoOverflow('website-mobile');
    const table = page.locator('.table-scroll').first();
    assert(await table.evaluate(el => el.scrollWidth > el.clientWidth));
    await table.getByRole('columnheader', { name: '详情' }).waitFor();
    await page.screenshot({ path: resolve(output, 'website-mobile.png'), fullPage: true });

    assert.deepEqual(issues, []);
    await writeFile(resolve(output, 'result.json'), JSON.stringify({ status: 'passed', consoleErrors: issues }, null, 2));
    console.log(JSON.stringify({ status: 'passed', output }));
  },
});
