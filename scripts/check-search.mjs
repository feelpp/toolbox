import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { gunzipSync } from 'node:zlib'
import { checkNotebooks } from './check-notebooks.mjs'

const site = process.argv[2] || 'public'
const mount = new URL('https://feelpp.github.io/toolbox/')
const index = join(site, 'pagefind')
const { languages } = JSON.parse(readFileSync(join(index, 'pagefind-entry.json'), 'utf8'))
const english = languages.en
assert(english?.page_count > 0, 'No searchable pages in the English index')

for (const name of ['pagefind.js', 'pagefind-worker.js', `pagefind.${english.hash}.pf_meta`, `wasm.${english.wasm}.pagefind`]) {
  assert(statSync(join(index, name)).size > 0, `Empty Pagefind asset: ${name}`)
}
for (const [dir, suffix] of [['index', '.pf_index'], ['filter', '.pf_filter']]) {
  assert(readdirSync(join(index, dir)).some(name => name.endsWith(suffix)), `Missing Pagefind ${dir} files`)
}
for (const name of ['search-index.json', '_/js/vendor/lunr.js', '_/js/vendor/docsearch.js', '_/css/vendor/docsearch.css']) {
  assert(!existsSync(join(site, name)), `Unexpected search asset: ${name}`)
}

// Antora's sitemaps contain public URLs. Pagefind stores paths relative to the site root.
const expected = new Set()
for (const component of ['toolboxes', 'contribute']) {
  const sitemap = readFileSync(join(site, `sitemap-${component}.xml`), 'utf8')
  for (const [, url] of sitemap.matchAll(/<loc>([^<]+)<\/loc>/g)) expected.add(url)
}

const pages = new Map()
const stablePublished = existsSync(join(site, 'toolboxes/0.112/index.html'))
const fragments = readdirSync(join(index, 'fragment')).filter(name => name.endsWith('.pf_fragment'))
assert.equal(fragments.length, english.page_count, 'Incomplete Pagefind page fragments')
for (const name of fragments) {
  const data = gunzipSync(readFileSync(join(index, 'fragment', name))).toString()
  const prefix = 'pagefind_dcd'
  assert(data.startsWith(prefix), `Invalid Pagefind fragment: ${name}`)
  const page = JSON.parse(data.slice(prefix.length))
  const { url, meta, filters, anchors, content } = page
  assert.match(url, /^\/(toolboxes|contribute)\//, `Unexpected component or project prefix: ${url}`)
  const target = new URL(url.slice(1), mount)
  assert(expected.delete(target.href), `Unexpected or duplicate result: ${url}`)
  assert(meta.title && content.trim(), `Empty search result: ${url}`)
  assert.deepEqual(filters.component, [url.split('/')[1]], `Wrong manual filter: ${url}`)
  const versioned = url.startsWith('/toolboxes/')
  const preferred = stablePublished ? '0.112' : 'latest'
  const current = !versioned || url.split('/')[2] === preferred
  assert.deepEqual(filters.release, [current ? 'current' : 'archive'], `Wrong edition filter: ${url}`)
  if (versioned) {
    assert.deepEqual(filters.version, [url.split('/')[2]], `Wrong version filter: ${url}`)
  }

  const html = readFileSync(join(site, url), 'utf8')
  assert.equal(html.match(/id="search-query"/g)?.length, 1, `Expected one search field: ${url}`)
  assert.match(html, /data-search="pagefind"/, `Pagefind is disabled: ${url}`)
  const root = html.match(/data-site-root-path="([^"]+)"/)?.[1]
  assert.equal(new URL(root + '/pagefind/', target).href, mount.href + 'pagefind/', `Wrong index URL: ${url}`)
  for (const { id, element } of anchors) {
    if (id && /^h[1-6]$/.test(element)) assert(html.includes(`id="${id}"`), `Missing section: ${url}#${id}`)
  }
  pages.set(url, page)
}
assert.deepEqual([...expected], [], 'Pages missing from search')

// Check the repeated citation and the links back to both passages.
const article = '/toolboxes/latest/cfpdes/cahn-hilliard/index.html'
const works = '/toolboxes/latest/cited-by.html'
for (const url of [article, works]) {
  const { content } = pages.get(url)
  assert.match(content, /Acta Metallurgica/)
  assert.doesNotMatch(content, /↩|Return to citation|Occurrence 1/)
}
const html = readFileSync(join(site, article), 'utf8')
const bibliography = readFileSync(join(site, works), 'utf8')
assert.deepEqual([...html.matchAll(/class="citation"[^>]*>\[(\d+)\]/g)].map(m => m[1]), ['1', '2', '3', '1'])
for (const id of ['cahnHilliard1958-1', 'dolfinxCahnHilliard-1', 'cahn1961-1', 'cahnHilliard1958-2']) {
  assert(html.includes(`href="#cite-${id}"`), `Missing return link for ${id}`)
  assert(bibliography.includes(`cfpdes/cahn-hilliard/index.html#cite-${id}"`), `Missing occurrence for ${id}`)
}
assert(!readdirSync(site, { recursive: true }).some(name => /(^|[/\\])references\.(csl|lock)\.json$/.test(name)),
  'The bibliography and key registry must stay out of public assets')

// A work can occur several times on one page and in different modules.
function checkStudy (path, expectedKeys, module = 'cfd') {
  const relative = module + '/' + path + '.html'
  const url = '/toolboxes/latest/' + relative
  assert(pages.has(url), 'Missing study in Pagefind: ' + url)
  const studyHtml = readFileSync(join(site, url), 'utf8')
  const calls = [...studyHtml.matchAll(/id="cite-([\w-]+)-(\d+)"/g)]
  assert.deepEqual(calls.map(match => match[1]).sort(), [...expectedKeys].sort(), url)
  for (const [, key, occurrence] of calls) {
    const id = 'cite-' + key + '-' + occurrence
    assert(studyHtml.includes('id="ref-' + key + '"'), 'Missing work on ' + url + ': ' + key)
    assert(studyHtml.includes('href="#' + id + '"'), 'Missing return link for ' + id)
    assert(bibliography.includes(relative + '#' + id + '"'), 'Missing index link for ' + id)
  }
  return studyHtml
}

for (const [module, study, key, index, extra = []] of [
  ['electric', 'quarterturn', 'yangSteadyCurrents', 'electric-quarter-turn'],
  ['heat', 'thermo2d', 'ernVohralik2010', 'heat-thermo2d'],
  ['heatfluid', 'naturalconvection', 'deVahlDavis1983', 'heatfluid-cavity', ['molinaHerrera2026']]
]) {
  checkStudy(study + '/index', [key, ...extra], module)
  checkStudy('theory', [key], module)
  const manual = checkStudy('manual', [key], module)
  assert(manual.includes('study-view') && manual.includes('_attachments/' + study + '/' + index + '.json'),
    'Missing study viewer on ' + module + '/manual')
}
const thermalTheses = ['daversinThesis2016', 'hildThesis2020']
checkStudy('theory', [...thermalTheses, 'daversin2013', 'daversin2016'], 'thermoelectric')
const jouleManual = checkStudy('manual', [...thermalTheses, 'bertoluzza2023'], 'thermoelectric')
checkStudy('toolbox', [...thermalTheses, 'bertoluzza2023'], 'thermoelectric')
assert(jouleManual.includes('study-view') && jouleManual.includes('_attachments/joule-heating/thermoelectric-test.json'),
  'Missing Joule heating viewer in the manual')
checkStudy('joule-heating/index', ['daversinThesis2016'], 'thermoelectric')
checkStudy('quarterturn/index', thermalTheses, 'thermoelectric')
checkStudy('electromagnet/index', [...thermalTheses, 'daversin2016', 'bertoluzza2023'], 'thermoelectric')
checkStudy('electromagnets/index', ['daversin2016'], 'electric')
checkStudy('channel_flow_with_viscous_heating/index', ['nafemsR0123'], 'heatfluid')
checkStudy('TurekHron/index', [
  'barrenechea2024', 'caccia2021', 'hughes1989', 'turekHron2006', 'turekHron2006'
], 'heatfluid')
checkStudy('2Dbuilding_NS/index', ['khatamifar2017', 'khatamifar2021', 'vanSchijndel2012'], 'heatfluid')
checkStudy('cabin/index', ['you2018', 'dehne2024'], 'heatfluid')
checkStudy('ISO_10211_2007/index', ['iso10211_2007', 'iso10211_2017'], 'heat')
checkStudy('2Dbuilding/index', ['vanSchijndel2012'], 'heat')
// Check the published loader relative to a nested page under the Pages prefix.
const building = checkStudy('3Dbuilding/index', ['iso6946_2017', 'iso10211_2017'], 'heat')
const mathLoaders = [...building.matchAll(/<script [^>]*src=["']([^"']*\/MathJax\.js[^"']*)["']/g)]
assert.equal(mathLoaders.length, 1, 'Expected one math loader on the building study')
const mathUrl = new URL(mathLoaders[0][1], new URL('toolboxes/latest/heat/3Dbuilding/index.html', mount))
assert(mathUrl.href.startsWith(mount.href), 'Math must load from the published site')
assert(statSync(join(site, mathUrl.pathname.slice(mount.pathname.length))).size > 0)
checkStudy('cell/index', ['dokos2017Diffusion', 'grebenkov2018Reaction'], 'heat')
checkStudy('stent/index', ['dokos2017Diffusion', 'stent2010Transport'], 'heat')
checkStudy('opus/index', ['prudhommeOpus2014', 'alves2011', 'varma2025', 'hughes1989'], 'heat')
checkStudy('busbar/index', ['yangSteadyCurrents'], 'electric')
checkStudy('convergence-square/index', ['dokkenConvergence'], 'electric')

checkStudy('motor/index', ['lotfiMotor2019', 'lotfiCoupling2021', 'fiala2025'], 'heat')
checkStudy('stokes_boundary_layer/index', ['nafemsR0123', 'yue2005', 'liu2008', 'riccardi2011'])
checkStudy('oscillating_cylinder/index', ['nafemsR0123'])
checkStudy('backwardstep/index', ['armaly1983', 'elman2009', 'barkley2002', 'erturk2008', 'deStefano1998'])
checkStudy('backwardstep/elman', ['elman2009'])
checkStudy('TurekHron/index', ['turekHron2006', 'caccia2021', 'zhang2026'])
checkStudy('TurekHron/cfd1', ['turekHron2006', 'caccia2021'])
checkStudy('TurekHron/cfd2', ['turekHron2006', 'caccia2021', 'zhang2026'])
checkStudy('TurekHron/cfd3', ['turekHron2006', 'caccia2021', 'zhang2026'])
checkStudy('laminar_isothermal_backward_facing_step/index', [
  'armaly1983', 'armaly1983', 'armaly1983', 'denham1974', 'armaly1983', 'nafemsR0123'
])
checkStudy('lid-driven-cavity/index', [
  'ghia1982', 'erturk2005', 'li2025', 'ghia1982', 'bruneau2006', 'sengupta2025', 'haferssas2018'
])

// The topic menus must offer the same paths in the same order as the cards.
for (const [module, count] of Object.entries({ electric: 8, heat: 14, thermoelectric: 8, heatfluid: 9 })) {
  const dir = '/toolboxes/latest/' + module + '/'
  const gallery = readFileSync(join(site, dir, 'index.html'), 'utf8')
  const cards = [...gallery.matchAll(/<a class="page-card [^"]*" href="([^"]+)"/g)].map(m => m[1])
  const topics = new Map()
  for (const section of gallery.split('<h2 class="topic-heading discrete">').slice(1)) {
    const heading = section.split('</h2>')[0]
    for (const [, href] of section.matchAll(/<a class="page-card [^"]*" href="([^"]+)"/g)) {
      topics.set(href, heading)
    }
  }
  const menu = [...gallery.matchAll(/<a class="nav-link" href="([^"]+)"/g)].map(m => m[1])
    .filter(href => !href.startsWith('../') && href !== 'index.html')
  assert.equal(cards.length, count, 'Missing cards in ' + dir)
  assert.equal(new Set(cards).size, count, 'Repeated cards in ' + dir)
  assert.deepEqual(menu, cards, 'Menu and cards disagree in ' + dir)
  for (const href of cards) {
    const url = dir + href
    assert(pages.has(url), 'Missing card in Pagefind: ' + url)
    const page = readFileSync(join(site, url), 'utf8')
    const trail = page.match(/<nav class="breadcrumbs"[^>]*>([\s\S]*?)<\/nav>/)?.[1] || ''
    const article = page.match(/<article class="doc"[^>]*>([\s\S]*?)<\/article>/)?.[1] || ''
    const target = new URL(url.slice(1), mount)
    const home = new URL(dir.slice(1) + 'index.html', mount)
    const returns = markup => [...markup.matchAll(/<a [^>]*href="([^"]+)"/g)]
      .filter(([, link]) => new URL(link, target).href === home.href)
    assert.equal(returns(trail).length, 1, 'Expected one gallery breadcrumb on ' + url)
    assert(trail.includes('<li>' + topics.get(href) + '</li>'), 'Wrong topic in breadcrumb on ' + url)
    assert(returns(article).length > 0, 'Missing gallery link in ' + url)
  }
}

// Check body text that a search limited to navigation titles would miss.
// Check the deployed links as well as the source declarations.
const studyTopics = {
  'electric/convergence-square': 'Convergence test',
  'electric/busbar': 'Current in conductors',
  'electric/electromagnets': 'Current in conductors',
  'thermoelectric/quarterturn': 'Water-cooled conductors',
  'thermoelectric/electromagnet': 'Water-cooled conductors',
  'heat/2Dbuilding': 'Heat loss and insulation',
  'heat/3Dbuilding': 'Heat loss and insulation',
  'heat/cell': 'Diffusion',
  'heat/stent': 'Diffusion',
  'heat/opus': 'Cooling and radiation',
  'heat/ISO_10211_2007': 'Heat loss and insulation',
  'heatfluid/TurekHron': 'Heat transfer in channels',
  'heatfluid/2Dbuilding_NS': 'Indoor flows',
  'heatfluid/cabin': 'Indoor flows',
}
const histories = new Set(['heat/motor', 'heat/thermo2d', 'heat/2Dbuilding', 'heat/cell', 'heat/stent', 'heat/opus',
  'heatfluid/TurekHron', 'heatfluid/2Dbuilding_NS', 'heatfluid/cabin'])
for (const path of [
  ...Object.keys(studyTopics),
  'csm/cantilever',
  'csm/NAFEMS-le10',
  'csm/pendulum2D',
  'csm/pendulum3D',
  'electric/quarterturn',
  'heat/thermo2d',
  'heat/motor',
  'thermoelectric/joule-heating',
  'heatfluid/naturalconvection',
]) {
  const [module, slug] = path.split('/')
  const gallery = readFileSync(join(site, 'toolboxes/latest', module, 'index.html'), 'utf8')
  const cards = [...gallery.matchAll(/<a class="page-card [^"]*" href="([^"]+)"/g)]
  assert.equal(cards.filter(m => m[1] === slug + '/index.html').length, 1, 'Missing or duplicate card: ' + path)
  const url = '/toolboxes/latest/' + path + '/index.html'
  assert(pages.has(url), 'Missing field study in Pagefind: ' + path)
  const html = readFileSync(join(site, url), 'utf8')
  const trail = html.match(/<nav class="breadcrumbs"[^>]*>([\s\S]*?)<\/nav>/)?.[1]
  const topic = trail?.match(/href="\.\.\/index\.html">[^<]+<\/a><\/li>\s*<li>([^<]+)<\/li>/)
  assert.equal(topic?.[1], studyTopics[path] ?? 'Field studies', path)
  const links = [...html.matchAll(/href="([^"]+)" class="xref attachment study-view"/g)]
  const pairedLinks = ['csm/cantilever', 'thermoelectric/quarterturn'].includes(path)
  assert.equal(links.length, pairedLinks ? 2 : 1, path)
  for (const [, href] of links) {
    const index = new URL(href, new URL(url.slice(1), mount))
    const local = index.pathname.slice(mount.pathname.length)
    const runs = JSON.parse(readFileSync(join(site, local), 'utf8'))
    assert(Object.keys(runs).length > 0, 'Empty study index: ' + href)
    for (const [key, run] of Object.entries(runs)) {
      // These two selectors expose a fixed field surface inside a study index with histories.
      const fixed = (path === 'heat/opus' && key === 'opus-test1g') ||
        (path === 'heatfluid/cabin' && key === 'cabin-3d-taylor-surface')
      const format = histories.has(path) && !fixed ? 'paired-p1-1' : 'surface-1'
      assert.equal(run.scene.format, format, href + ' / ' + key)
    }
  }
}

const study = pages.get('/toolboxes/latest/cfpdes/skew-supg/index.html')
assert.match(study.content, /skew-shock-fine/)
assert(study.anchors.some(anchor => anchor.id === 'run'), 'Missing section for the run commands')
assert.match(pages.get('/contribute/case-generator.html').content, /feelpp_case_generator/)
checkNotebooks(site)

const edition = '/toolboxes/0.112/'
const hasEdition = pages.has(edition + 'index.html')
if (process.env.FEELPP_REQUIRE_EDITION === '0.112') assert(hasEdition, 'Missing the published 0.112 edition')
if (hasEdition) {
  // Explicit component resource IDs must resolve inside the selected edition.
  for (const url of pages.keys()) {
    if (!url.startsWith(edition)) continue
    const html = readFileSync(join(site, url), 'utf8')
    for (const block of html.matchAll(/<(?:article|nav class="nav-menu")[^>]*>([\s\S]*?)<\/(?:article|nav)>/g)) {
      for (const [, href] of block[1].matchAll(/<a [^>]*href="([^"]+)"/g)) {
        const path = new URL(href, new URL(url.slice(1), mount)).pathname
        assert(!(!href.startsWith('http') && path.includes('/toolboxes/latest/')), `Cross-edition link on ${url}: ${href}`)
      }
    }
  }
  const stableArticle = edition + 'cfpdes/cahn-hilliard/index.html'
  const currentArticle = stableArticle.replace('/0.112/', '/latest/')
  assert(pages.has(stableArticle) && pages.has(currentArticle))
  const stableWorks = readFileSync(join(site, edition, 'cited-by.html'), 'utf8')
  assert(stableWorks.includes('cfpdes/cahn-hilliard/index.html#cite-cahnHilliard1958-2'))
  assert(!stableWorks.includes('/latest/cfpdes/cahn-hilliard/index.html#cite-'))
  assert.deepEqual(JSON.parse(pages.get(stableArticle).meta.alternates),
    [{ version: 'latest', url: currentArticle }])
  const stableHtml = readFileSync(join(site, stableArticle), 'utf8')
  assert(stableHtml.includes('href="../index.html"'), 'Missing frozen gallery link')
  assert.match(stableHtml, /href="[^"]*latest\/cfpdes\/cahn-hilliard\/index.html"/)
  // The released edition is the canonical version and the default route.
  assert(stableHtml.includes(`href="${new URL(stableArticle.slice(1), mount).href}"`))
  assert(readFileSync(join(site, "index.html"), "utf8").includes("toolboxes/0.112/index.html"))
  const illustrations = JSON.parse(readFileSync(join(site, 'toolboxes/latest/_attachments/gallery/illustrations.json'), 'utf8'))
  const modules = ['cfd', 'cfpdes', 'csm', 'electric', 'fsi', 'heat', 'heatfluid', 'hdg',
    'maxwell', 'multifluid', 'thermoelectric']
  assert.deepEqual(Object.keys(illustrations).sort(), [...modules].sort(), 'Gallery provenance is incomplete')
  for (const version of ['0.112', 'latest']) {
    const landing = readFileSync(join(site, 'toolboxes', version, 'index.html'), 'utf8')
    assert.match(landing, /class="version-menu-toggle"/)
    const cards = [...landing.matchAll(/<a class="page-card [^"]*" href="([^"]+)"[^>]*>([\s\S]*?)<\/a>/g)]
    assert.deepEqual(cards.map(card => card[1]).sort(), ['core.html', ...modules.map(module => `${module}/index.html`)].sort(),
      `Missing or duplicate ${version} catalog cards`)
    const hashes = new Set()
    for (const module of modules) {
      const card = cards.find(card => card[1] === `${module}/index.html`)
      const relative = `${version === 'latest' ? '' : '../latest/'}_images/gallery/${module}.png`
      assert(card[2].includes(`src="${relative}"`), `Wrong ${version} illustration on ${module}`)
      const bytes = readFileSync(join(site, 'toolboxes', version, relative))
      assert(bytes.length > 0, `Empty ${version} illustration on ${module}`)
      const hash = createHash('sha256').update(bytes).digest('hex')
      const record = illustrations[module]
      const expected = record.provenance?.images.find(image => image.file === 'gallery.png')?.sha256 || record.sha256
      assert.equal(hash, expected, `Illustration provenance differs for ${module}`)
      assert(!hashes.has(hash), `Duplicate ${version} illustration for ${module}`)
      hashes.add(hash)
    }
  }
  const catalogPage = readFileSync(join(site, edition, 'fpp-studies.html'), 'utf8')
  for (const version of ['v0.112.0', 'v0.112.1']) {
    const relative = `_attachments/fpp/catalog-${version}.zip`
    assert(catalogPage.includes(`href="${relative}"`))
    assert(statSync(join(site, edition, relative)).size > 0)
  }
}
console.log(`Verified ${pages.size} Pagefind results and their section links under ${mount.pathname}`)
