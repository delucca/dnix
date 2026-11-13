# frozen_string_literal: true

# The few SketchUp names the bridge touches, so its socket loop can run under plain Ruby.

module Sketchup
  class AppObserver; end

  class FakePages
    def size
      3
    end
  end

  class FakeModel
    def title
      'Projeto'
    end

    def path
      '/tmp/projeto.skp'
    end

    def modified?
      false
    end

    def pages
      FakePages.new
    end
  end

  def self.version
    '26.1.252'
  end

  def self.active_model
    FakeModel.new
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
    def add_submenu(_name)
      self
    end

    def add_item(_name)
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

  def self.messagebox(_text)
    1
  end
end

def file_loaded?(_path)
  false
end

def file_loaded(_path)
  true
end
