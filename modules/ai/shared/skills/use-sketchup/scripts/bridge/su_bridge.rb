# frozen_string_literal: true

require 'sketchup'
require 'extensions'

module SUBridge
  unless file_loaded?(__FILE__)
    extension = SketchupExtension.new('Automation Bridge', 'su_bridge/main')
    extension.description = 'Runs Ruby sent by a local automation client on a loopback port, behind a token.'
    extension.version = '0.1.2'
    extension.creator = 'dnix'
    Sketchup.register_extension(extension, true)
    file_loaded(__FILE__)
  end
end
