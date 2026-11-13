# frozen_string_literal: true

# Loads the real bridge over the stubs and fires its timer until the stop file appears.
# usage: ruby -I tests/stubs tests/bridge_harness.rb <main.rb> <stop file>

main, stop = ARGV
load main
deadline = Time.now + 30
until File.exist?(stop) || Time.now > deadline
  UI.fire
  sleep 0.01
end
SUBridge.stop
