/** Real Chrome + isolated FastAPI regression for N1-1 (Automation dropdown + 15-section Settings registry/filter) & N1-2 (Agent/MCP panel, Global Ask-Card via SSE, Activity modal). */
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { runBrowserScenario } from './browser_e2e_support.mjs';

const issues = [];

await runBrowserScenario({
  name: 'n1-automation-agent',
  fixture: 'n1_automation_agent_fixture.py',
  prefix: 'N1_AUTOMATION_AGENT_E2E',
  run: async ({ page, base, output, repo, python, dataRoot }) => {
    page.on('pageerror', (error) => issues.push(error.message));
    page.on('console', (message) => {
      if (message.type() === 'error') issues.push(message.text());
    });
    page.on('response', (response) => {
      if (response.status() >= 400) issues.push(`HTTP ${response.status()} ${response.url()}`);
    });

    const assertNoOverflow = async (label) => {
      const metrics = await page.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        clientWidth: document.documentElement.clientWidth,
      }));
      assert(metrics.scrollWidth <= metrics.clientWidth + 2, `${label}: horizontal overflow ${metrics.scrollWidth} > ${metrics.clientWidth}`);
    };

    // 1. N1-1: Automation rail entry ("自动化"), dropdown menu & all 5 sub-workflows.
    await page.goto(`${base}/workspace/`);
    await page.locator('.rail a[href$="/bookkeeping"]').waitFor({ state: 'visible' });
    assert((await page.locator('.rail a[href$="/bookkeeping"]').innerText()).includes('自动化'));

    await page.locator('.rail-auto-caret').click();
    const autoMenu = page.locator('.rail-auto-menu');
    await autoMenu.waitFor({ state: 'visible' });
    assert.equal(await autoMenu.locator('[role="menuitem"]').count(), 5);
    await page.screenshot({ path: resolve(output, 'n1-automation-dropdown.png'), fullPage: true });

    await autoMenu.getByRole('menuitem', { name: /自动化开票/ }).click();
    await page.waitForURL('**/workspace/bookkeeping?workflow=invoicing');
    const autoSection = page.locator('[aria-label="自动化工作区"]');
    await autoSection.getByText('绝不自动点击「发票开具」或「批量开具」').waitFor();
    await assertNoOverflow('automation-invoicing-light');
    await page.screenshot({ path: resolve(output, 'n1-automation-invoicing-light.png'), fullPage: true });

    await autoSection.locator('.auto-workflow-bar [role="tab"]', { hasText: '电税只读取数与对账' }).click();
    await page.waitForURL('**/workspace/bookkeeping?workflow=etax-readonly');
    await autoSection.getByText('本模块永久不做自动正式申报').waitFor();

    await autoSection.locator('.auto-workflow-bar [role="tab"]', { hasText: '税务测算与政策知识库' }).click();
    await page.waitForURL('**/workspace/bookkeeping?workflow=tax');
    await autoSection.getByText('外部 Agent 税务提案').waitFor();

    await autoSection.locator('.auto-workflow-bar [role="tab"]', { hasText: '可扩展自动化槽位' }).click();
    await page.waitForURL('**/workspace/bookkeeping?workflow=extensions');
    await autoSection.getByText('声明式自动化注册表').waitFor();

    await autoSection.locator('.auto-workflow-bar [role="tab"]', { hasText: '凭证生成' }).click();
    await page.waitForURL('**/workspace/bookkeeping');

    // 2. N1-1: Settings Center 15 categories + keyword filter + zero <code> / exposed <dl> / <pre>.
    await page.goto(`${base}/workspace/settings`);
    const settingsRoot = page.locator('.workspace-settings');
    await settingsRoot.waitFor({ state: 'visible' });
    assert.equal(await settingsRoot.locator('[role="tab"]').count(), 15);
    assert.equal(await settingsRoot.locator('code').count(), 0);

    const filterInput = settingsRoot.locator('input[aria-label="筛选设置分类"]');
    await filterInput.fill('MCP');
    assert.equal(await settingsRoot.locator('[role="tab"]').count(), 1);
    await settingsRoot.locator('#ws-settings-tab-agent').click();
    await filterInput.fill('');
    assert.equal(await settingsRoot.locator('[role="tab"]').count(), 15);

    // 3. N1-2: #agent panel — two-step pairing, adapter dry-run diff + apply (isolated fake HOME),
    //    preset rule + permission simulator, and paginated Activity modal.
    const agentPanel = page.locator('#ws-settings-panel-agent');
    await agentPanel.getByText('网关：运行中').waitFor();
    assert.equal(await settingsRoot.locator('code').count(), 0);

    // Two-step pairing wizard
    await agentPanel.getByRole('button', { name: '新建 Agent 配对', exact: true }).click();
    const pairModal = page.locator('.ws-modal', { hasText: '新建本机 Agent 配对' });
    await pairModal.waitFor({ state: 'visible' });
    await pairModal.getByRole('button', { name: '生成一次性配对码', exact: true }).click();
    await pairModal.locator('.agent-pair-code-value').waitFor({ state: 'visible' });
    await pairModal.getByRole('button', { name: '确认完成配对', exact: true }).click();
    await pairModal.waitFor({ state: 'hidden' });
    await agentPanel.locator('table[aria-label="已配对 Agent 列表"] tbody tr').first().waitFor({ state: 'visible' });
    await assertNoOverflow('settings-agent-paired-light');
    await page.screenshot({ path: resolve(output, 'n1-settings-agent-light.png'), fullPage: true });

    // One-click Adapter dry-run diff preview + apply (writes ONLY into isolated temp fake_home)
    const wbCard = agentPanel.locator('.agent-adapter-card', { hasText: 'WorkBuddy' });
    await wbCard.getByRole('button', { name: '预览并配置', exact: true }).click();
    const diffModal = page.locator('.ws-modal', { hasText: 'WorkBuddy 配置写入预演' });
    await diffModal.waitFor({ state: 'visible' });
    await diffModal.locator('.agent-diff-box').waitFor({ state: 'visible' });
    await diffModal.getByRole('button', { name: '确认应用变更', exact: true }).click();
    await diffModal.waitFor({ state: 'hidden' });
    await agentPanel.getByText('请重启 WorkBuddy 客户端').waitFor();

    // Exercise the generated instruction with a real stdio process, without launching the desktop client.
    const presets = agentPanel.locator('.preset-tasks');
    await presets.getByLabel('预制任务类型').selectOption('invoices');
    await presets.getByLabel('开票月份').fill('2026-12');
    await presets.getByRole('button', { name: '生成任务指令' }).click();
    await presets.getByText(/等待客户端调用/).waitFor();
    const prompt = await presets.getByLabel('任务指令').inputValue();
    assert(prompt.includes('invoicehub.preset_invoices'));
    const args = JSON.parse(prompt.match(/\{[^}]+\}/)[0]);
    assert.match(args.receipt_id, /^[0-9a-f]{32}$/);
    assert.equal(args.period, '2026-12');
    assert.equal(await presets.getByText('已收到网关摘要').count(), 0);
    // The fixture forbids OS dispatch. Keep the real clipboard untouched as well.
    await page.evaluate(() => Object.defineProperty(navigator, 'clipboard', {
      configurable: true, value: { writeText: async () => {} },
    }));
    const openClient = presets.getByRole('button', { name: '复制并打开 WorkBuddy' });
    await openClient.click();
    await presets.getByText(/当前环境已停用自动打开/).waitFor();
    assert(await openClient.isDisabled());
    assert.equal(await presets.getByText('已收到网关摘要').count(), 0);
    await page.setViewportSize({ width: 390, height: 844 });
    await assertNoOverflow('preset-launch-mobile');
    await page.setViewportSize({ width: 1440, height: 900 });
    await assertNoOverflow('preset-launch-desktop');
    await page.evaluate(() => Reflect.deleteProperty(navigator, 'clipboard'));
    const home = resolve(dataRoot, 'fake_home');
    const config = JSON.parse(await readFile(resolve(home, '.workbuddy/mcp.json'), 'utf8'));
    const entry = config.mcpServers.invoicehub;
    const launcher = resolve(repo, 'scripts/tools/invoicehub.py');
    assert.deepEqual(entry.args.slice(0, 5), [launcher, 'mcp', '--source', 'workbuddy', '--runtime-dir']);
    const input = [
      { id: 1, method: 'initialize', params: { protocolVersion: '2025-11-25', clientInfo: { name: 'qa', version: '1' }, capabilities: {} } },
      { method: 'notifications/initialized' },
      { id: 2, method: 'tools/call', params: { name: 'invoicehub.preset_invoices', arguments: args } },
    ].map(req => JSON.stringify({ jsonrpc: '2.0', ...req }) + '\n').join('');
    const stdout = execFileSync(python, [launcher, 'mcp', '--source', 'workbuddy', '--runtime-dir', entry.args[5]], {
      cwd: home, env: { ...process.env, HOME: home, USERPROFILE: home }, input, timeout: 15000, encoding: 'utf8',
    });
    assert.equal(JSON.parse(stdout.trim().split('\n').at(-1)).result.structuredContent.summary.total_amount, '1130.00');
    await presets.getByText('已收到网关摘要').waitFor({ timeout: 10000 });
    await presets.getByText('1130.00').waitFor();
    await assertNoOverflow('preset-completed');
    await page.screenshot({ path: resolve(output, 'n1-preset.png'), fullPage: true });
    await presets.getByLabel('预制任务类型').selectOption('health');
    assert.equal(await presets.getByText('已收到网关摘要').count(), 0);

    // TAX-06: "试试这样用 · 财税固定提问示例" card — 5 cards, 0 <code>, toggle & copy without mutating host clipboard.
    const taxPrompts = agentPanel.locator('.tax-prompt-examples');
    await taxPrompts.waitFor({ state: 'visible' });
    assert.equal(await taxPrompts.locator('.tax-prompt-examples__item').count(), 5);
    assert.equal(await settingsRoot.locator('code').count(), 0);
    await page.evaluate(() => {
      window.__copiedTaxPrompt = '';
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: { writeText: async (text) => { window.__copiedTaxPrompt = text; } },
      });
    });
    await taxPrompts.locator('[data-prompt-id="tax_qa_and_solution"] button').click();
    await taxPrompts.getByText(/已复制「实务问题：法规 \+ 12366 问答双路检索」提问模板/).waitFor();
    const copiedGuided = await page.evaluate(() => window.__copiedTaxPrompt);
    assert(copiedGuided.includes('search_tax_kb') && copiedGuided.includes('get_tax_policy_full'));
    await taxPrompts.getByRole('button', { name: '简洁问法', exact: true }).click();
    await taxPrompts.locator('[data-prompt-id="tax_filing_deadline_check"] button').click();
    const copiedConcise = await page.evaluate(() => window.__copiedTaxPrompt);
    assert(copiedConcise.includes('12366 办税日历'));
    await page.evaluate(() => {
      Reflect.deleteProperty(navigator, 'clipboard');
      delete window.__copiedTaxPrompt;
    });

    // Policy preset + production UI omits permission simulator & defaults pairing to redacted
    await agentPanel.getByRole('button', { name: '脱敏只读放行', exact: true }).click();
    await agentPanel.locator('table[aria-label="Agent 授权规则列表"] tbody tr').first().waitFor({ state: 'visible' });
    assert.equal(await agentPanel.getByText('权限模拟器').count(), 0);
    assert.equal(await agentPanel.getByRole('button', { name: '运行权限模拟' }).count(), 0);

    // Activity modal
    await agentPanel.getByRole('button', { name: '查看活动审计', exact: true }).click();
    const activityModal = page.locator('.ws-modal', { hasText: 'Agent 活动与审计记录' });
    await activityModal.waitFor({ state: 'visible' });
    await activityModal.getByText('invoicehub.list_invoices').waitFor();
    await page.screenshot({ path: resolve(output, 'n1-agent-activity-light.png'), fullPage: true });
    await activityModal.getByRole('button', { name: '关闭', exact: true }).click();
    await activityModal.waitFor({ state: 'hidden' });

    // 4. N1-2: Real-time SSE Global Ask-Card Modal for agent_tax_proposal -> plain-text preview -> approve -> verified saved note.
    await page.goto(base + '/workspace/tax-kb');
    await page.getByRole('tab', { name: /解读笔记/ }).click();
    await page.getByText(/暂无符合条件的全局解读笔记/).waitFor();
    const enqueueResp = await page.request.post(`${base}/__n1_fixture__/enqueue_tax_proposal`);
    assert.equal(enqueueResp.status(), 200);
    const enqueueData = await enqueueResp.json();
    assert.equal(enqueueData.ok, true);

    const askModal = page.locator('.ws-modal', { hasText: '外部 Agent 税务提案审批' });
    await askModal.waitFor({ state: 'visible', timeout: 8000 });
    await askModal.getByText('E2E 外部 Agent 合成税务解读').waitFor();
    assert.equal(await askModal.locator('script').count(), 0);
    assert.equal(await page.evaluate(() => window.__xss), undefined);
    await page.screenshot({ path: resolve(output, 'n1-agent-ask-modal-light.png'), fullPage: true });

    await askModal.getByRole('button', { name: '批准并保存', exact: true }).click();
    await askModal.waitFor({ state: 'hidden', timeout: 8000 });

    await page.getByText('E2E 外部 Agent 合成税务解读', { exact: true }).first().waitFor();
    // Verify committed note is immediately readable via REST API.
    const notesResp = await page.request.get(`${base}/api/v1/tax-kb/notes`);
    const notesData = await notesResp.json();
    assert(notesData.items.some((n) => n.note_id === 'n1-e2e-agent-note'), 'Approved tax proposal note must be persisted');

    // 5. Visual / Responsive / Dark / ?no_skin=1 Matrix.
    const darkResp = await page.request.post(`${base}/api/v1/skins/website-dark/enable`);
    assert.equal(darkResp.status(), 200);
    await page.goto(`${base}/workspace/settings#agent`);
    await page.locator('#ws-settings-panel-agent').waitFor({ state: 'visible' });
    await assertNoOverflow('settings-agent-dark');
    await page.screenshot({ path: resolve(output, 'n1-settings-agent-dark.png'), fullPage: true });

    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${base}/workspace/settings#agent`);
    await page.locator('#ws-settings-panel-agent').waitFor({ state: 'visible' });
    await assertNoOverflow('settings-agent-mobile-390');
    await page.screenshot({ path: resolve(output, 'n1-settings-agent-mobile.png'), fullPage: true });

    await page.goto(`${base}/workspace/bookkeeping?workflow=invoicing&no_skin=1`);
    await page.locator('[aria-label="自动化开票工作台"]').waitFor({ state: 'visible' });
    await assertNoOverflow('automation-invoicing-noskin-390');

    await page.setViewportSize({ width: 1280, height: 800 });
    assert.deepEqual(issues, [], `Unexpected browser errors: ${issues.join('; ')}`);

    await writeFile(
      resolve(output, 'report.json'),
      JSON.stringify({ ok: true, consoleErrors: issues, verifiedNoteId: 'n1-e2e-agent-note' }, null, 2),
    );
  },
});
