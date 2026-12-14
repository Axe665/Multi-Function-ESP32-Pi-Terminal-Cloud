// 前端冒烟：逐页打开，断言顶栏标题、关键区块、控制台无报错、无横向溢出。
// MD3 宽松密度下允许页面自然纵向滚动；1024px 桌面最小宽度单独检查一次。
// 用系统 Chrome（channel: 'chrome'），不额外下载浏览器。
//   node tests/smoke.mjs http://127.0.0.1:8001
import { chromium } from 'playwright'

const base = process.argv[2] || 'http://127.0.0.1:8001'
const pages = [
  ['#/', '总览', '待处理'],
  ['#/edges', '边与设备', '边对比'],
  ['#/compare', '对比', '跨边走势'],
  ['#/reports', 'AI 报告', '任务分布'],
  ['#/privacy', '隐私审计', '字段白名单'],
  ['#/settings', '设置', '管理员登录'],
]

let failed = 0
const browser = await chromium.launch({ channel: 'chrome', args: ['--no-sandbox'] })
const ctx = await browser.newContext({ viewport: { width: 1900, height: 1040 }, ignoreHTTPSErrors: true })

const overflow = (page) => page.evaluate(() => {
  const c = document.querySelector('.content')
  return {
    doc: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    content: c ? c.scrollWidth - c.clientWidth : 0,
  }
})

for (const [hash, title, block] of pages) {
  const page = await ctx.newPage()
  const errors = []
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  page.on('pageerror', (e) => errors.push(String(e)))
  try {
    // 页面每 20 s 轮询一次，networkidle 永远等不到，用 load + 等标题
    await page.goto(`${base}/${hash}`, { waitUntil: 'load', timeout: 30000 })
    await page.locator('.appbar-title').waitFor({ timeout: 15000 })
    await page.waitForTimeout(1500)
    const shown = (await page.locator('.appbar-title').textContent())?.trim()
    const hasBlock = await page.getByText(block, { exact: false }).first().isVisible().catch(() => false)
    const bad = []
    if (shown !== title) bad.push(`顶栏是「${shown}」，期望「${title}」`)
    if (!hasBlock) bad.push(`没有找到区块「${block}」`)
    if (errors.length) bad.push(`控制台报错：${errors[0].slice(0, 120)}`)
    const ow = await overflow(page)
    if (ow.doc > 1 || ow.content > 1) bad.push(`横向溢出 doc=${ow.doc}px content=${ow.content}px`)
    if (hash === '#/settings') {
      const warn = await page.locator('.auth-warn').isVisible().catch(() => false)
      if (warn) bad.push('设置页不应显示未设口令提示条')
    }
    if (hash === '#/') {
      // 主题切换：点了必须真的换，否则说明按钮没接上
      const before = await page.evaluate(() => document.documentElement.dataset.theme)
      await page.locator('.theme-toggle').click()
      await page.waitForTimeout(300)
      const after = await page.evaluate(() => document.documentElement.dataset.theme)
      if (after === before) bad.push('主题切换没生效')
      await page.locator('.theme-toggle').click()
      await page.waitForTimeout(200)
    }
    if (bad.length) {
      failed++
      console.log(`  [FAIL] ${hash}  ${bad.join('；')}`)
    } else {
      console.log(`  [OK]   ${hash}  ${title} / ${block}`)
    }
  } catch (e) {
    failed++
    console.log(`  [FAIL] ${hash}  ${String(e).slice(0, 140)}`)
  } finally {
    await page.close()
  }
}

// 1024px 是最小支持的桌面宽度：只查横向溢出，不要求纵向一屏
const narrow = await browser.newContext({ viewport: { width: 1024, height: 768 }, ignoreHTTPSErrors: true })
for (const [hash, title] of pages) {
  const page = await narrow.newPage()
  try {
    await page.goto(`${base}/${hash}`, { waitUntil: 'load', timeout: 30000 })
    await page.locator('.appbar-title').waitFor({ timeout: 15000 })
    await page.waitForTimeout(1000)
    const ow = await overflow(page)
    if (ow.doc > 1 || ow.content > 1) {
      failed++
      console.log(`  [FAIL] ${hash} @1024 横向溢出 doc=${ow.doc}px content=${ow.content}px`)
    } else {
      console.log(`  [OK]   ${hash} @1024 无横向溢出`)
    }
  } catch (e) {
    failed++
    console.log(`  [FAIL] ${hash} @1024  ${String(e).slice(0, 140)}`)
  } finally {
    await page.close()
  }
}
await narrow.close()

await browser.close()
console.log(failed ? `\nSMOKE: ${failed} 页失败` : '\nSMOKE: 全部通过')
process.exit(failed ? 1 : 0)
