# frozen_string_literal: true

# The few SketchUp names the bridge and the kit touch, so they run under plain Ruby. A skill whose routines need
# more passes its own stub file to bridge_harness.rb, which loads it after this one.

module Sketchup
  class AppObserver; end

  class FakePages
    def size
      3
    end
  end

  class FakeModel
    attr_accessor :title, :path, :modified
    attr_reader :operations

    def initialize
      @title = 'Sample'
      @path = '/tmp/sample.skp'
      @modified = false
      @operations = []
    end

    def modified?
      @modified
    end

    def pages
      FakePages.new
    end

    def start_operation(name, *_flags)
      @operations << [:start, name]
      true
    end

    def commit_operation
      @operations << [:commit]
      true
    end

    def abort_operation
      @operations << [:abort]
      true
    end
  end

  def self.version
    '26.1.252'
  end

  # One model for the whole run, so what a call changes is there for the next.
  def self.active_model
    @active_model ||= FakeModel.new
  end

  def self.read_default(_section, _key, default = nil)
    default
  end

  def self.write_default(_section, _key, _value)
    true
  end

  def self.add_observer(_observer)
    true
  end
end

module UI
  class FakeMenu
    def self.items
      @items ||= {}
    end

    def add_submenu(_name)
      self
    end

    def add_item(name, &block)
      FakeMenu.items[name] = block
      1
    end
  end

  def self.start_timer(_seconds, _repeat, &block)
    @tick = block
    1
  end

  def self.stop_timer(_id)
    @tick = nil
  end

  def self.fire
    @tick.call if @tick
  end

  def self.menu(_name)
    FakeMenu.new
  end

  # What a user's click on Extensions > Automation Bridge > name runs.
  def self.click(name)
    FakeMenu.items.fetch(name).call
  end

  def self.messagebox(text)
    messages << text
    1
  end

  def self.messages
    @messages ||= []
  end
end

def file_loaded?(_path)
  false
end

def file_loaded(_path)
  true
end
