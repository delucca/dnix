# frozen_string_literal: true

module SUBridge
  # Helpers the routines share. Each routine loads this file, so an edit takes effect on the next call.
  module Kit
    MM_PER_INCH = 25.4

    module_function

    def inches(millimetres)
      millimetres.to_f / MM_PER_INCH
    end

    def millimetres(length)
      (length.to_f * MM_PER_INCH).round(1)
    end

    def point_mm(point)
      point.to_a.map { |value| millimetres(value) }
    end

    def box_mm(box)
      return nil if box.empty?

      { min: point_mm(box.min), max: point_mm(box.max) }
    end

    def point3d(values_mm)
      Geom::Point3d.new(*values_mm.map { |value| inches(value) })
    end

    def frame(values_mm)
      x, y, width, height = values_mm.map { |value| inches(value) }
      Geom::Bounds2d.new(x, y, width, height)
    end

    def frame_mm(bounds)
      corner = bounds.upper_left
      [corner.x, corner.y, bounds.width, bounds.height].map { |value| millimetres(value) }
    end

    def fetch(args, key)
      value = args[key]
      raise ArgumentError, "missing argument #{key.inspect}" if value.nil? || value == ''

      value
    end

    def model
      Sketchup.active_model || raise('no model is open in SketchUp')
    end

    def saved_model_path
      path = model.path
      raise 'save the model first: LayOut links to the file on disk' if path.empty?
      raise 'the model has unsaved changes: save it so the file on disk matches' if model.modified?

      path
    end

    def operation(name)
      active = model
      active.start_operation(name, true)
      result = yield active
      active.commit_operation
      result
    rescue Exception # rubocop:disable Lint/RescueException -- the model must not stay inside an open operation
      active.abort_operation if active
      raise
    end

    def new_file(path)
      raise "#{path} already exists: choose another name, an existing file is never replaced" if File.exist?(path)

      folder = File.dirname(path)
      raise "the folder #{folder} does not exist" unless File.directory?(folder)

      path
    end
  end
end
