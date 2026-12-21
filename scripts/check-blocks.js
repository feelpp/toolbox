'use strict'

const assert = require('node:assert/strict')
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
