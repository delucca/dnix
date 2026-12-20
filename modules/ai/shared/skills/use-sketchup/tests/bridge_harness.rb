# frozen_string_literal: true

# Loads the real bridge over the stubs and fires its timer until the stop file appears.
# usage: ruby -I tests/stubs tests/bridge_harness.rb <main.rb> <stop file> [stub file ...]
# Each extra stub file loads after tests/stubs/sketchup.rb and before the bridge.

require 'sketchup'

main, stop, *stubs = ARGV
stubs.each { |path| load File.expand_path(path) }
load main
deadline = Time.now + 120
until File.exist?(stop) || Time.now > deadline
  UI.fire
  sleep 0.01
end
SUBridge.stop
