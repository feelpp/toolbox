'use strict'

// Register once for both Antora's header scan and the full page conversion.
const remote = require('@feelpp/asciidoctor-extensions/src/remote-include-processor')

module.exports = function () {
  remote.register(this)
}
