import { test, expect, type Page } from '@playwright/test';
import { fixtureResponses, reviewFixture } from './fixtures/review-r409';
async function setup(page: Page, mode = 'success') {
    const f = reviewFixture(), data = fixtureResponses();
    let state = 'NEW', version = 1;
    const writes: unknown[] = [];
    let release!: () => void;
    const pending = new Promise<void>(r => release = r);
    await page.addInitScript(() => localStorage.setItem('aicf.lang', 'en'));
    await page.route('**/api/**', async (route) => {
        const p = new URL(route.request().url()).pathname;
        if (route.request().method() === 'POST') {
            const body = route.request().postDataJSON();
            writes.push(body);
            if (mode === 'delayed')
                await pending;
            if (mode === 'error')
                return route.fulfill({ status: 409, json: { detail: { code: 'RENDER_UNAVAILABLE', message: 'FIXTURE unavailable' } } });
            state = body.decision === 'CLEARED' ? 'NEW' : body.decision;
            version++;
            return route.fulfill({ json: { item: { ...f.item, review_state: state, item_version: version } } });
        }
        if (p.endsWith('/review/inbox')) {
            const value = data[p] as {
                runs: Array<{
                    items: unknown[];
                }>;
            };
            return route.fulfill({ json: { runs: value.runs.map(r => ({ ...r, items: [{ ...f.item, review_state: state, item_version: version }] })) } });
        }
        if (p === f.path + '/edit')
            return route.fulfill({ json: { ...f.edit, item_version: version } });
        if (p === f.path + '/approval-render')
            return route.fulfill({ json: { approval_render: f.item.approval_render, item_version: version } });
        if (p in data)
            return route.fulfill({ json: data[p] });
        return route.fulfill({ status: 404 });
    });
    await page.goto('/a/gaming/review?run=fixture-run&clip=' + f.item.id);
    await expect(page.getByLabel('First word', { exact: true })).toBeVisible();
    return { writes, release };
}
async function open(page: Page) { const reject = page.getByRole('button', { name: 'Reject clip', exact: true }); await reject.focus(); await page.keyboard.press('Enter'); await expect(page.getByLabel('Rejection reason', { exact: true })).toBeFocused(); return reject; }
for (const width of [1280, 390])
    test('FIXTURE cancel rejection returns keyboard focus at ' + width, async ({ page }) => {
        await page.setViewportSize({ width, height: 900 });
        const a = await setup(page);
        const decisions = page.getByRole('group', { name: 'Review', exact: true });
        await expect(decisions).toMatchAriaSnapshot(`
            - group "Review":
              - button "Reject clip"
              - button "Approve master" [disabled]
        `);
        const reject = await open(page);
        const form = page.getByRole('form', { name: 'Reject clip', exact: true });
        await expect(form).toMatchAriaSnapshot(`
            - form "Reject clip":
              - combobox "Rejection reason"
              - textbox "Note (up to 500 characters)"
              - button "Confirm rejection"
              - button "Cancel"
        `);
        await expect(reject).toHaveAttribute('aria-expanded', 'true');
        const formId = await form.evaluate(node => node.id);
        expect(formId).toBeTruthy();
        await expect(reject).toHaveAttribute('aria-controls', formId);
        await page.getByRole('button', { name: 'Cancel', exact: true }).focus();
        await page.keyboard.press('Enter');
        await expect(form).toBeHidden();
        await expect(reject).toHaveAttribute('aria-expanded', 'false');
        await expect(reject).toBeFocused();
        expect(a.writes).toEqual([]);
    });
test('FIXTURE successful reject and undo keep keyboard focus in decision controls', async ({ page }) => {
    const a = await setup(page);
    const reject = await open(page);
    const reason = page.getByLabel('Rejection reason', { exact: true });
    const note = page.locator('.review-reject textarea');
    await reason.selectOption('OTHER');
    await note.fill('Only for the first decision');
    await page.getByRole('button', { name: 'Confirm rejection', exact: true }).focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('.review-message')).toContainText('Clip rejected');
    await expect(reject).toBeFocused();
    const undo = page.getByRole('button', { name: 'Clear decision', exact: true });
    await undo.focus();
    await page.keyboard.press('Enter');
    await expect(undo).toBeHidden();
    await expect(reject).toBeFocused();
    expect(a.writes).toHaveLength(2);
    await expect(page.locator('.review-message[role=status]')).toHaveCount(1);
    await open(page);
    await expect(reason).toHaveValue('NOT_INTERESTING');
    await expect(note).toHaveValue('');
    expect(a.writes).toHaveLength(2);
});
test('FIXTURE keep a pending rejection through filter attempts until explicit cancel', async ({ page }) => {
    const a = await setup(page);
    await open(page);
    const note = page.locator('.review-reject textarea');
    await note.fill('Unsaved note');
    const filter = page.locator('.review-filters button').nth(2);
    await filter.press('Enter');
    await expect(filter).toHaveAttribute('aria-pressed', 'false');
    await expect(note).toHaveValue('Unsaved note');
    await expect(page.getByRole('status').filter({ hasText: /reject/i })).toBeVisible();
    await page.getByRole('button', { name: 'Cancel', exact: true }).press('Enter');
    await open(page);
    await expect(note).toHaveValue('');
    await page.getByRole('button', { name: 'Cancel', exact: true }).press('Enter');
    await filter.press('Enter');
    await expect(filter).toHaveAttribute('aria-pressed', 'true');
    expect(a.writes).toEqual([]);
});
test('FIXTURE failed rejection keeps form and error focus', async ({ page }) => { const a = await setup(page, 'error'); await open(page); await page.getByRole('button', { name: 'Confirm rejection', exact: true }).click(); await expect(page.locator('.review-alert--error')).toBeFocused(); await expect(page.getByRole('form', { name: 'Reject clip', exact: true })).toBeVisible(); expect(a.writes).toHaveLength(1); });
test('FIXTURE delayed rejection does not steal focus or clear editor search', async ({ page }) => {
    const a = await setup(page, 'delayed');
    await open(page);
    await page.getByRole('button', { name: 'Confirm rejection', exact: true }).click();
    await expect.poll(() => a.writes.length).toBe(1);
    const search = page.getByLabel('Find a word', { exact: true });
    await search.fill('fixture-word-2');
    await search.focus();
    a.release();
    await expect(page.locator('.review-message')).toContainText('Clip rejected');
    await expect(search).toBeFocused();
    await expect(search).toHaveValue('fixture-word-2');
    expect(a.writes).toHaveLength(1);
});
