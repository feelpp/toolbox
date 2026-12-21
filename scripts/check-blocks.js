'use strict'

const assert = require('node:assert/strict')
const { createHash } = require('node:crypto')
const { readFileSync } = require('node:fs')
const { join } = require('node:path')

// Use the real playbook and attachment catalog. The test page must never
// enter navigation, Pagefind or the published site.
module.exports.register = function () {
  this.once('documentsConverted', ({ contentCatalog, playbook }) => {
    const extensions = playbook.asciidoc.extensions
    assert.equal(new Set(extensions).size, extensions.length, 'Duplicate AsciiDoc extension')

    const page = contentCatalog.getById({
      component: 'toolboxes', version: 'latest', module: 'cfd',
      family: 'page', relative: 'stokes_boundary_layer/index.adoc',
    })
    assert.ok(page, 'Missing the oscillating plate study used to resolve attachment links')
    // Exercise the real pages as well as the synthetic tabs below. An index
    // link inside a paragraph must resolve relative to the deployed page.
    for (const [module, study, folder, format, count] of [
      ['cfd', 'stokes_boundary_layer', 'stokes_boundary_layer'],
      ['cfd', 'laminar_isothermal_backward_facing_step', 'laminar_isothermal_backward_facing_step'],
      ['cfpdes', 'cahn-hilliard', 'phase'],
      ['cfd', 'lid-driven-cavity', 'lid-driven-cavity', 'section-flow-1', 16],
      ['cfd', 'cyclone', 'cyclone', 'multi-plane-1', 14],
      ['cfpdes', 'prey-predator', 'populations', 'paired-p1-1', 4],
      ['cfpdes', 'taylor-green-vortex', 'transport', 'tracer-1', 7],
      ['cfpdes', 'rotating-hill', 'rotation', 'gaussian-dg-1', 5],
      ['cfpdes', 'skew-supg', 'skew', 'surface-1', 9],
    ]) {
      const current = contentCatalog.getById({
        component: 'toolboxes', version: 'latest', module,
        family: 'page', relative: study + '/index.adoc',
      })
      assert.ok(current, 'Missing study ' + study)
      const body = current.contents.toString()
      const targets = [...body.matchAll(/href="([^"]+)" class="xref attachment study-view"/g)]
      assert.deepEqual(targets.map(m => m[1]), ['../_attachments/' + folder + '/datasets.json'], study)
      assert.doesNotMatch(body, /<iframe\b/, study)
      const attachment = relative => contentCatalog.getById({
        component: 'toolboxes', version: 'latest', module,
        family: 'attachment', relative: folder + '/' + relative,
      }).contents.toString()
      const runs = JSON.parse(attachment('datasets.json'))
      if (format) assert.equal(Object.keys(runs).length, count, study)
      for (const [name, run] of Object.entries(runs)) {
        if (format) {
          assert.equal(run.scene?.format, format, name)
          assert.match(run.scene.sha256, /^[0-9a-f]{64}$/, name)
          assert.ok(Number.isInteger(run.scene.size) && run.scene.size > 0, name)
        }
        // Check the declarations that the shared viewer receives after Antora
        // has collected the files. Download-only runs have no field controls.
        const view = run.view
        if (!run.scene) {
          assert.equal(view, undefined, name)
        } else if (study === 'laminar_isothermal_backward_facing_step') {
          assert.equal(view.field, 'pressure', name)
          assert.equal(view.streamlines.field, 'velocity', name)
          assert.ok(view.streamlines.visible && view.streamlines.x > 0 && view.streamlines.x < run.xr, name)
          assert.ok(run.mean > 0, 'Axial velocity needs an inlet mean for ' + name)
          assert.equal(view.isolines.field, 'axial', name)
          assert.equal(view.isolines.value, 0, name)
        } else if (study === 'stokes_boundary_layer') {
          assert.equal(name, 'stokes-layer')
          assert.equal(view.isolines.field, 'velocity-x')
          assert.equal(view.isolines.value, 0)
        } else if (format) {
          if (run.compare) {
            assert.ok(run.group && name !== run.compare, name)
            assert.equal(runs[run.compare]?.group, run.group, name)
          }
          for (const asset of run.profiles || []) {
            const csv = Buffer.from(attachment(asset.href))
            assert.equal(csv.length, asset.size)
            assert.equal(createHash('sha256').update(csv).digest('hex'), asset.sha256)
          }
        } else if (name === 'spinodal-3d') {
          assert.equal(view.isosurface.field, 'concentration')
          assert.equal(view.isosurface.colorBy, 'chemical-potential')
          assert.equal(view.isosurface.value, 0.5)
          assert.equal(view.isosurface.visible, true)
        } else {
          assert.equal(view.isolines.field, 'concentration', name)
          assert.equal(view.isolines.value, name === 'phase-2d' ? 0 : 0.5, name)
          assert.equal(view.isolines.visible, true, name)
        }
        const files = module === 'cfd' ? [run.archive, run.figure, run.recipe] : []
        if (run.scene) files.push(run.scene)
        assert.ok(run.scene || run.archive, 'Missing fields or run archive for ' + name)
        for (const file of files) {
          const href = 'https://girder.math.unistra.fr/api/v1/file/' + file.file_id + '/download'
          assert.ok(body.includes('href="' + href + '"'), 'Missing download for ' + name)
        }
      }
      const target = attachment('index.html').match(/content="0; url=\.\.\/\.\.\/([^"]+)#([^"]+)"/)
      assert.equal(target?.[1], study + '/index.html', study)
      assert.ok(body.includes('id="' + target[2] + '"'), 'Missing redirect anchor for ' + study)
    }

    const fixture = page.clone({ contents: false, deep: false })
    fixture.contents = readFileSync(join(__dirname, 'fixtures/study-blocks.adoc'))
    const { asciidoc } = contentCatalog.getComponentVersion(page.src.component, page.src.version)
    const doc = this.getFunctions().loadAsciiDoc(fixture, contentCatalog, asciidoc)
    const html = doc.convert()

    // Both scripts must target the containers generated on this page.
    const plot = html.match(/Plotly\.newPlot\('([^']+)', data, layout,/)
    assert.ok(plot && html.includes(`<div id="${plot[1]}"></div>`), 'Missing Plotly target')
    assert.ok(html.includes('d3.csv("velocity.csv")'))
    assert.ok(html.includes("title: 'Velocity profile'"))
    assert.ok(doc.hasAttribute('page-vtkjs'), 'Missing VTK.js page flag')
    const scene = html.match(/feelppVtkJs\.createSceneImporter\("([^"]+)",/)
    assert.ok(scene && html.includes(`<div id="${scene[1]}" style="height: 360px;`), 'Missing VTK.js target')
    assert.ok(html.includes('fileURL: "velocity.vtkjs"'))
    assert.ok(html.includes('"name":"velocity"'))
    assert.ok(html.includes('href="../_attachments/spring/helical-tube.vtkjs" class="xref attachment vtk-scene"'))

    const labels = [...html.matchAll(/<a id="([^"]+)"><\/a>(Plate|Step)/g)]
    assert.deepEqual(labels.map(match => match[2]), ['Plate', 'Step'])
    const panes = [...html.matchAll(/class="tab-pane" aria-labelledby="([^"]+)"/g)]
    assert.deepEqual(panes.map(match => match[1]), labels.map(match => match[1]))
    const links = [...html.matchAll(/href="([^"]+)" class="xref attachment study-view"/g)]
    assert.deepEqual(links.map(match => match[1]), [
      '../_attachments/stokes_boundary_layer/datasets.json',
      '../_attachments/laminar_isothermal_backward_facing_step/datasets.json',
    ])

    // Registering the whole package as well would repeat the extracted options.
    assert.equal(html.match(/class="listingblock mpirun-caseopt"/g)?.length, 1)
    assert.equal(html.match(/class="listingblock mpirun-caseconfigfileopt"/g)?.length, 1)
    assert.ok(html.includes('<pre>--case "github:{repo:toolbox,path:examples}"</pre>'))
    assert.ok(html.includes('<pre>--case.config-file flow.cfg</pre>'))
    console.log('Verified Plotly, VTK.js, tabs, study links and MPI command options')
  })
}
